#include "ghx/temporal.hpp"
#include <iostream>
#include <future>
#include <stdexcept>
#include <string>
#include <vector>

void check(bool value,const char* message) {
    if(!value) throw std::runtime_error(message);
}
template<class F> void reject(F f) {
    try { f(); } catch(const std::runtime_error&) { return; }
    throw std::runtime_error("expected rejection");
}
void expect_note(ghx::TemporalReader& reader,std::uint64_t id,unsigned section,std::string_view json) {
    unsigned calls=0;
    reader.visit_note(id,[&](const ghx::NoteRecord& note){
        check(note.section==section && note.json==json,"wrong ordinal record");
        ++calls;
    });
    check(calls==1,"wrong ordinal callback count");
}
int main(int argc,char** argv) {
    try {
        if(argc==4 && std::string(argv[1])=="--short"){
            ghx::TemporalReader reader(argv[2]);
            const auto n=std::stoull(argv[3]);
            check(reader.notes()==n,"wrong short fixture count");
            const auto before=reader.stats();
            check(before.cached_blocks==1 && reader.has_ordinal_index(),"missing short block");
            for(auto i=n;i>0;){
                --i;
                auto json=(i==7 || i==8)?"[3.50,7,500]":"["+std::to_string(i)+",0,0]";
                expect_note(reader,i,i>=8,json);
            }
            check(reader.stats().hits-before.hits==n &&
                  reader.stats().decoded_blocks==before.decoded_blocks,"short ordinal cache miss");
            check(reader.query("0","200")==n && reader.stats().query_records==(n>8?0:n),
                  "unexpected single block summary");
            check(reader.query("300","301",{},2,ghx::QueryMode::overlaps)==(n>8?2:1),"lost short hold");
            if(n>8){
                ghx::StreamingOptions options;
                options.cache_bytes=before.cached_bytes-1;
                ghx::TemporalReader limited(argv[2],options);
                check(limited.stats().cached_blocks==1 && limited.stats().cached_bytes<=options.cache_bytes,
                      "summary displaced short block");
                expect_note(limited,8,1,"[3.50,7,500]");
                check(limited.query("0","200")==n && limited.stats().query_records==n,
                      "short summary exceeded cache budget");
            }
            return 0;
        }
        if(argc==3 && std::string(argv[1])=="--short-parts"){
            ghx::TemporalReader reader(argv[2]);
            const auto full=reader.stats();
            check(reader.notes()==264 && reader.blocks()==3 && full.cached_blocks==3,
                  "missing short blocks");
            auto visit=[](ghx::TemporalReader& r){
                auto before=r.stats();
                for(unsigned i=264;i>0;){
                    --i;
                    auto json=(i>=7 && i<=9)?"[3.50,7,500]":"["+std::to_string(i)+",0,0]";
                    expect_note(r,i,i>=9,json);
                }
                check(r.stats().hits-before.hits==264 && r.stats().decoded_blocks==before.decoded_blocks,
                      "short blocks did not stay resident");
            };
            visit(reader);
            check(reader.query("0","300")==264 && reader.stats().query_records==0,
                  "missing multi-block summaries");
            check(reader.query("300","301",{},3,ghx::QueryMode::overlaps)==3,"lost repeated hold");
            // A smaller budget must drop a summary before it drops a block.
            ghx::StreamingOptions options;
            options.cache_bytes=full.cached_bytes-1;
            ghx::TemporalReader limited(argv[2],options);
            check(limited.stats().cached_blocks==3 && limited.stats().cached_bytes<=options.cache_bytes,
                  "short summaries displaced a block");
            visit(limited);
            check(limited.query("0","300")==264 && limited.stats().query_records>0,
                  "expected a short block without a summary");
            limited.clear_cache();
            check(limited.stats().cached_bytes==0 && limited.query("0","300")==264,
                  "short block reload failed");
            visit(limited);
            return 0;
        }
        if(argc==3 && std::string(argv[1])=="--repeated"){
            ghx::TemporalReader reader(argv[2]);
            check(reader.query("0","1")==260,"partial repeated-group count");
            check(reader.stats().query_records==128+128+7,"unexpected repeated-group scan");
            reject([&]{reader.query("0","1",{},128);});
            check(reader.query("9","10",{},260,ghx::QueryMode::overlaps)==260,"repeated holds");
            unsigned seen=0;
            check(reader.query("0","1",[&](const auto&){++seen;})==260 && seen==260,
                  "repeated group lost callbacks");
            return 0;
        }
        if(argc==3 && std::string(argv[1])=="--bad-load"){
            ghx::StreamingOptions options;
            options.trust_embedded_index=true;
            ghx::TemporalReader reader(argv[2],options);
            ghx::Reader raw(argv[2]);
            reject([&]{raw.validated_block(2);});
            auto first=std::async(std::launch::async,[&]{
                reject([&]{reader.prefetch("100","101");});
            });
            reject([&]{reader.query("100","101");});
            first.get();
            reject([&]{reader.prefetch("100","101");});
            check(reader.stats().cached_blocks==0,"published a failed decode");
            check(reader.query("0","0.001")==1,"failure blocked a valid load");
            return 0;
        }
        if(argc==3 && std::string(argv[1])=="--groups"){
            ghx::TemporalReader shared(argv[2]);
            // Simultaneous cold prefetch and foreground reads share a
            // single validated decode. No wall-clock assertions.
            std::vector<std::future<void>> cold;
            std::promise<void> start;
            auto gate=start.get_future().share();
            for(unsigned worker=0;worker<8;++worker){
                cold.push_back(std::async(std::launch::async,[&shared,gate,worker]{
                    gate.wait();
                    if(worker%3==0)expect_note(shared,1025,0,"[500.25,2,1.5]");
                    else if(worker%2)shared.prefetch("500","501");
                    else check(shared.query("500","501")==3,"cold concurrent range mismatch");
                }));
            }
            start.set_value();
            for(auto& task:cold)task.get();
            check(shared.stats().decoded_blocks==1,"overlapping requests decoded the block twice");
            check(shared.stats().cached_blocks==1,"cold cache entry count");
            ghx::TemporalReader reader(argv[2]);
            reader.prefetch("500","501");
            check(reader.query("500","501")==3,"group duplicate count");
            auto stats=reader.stats();
            check(stats.hits && stats.query_records<=256,"sub-block pruning");
            check(reader.query("500","501",{},4,ghx::QueryMode::overlaps)==4,"cross-group hold");
            reject([&]{reader.query("500","501",{},2);});
            check(reader.has_ordinal_index() && stats.ordinal_index_bytes,"missing ordinal directory");
            expect_note(reader,127,0,"[127,7,0]");
            expect_note(reader,128,0,"[128,0,0]");
            expect_note(reader,256,0,"[512,0,0]");
            expect_note(reader,1024,0,"[500.25,2,1.5]");
            expect_note(reader,1025,0,"[500.25,2,1.5]");
            check(reader.stats().decoded_blocks==stats.decoded_blocks,"ordinal re-decoded a warm block");
            reader.visit_note(0,[&](const ghx::NoteRecord& note){
                reader.clear_cache();
                expect_note(reader,128,0,"[128,0,0]");
                check(note.json=="[0,0,2000]","lost ordinal view during nested lookup");
            });
            auto prior=reader.stats().query_records;
            check(reader.query("0","2000")==1026 && reader.stats().query_records==prior,
                  "complete groups should count without a rescan");
            reject([&]{reader.query("0","2000",{},1025);});
            bool visited=false;
            check(reader.query("0","2000",[&](const ghx::NoteRecord&){
                if(!visited){visited=true;reader.clear_cache();}
            })==1026 && visited,"cache lifetime during callback");
            // The same decoded block fits. Its complete summary misses
            // this dynamically measured budget by exactly one byte.
            ghx::StreamingOptions small;small.cache_bytes=stats.cached_bytes-1;
            ghx::TemporalReader limited(argv[2],small);
            limited.prefetch("500","501");
            check(limited.stats().cached_blocks==1 && limited.stats().cached_bytes<=small.cache_bytes,
                  "missing fallback cache entry");
            check(limited.query("500","501")==3 && limited.stats().hits==1 &&
                  limited.stats().query_records==1026,"expected full cached scan without summaries");
            expect_note(limited,1025,0,"[500.25,2,1.5]");
            std::vector<std::future<void>> tasks;
            for(unsigned worker=0;worker<4;++worker){
                tasks.push_back(std::async(std::launch::async,[&,worker]{
                    for(int i=0;i<8;++i){
                        if(worker==0)reader.clear_cache();
                        if(worker==1)reader.prefetch("500","501");
                        if(worker==2)expect_note(reader,512,0,"[256,0,0]");
                        check(reader.query("500","501")==3,"concurrent range mismatch");
                        check(reader.stats().cached_blocks<=1,"duplicate cache entries");
                    }
                }));
            }
            for(auto& task:tasks)task.get();
            return 0;
        }
        check(argc>=2 && argc<=4,"expected fixture and optional indexed/paged fixtures");
        // A validated view owns the original record bytes even after
        // the decoder window is replaced and the file is closed.
        auto retained=[&]{
            ghx::Reader raw(argv[1]);
            reject([&]{raw.validated_block(0,2);});
            auto first=raw.validated_block(0,3);
            auto second=raw.validated_block(1,3);
            check(first.count==3 && second.count==3,"validated block count");
            check(*first.bytes!=*second.bytes,"aliased block contents");
            return first;
        }();
        check(retained.bytes->substr(8,8)=="[20,0,0]","lost decoded record ownership");
        ghx::StreamingOptions options;
        options.cache_bytes=8192; options.index_bytes=8192; options.workers=2;
        ghx::TemporalReader reader(argv[1],options);
        check(reader.notes()==12 && reader.blocks()==4 && reader.fully_verified(),"wrong index");
        reader.prefetch("-100","1000",2);
        auto before=reader.stats();
        check(before.decoded_blocks==2 && before.cached_blocks==2 &&
              before.cached_bytes<=options.cache_bytes,"wrong prefetch statistics");
        std::vector<std::string> notes;
        auto count=reader.query("1.234567890123456789","1.234567890123456790",
            [&](const ghx::NoteRecord& note){notes.emplace_back(note.json);});
        check(count==2 && notes[0]==notes[1],"exact duplicate or precision mismatch");
        check(reader.stats().hits>0,"prefetched block was not reused");
        check(reader.query("-100","1000")==12,"full query mismatch");
        auto warm=reader.stats();
        check(reader.query("-100","1000")==12,"warm query mismatch");
        check(reader.stats().decoded_blocks==warm.decoded_blocks,"warm query decoded blocks");
        expect_note(reader,11,1,"[999,3,0]");
        expect_note(reader,3,0,"[-0.00,2,0]");
        expect_note(reader,1,0,"[1.234567890123456789,3,0]");
        expect_note(reader,2,0,"[1.234567890123456789,3,0]");
        reject([&]{reader.visit_note(12,[](const auto&){});});
        reject([&]{reader.visit_note(0,{});});
        check(reader.query("-0.00","0e100")==0,"zero width query mismatch");
        check(reader.query("0","0.1")==2,"signed zero comparison mismatch");
        check(reader.query("-1e-10","0")==1,"negative decimal mismatch");
        reject([&]{reader.query("2","1");});
        reject([&]{reader.query("01","2");});
        reject([&]{reader.query("1e1000000001","2");});
        reject([&]{reader.query("-100","1000",{},11);});
        reader.clear_cache();
        check(reader.stats().cached_bytes==0 && reader.stats().cached_blocks==0,"cache clear mismatch");
        options.cache_bytes=0;
        ghx::TemporalReader uncached(argv[1],options);
        uncached.prefetch("-100","1000");
        check(uncached.stats().decoded_blocks==0,"disabled cache prefetched");
        check(uncached.query("-100","1000")==12 && uncached.stats().cached_blocks==0,"disabled cache mismatch");
        expect_note(uncached,7,1,"[1.234567890123456790,1,0]");
        options.cache_bytes=400;
        ghx::TemporalReader small(argv[1],options);
        check(small.query("-100","1000")==12 && small.stats().cached_bytes<=400,"small cache bound");
        check(small.stats().evictions>0,"LRU eviction was not exercised");
        expect_note(small,0,0,"[20,0,0]");
        expect_note(small,11,1,"[999,3,0]");
        expect_note(small,0,0,"[20,0,0]");
        options.index_bytes=1;
        reject([&]{ghx::TemporalReader tiny(argv[1],options);});
        options.index_bytes=8192; options.max_notes=11;
        reject([&]{ghx::TemporalReader limited(argv[1],options);});
        options.max_notes=12; options.workers=5;
        reject([&]{ghx::TemporalReader invalid(argv[1],options);});
        if(argc>=3) {
            ghx::StreamingOptions indexed;
            ghx::TemporalReader ready(argv[2],indexed);
            check(ready.fully_verified() && ready.stats().cached_blocks==4 &&
                  ready.stats().cached_bytes<=indexed.cache_bytes,"verified prefix cache");
            check(ready.query("-100","1000")==12 && ready.stats().hits==4 &&
                  ready.stats().decoded_blocks==0,"verified prefix must not decode twice");
            ready.clear_cache();
            check(ready.query("-100","1000")==12 && ready.stats().decoded_blocks==4,
                  "cleared index cache must reload blocks");
            for(auto bytes:{0u,1u,800u}){
                indexed.cache_bytes=bytes;
                ghx::TemporalReader tight(argv[2],indexed);
                check(tight.fully_verified() && tight.stats().cached_bytes<=bytes &&
                      tight.query("-100","1000")==12 && tight.stats().cached_bytes<=bytes,
                      "verified prefix must respect small budgets");
            }
            indexed.cache_bytes=8192;
            indexed.trust_embedded_index=true;
            ghx::TemporalReader fast(argv[2],indexed);
            check(!fast.fully_verified() && fast.notes()==12 && fast.stats().decoded_blocks==0 && fast.stats().cached_blocks==0,
                  "trusted opening should not decode blocks or certify count");
            check(fast.query("1.234567890123456789","1.234567890123456790")==2,"trusted exact query mismatch");
            check(!fast.has_ordinal_index(),"unverified ordinal index");
            reject([&]{fast.visit_note(0,[](const auto&){});});
            ghx::TemporalReader fallback(argv[1],indexed);
            check(fallback.fully_verified(),"legacy archive must fall back to verified scan");
        }
        if(argc==4) {
            ghx::StreamingOptions bounded;
            bounded.index_bytes=1;
            ghx::TemporalReader paged(argv[3],bounded);
            check(paged.fully_verified() && paged.blocks()==4 && paged.notes()==12 &&
                  paged.stats().page_summaries==0,"paged budget fallback failed");
            paged.prefetch("-100","1000",2);
            check(paged.stats().decoded_blocks==2,"paged prefetch failed");
            check(paged.query("1.234567890123456789","1.234567890123456790")==2,"paged precise query failed");
            check(paged.query("-100","1000")==12,"paged full query failed");
            check(!paged.has_ordinal_index() && !paged.stats().ordinal_index_bytes,"ordinal budget ignored");
            reject([&]{paged.visit_note(0,[](const auto&){});});
            bounded.index_bytes=8192;
            ghx::TemporalReader summarized(argv[3],bounded);
            check(summarized.stats().page_summaries==2,"page summaries missing");
            check(summarized.query("1000","2000")==0 && summarized.stats().decoded_blocks==0,
                  "summary failed to prune empty query");
            check(summarized.query("-100","1000")==12,"summarized query failed");
            expect_note(summarized,6,1,"[100,0,0]");
            // A partial page summary can exhaust the remaining budget.
            // Its temporary storage must not displace a fitting directory.
            const auto first=summarized.stats().ordinal_index_bytes;
            for(auto bytes=first;bytes<8192;bytes+=16){
                bounded.index_bytes=bytes;
                ghx::TemporalReader partial(argv[3],bounded);
                if(partial.stats().page_summaries)break;
                check(partial.has_ordinal_index(),"abandoned page summaries displaced ordinal slots");
                expect_note(partial,11,1,"[999,3,0]");
            }
            bounded.index_bytes=8192;
            bounded.trust_embedded_index=true;
            ghx::TemporalReader trusted(argv[3],bounded);
            check(!trusted.fully_verified() && trusted.stats().page_summaries==0 &&
                  trusted.query("-100","1000")==12,"paged trusted query failed");
        }
        std::cout<<"temporal index, exact decimals, cache and parallel prefetch OK\n";
        return 0;
    } catch(const std::exception& e) {std::cerr<<e.what()<<'\n'; return 1;}
}
