#include "ghx/reader.hpp"
#include "ghx/temporal.hpp"
#include "ghx/writer.hpp"
#include "ghx/checkpoint.hpp"
#include "ghx/stage_index.hpp"
#include <charconv>
#include <iostream>
#include <limits>
#include <sstream>
#include <stdexcept>
#include <vector>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#include <cstdio>
#endif

namespace {
std::uint64_t number(std::string_view text) {
    std::uint64_t n=0;
    auto r=std::from_chars(text.data(),text.data()+text.size(),n);
    if(r.ec!=std::errc{} || r.ptr!=text.data()+text.size())
        throw std::runtime_error("expected unsigned integer");
    return n;
}
void u32(std::uint32_t n) {
    for(unsigned i=0;i<4;++i) std::cout.put(char((n>>(8*i))&255));
}
void binary_stdout() {
#ifdef _WIN32
    if(_setmode(_fileno(stdout),_O_BINARY)==-1)
        throw std::runtime_error("could not enable binary stdout");
#endif
}
void pipe_u64(std::uint64_t n) {
    for(unsigned i=0;i<8;++i)std::cout.put(char((n>>(8*i))&255));
}
void pipe_write(std::string_view bytes) {
    std::cout.write(bytes.data(),static_cast<std::streamsize>(bytes.size()));
    if(!std::cout)throw std::runtime_error("prefix session output failed");
}
void serve_prefix_chunks(ghx::WriterOptions options,bool persistent_workers) {
#ifdef _WIN32
    if(_setmode(_fileno(stdin),_O_BINARY)==-1)throw std::runtime_error("could not enable binary stdin");
#endif
    binary_stdout();
    // Avoid cout flush on every unformatted cin read. Requests and replies
    // are strictly half duplex: receive the whole bounded request first.
    std::cin.tie(nullptr);
    pipe_write(std::string_view("GXPS\x01\0\0\0",8));std::cout.flush();
    constexpr std::uint64_t request_limit=ghx::max_block+ghx::max_note+13;
    ghx::PrefixChunkEncoder encoder(options,persistent_workers);
    for(;;){
        char header[20];std::cin.read(header,sizeof header);auto got=std::cin.gcount();
        if(got==0 && std::cin.eof() && !std::cin.bad())return;
        if(got!=sizeof header || std::string_view(header,4)!="GXPC")throw std::runtime_error("invalid prefix session request");
        auto integer=[&](unsigned pos){
            std::uint64_t n=0;for(unsigned i=0;i<8;++i)n|=std::uint64_t(static_cast<unsigned char>(header[pos+i]))<<(8*i);return n;
        };
        auto bytes=integer(4),count=integer(12);
        if(!bytes || bytes>request_limit || !count || count>options.max_notes || count>bytes/8)
            throw std::runtime_error("prefix session request exceeds limits");
        std::string payload(static_cast<std::size_t>(bytes),'\0');
        if(!std::cin.read(payload.data(),static_cast<std::streamsize>(bytes)))throw std::runtime_error("truncated prefix session request");
        std::istringstream input(std::move(payload),std::ios::in|std::ios::binary);
        std::ostringstream unused_frames,unused_rows;
        auto result=encoder.encode(input,unused_frames,unused_rows,count,
            [&](std::string_view row,std::string_view frame){
                if(row.empty() || row.size()>ghx::max_block || frame.empty() || frame.size()>ghx::max_block+52)
                    throw std::runtime_error("invalid prefix session frame extent");
                std::cout.put('F');u32(static_cast<std::uint32_t>(row.size()));
                u32(static_cast<std::uint32_t>(frame.size()));pipe_write(row);pipe_write(frame);
            });
        if(result.notes!=count)throw std::runtime_error("prefix session note count mismatch");
        std::cout.put('D');pipe_u64(result.notes);pipe_u64(result.blocks);pipe_u64(result.bytes);
        std::cout.flush();if(!std::cout)throw std::runtime_error("prefix session flush failed");
    }
}
void record(const ghx::NoteRecord& note) {
    u32(note.section);
    u32(static_cast<std::uint32_t>(note.json.size()));
    std::cout.write(note.json.data(),static_cast<std::streamsize>(note.json.size()));
    if(!std::cout) throw std::runtime_error("output failed");
}
void usage() {
    std::cerr << "Usage: ghx-native pack chart.json chart.ghx [--workers N] [--max-notes N] [--profile auto|rapid|...]\n"
              << "       ghx-native stage-build SOURCE STAGE INDEX [--target-bytes N] [--max-notes N] [--checkpoint WORKSPACE] [--stop-after-chunks N]\n"
              << "       ghx-native stage-index-verify SOURCE STAGE INDEX [--max-notes N]\n"
              << "       ghx-native stage-index-records SOURCE STAGE INDEX BEGIN END [--trusted-index] [--max-notes N]\n"
              << "       ghx-native checkpoint-init SOURCE STAGE INDEX WORKSPACE [--profile PROFILE] [--block-size N] [--page-rows N] [--section-rows N] [--group-width N] [--no-index] [--noncompact] [--adaptive-blocks] [--persist-pages] [--max-notes N]\n"
              << "       ghx-native checkpoint-finalize SOURCE STAGE INDEX WORKSPACE DESTINATION\n"
              << "       ghx-native checkpoint-advance SOURCE STAGE INDEX WORKSPACE [--workers N] [--stop-after-chunks N]\n"
              << "       ghx-native checkpoint-verify|checkpoint-recover|checkpoint-commit WORKSPACE\n"
              << "       ghx-native serve-prefix-chunks [same encoding options as encode-prefix-chunk]\n"
              << "       ghx-native encode-prefix-chunk records.bin frames.bin rows.bin [--profile PROFILE] [--indexed] [--compact-blocks] [--adaptive-blocks] [--workers N] [--block-size N] [--max-notes N]\n"
              << "       ghx-native reframe-groups source.ghx target.ghx [--widths N N ...] [--force] [--max-notes N]\n"
              << "       ghx-native edit source.ghx target.ghx plan.json [--block-size N] [--max-notes N] [--compressed-manifest]\n"
              << "       ghx-native embed-hierarchy|extract-hierarchy chart.ghx output.ghx [--max-notes N]\n"
              << "       ghx-native verify-embedded chart.ghx [--max-notes N]\n"
              << "       ghx-native embedded-range|embedded-overlap chart.ghx BEGIN END --trusted-index [--stats] [--max-notes N]\n"
              << "       ghx-native build-hierarchy|verify-hierarchy chart.ghx chart.ghxi [--max-notes N]\n"
              << "       ghx-native hierarchy-range|hierarchy-overlap chart.ghx chart.ghxi BEGIN END --trusted-index [--stats] [--max-notes N]\n"
              << "       ghx-native train source.ghx target.ghx [--force] [--max-notes N]\n"
              << "       ghx-native validate|records chart.ghx [--max-notes N] [--workers N] [--validation-buffer-mib N]\n"
              << "       ghx-native inspect chart.ghx [--max-notes N]\n"
              << "       ghx-native block chart.ghx INDEX [--max-notes N]\n"
              << "       ghx-native note chart.ghx ORDINAL [ORDINAL ...] [--max-notes N]\n"
              << "       ghx-native section-page chart.ghx PAGE\n"
              << "       ghx-native range|overlap chart.ghx BEGIN END [--trusted-index] [--max-notes N]\n"
              << "records/block/note/range write binary records to stdout. Discard output on any error.\n";
}
}
int main(int argc,char** argv) {
    try {
        if(argc==2 && std::string_view(argv[1])=="--version"){std::cout << "GHX " << GHX_VERSION << '\n';return 0;}
        if(argc==2 && std::string_view(argv[1])=="--help"){usage();return 0;}
        if(argc<3) { usage(); return 2; }
        std::string_view command=argv[1];
        if(command=="stage-build"){
            if(argc<5)throw std::runtime_error("missing native stage paths");
            std::uint64_t target=1048576,budget=ghx::default_note_budget,stop=0;
            std::filesystem::path workspace;
            for(int i=5;i<argc;){
                std::string_view flag=argv[i++];if(i>=argc)throw std::runtime_error("missing stage option value");
                if(flag=="--checkpoint"){workspace=argv[i++];if(workspace.empty())throw std::runtime_error("empty stage checkpoint");continue;}
                auto n=number(argv[i++]);
                if(flag=="--target-bytes")target=n;
                else if(flag=="--max-notes")budget=n;
                else if(flag=="--stop-after-chunks" && n)stop=n;
                else throw std::runtime_error("invalid stage build option");
            }
            auto r=ghx::build_stage_pair(argv[2],argv[3],argv[4],target,budget,workspace,stop);
            std::cout << "{\"actual_notes\":" << r.notes << ",\"sections\":" << r.sections << ",\"chunks\":" << r.chunks
                      << ",\"stage_bytes\":" << r.stage_bytes << ",\"index_bytes\":" << r.index_bytes
                      << ",\"record_sha256\":\"" << r.record_sha256 << "\",\"recovered_chunks\":" << r.recovered_chunks
                      << ",\"recovered_notes\":" << r.recovered_notes << ",\"new_chunks\":" << r.new_chunks
                      << ",\"paused\":" << (r.paused?"true":"false") << ",\"valid\":" << (r.paused?"false":"true") << "}\n";return 0;
        }
        if(command=="stage-index-verify" || command=="stage-index-records"){
            bool records=command=="stage-index-records",trusted=false;
            if(argc<(records?7:5))throw std::runtime_error("missing stage index arguments");
            std::uint64_t budget=ghx::default_note_budget,begin=0,end=0;
            if(records){begin=number(argv[5]);end=number(argv[6]);}
            for(int i=records?7:5;i<argc;){
                std::string_view flag=argv[i++];
                if(flag=="--trusted-index" && records)trusted=true;
                else if(flag=="--max-notes" && i<argc)budget=number(argv[i++]);
                else throw std::runtime_error("invalid stage index option");
            }
            ghx::StageIndex index(argv[3],argv[4]);ghx::StageScan result;
            if(!trusted)result=index.verify(argv[2],budget);
            if(records){binary_stdout();result=index.records(begin,end,record,budget);std::cout.flush();}
            auto& out=records?std::cerr:std::cout;
            out << "{\"actual_notes\":" << result.notes << ",\"sections\":" << result.sections
                << ",\"chunks_read\":" << result.chunks << ",\"event_bytes_read\":" << result.event_bytes
                << ",\"valid\":true}\n";return 0;
        }
        if(command=="checkpoint-init"){
            if(argc<6)throw std::runtime_error("missing checkpoint initialization paths");
            ghx::PrefixInitOptions opts;
            for(int i=6;i<argc;){
                std::string_view flag=argv[i++];
                if(flag=="--no-index")opts.indexed=false;
                else if(flag=="--noncompact")opts.compact=false;
                else if(flag=="--adaptive-blocks")opts.adaptive=true;
                else if(flag=="--persist-pages")opts.persist_pages=true;
                else{
                    if(i>=argc)throw std::runtime_error("missing checkpoint option value");
                    std::string_view value=argv[i++];
                    if(flag=="--profile")opts.profile=std::string(value);
                    else if(flag=="--block-size")opts.block_size=number(value);
                    else if(flag=="--page-rows")opts.page_rows=number(value);
                    else if(flag=="--section-rows")opts.section_rows=number(value);
                    else if(flag=="--group-width")opts.group_width=number(value);
                    else if(flag=="--max-notes")opts.max_notes=number(value);
                    else throw std::runtime_error("invalid checkpoint initialization option");
                }
            }
            ghx::init_prefix_workspace(argv[2],argv[3],argv[4],argv[5],argv[0],opts);
            std::cout << "{\"initialized\":true,\"valid\":true}\n";return 0;
        }
        if(command=="checkpoint-finalize"){
            if(argc!=7)throw std::runtime_error("expected checkpoint finalization paths");
            auto result=ghx::finalize_prefix_workspace(argv[2],argv[3],argv[4],argv[5],argv[6],argv[0]);
            std::cout << "{\"actual_notes\":" << result.notes << ",\"blocks\":" << result.blocks
                      << ",\"bytes\":" << result.bytes << ",\"record_sha256\":\"" << result.record_sha256 << "\",\"valid\":true}\n";return 0;
        }
        if(command=="checkpoint-advance"){
            if(argc<6)throw std::runtime_error("missing indexed checkpoint arguments");
            unsigned workers=1;std::uint64_t stop=0;
            for(int i=6;i<argc;){
                std::string_view flag=argv[i++];if(i>=argc)throw std::runtime_error("missing checkpoint option value");
                auto n=number(argv[i++]);
                if(flag=="--workers" && n>=1 && n<=4)workers=static_cast<unsigned>(n);
                else if(flag=="--stop-after-chunks" && n>0)stop=n;
                else throw std::runtime_error("invalid checkpoint advance option");
            }
            auto result=ghx::advance_prefix_workspace(argv[2],argv[3],argv[4],argv[5],argv[0],workers,stop);
            std::cout << "{\"recovered_chunks\":" << result.recovered_chunks << ",\"new_chunks\":" << result.new_chunks
                      << ",\"actual_notes\":" << result.notes << ",\"blocks\":" << result.blocks
                      << ",\"initial_hash_bytes\":" << result.initial_hash_bytes << ",\"append_hash_bytes\":" << result.append_hash_bytes
                      << ",\"tail_bytes\":" << result.discarded_bytes << ",\"complete\":" << (result.complete?"true":"false")
                      << ",\"valid\":true}\n";return 0;
        }
        if(command=="checkpoint-verify" || command=="checkpoint-recover" || command=="checkpoint-commit"){
            if(argc!=3)throw std::runtime_error("expected checkpoint workspace");
            auto result=command=="checkpoint-commit"?ghx::commit_prefix_workspace(argv[2]):
                ghx::recover_prefix_workspace(argv[2],command=="checkpoint-recover");
            std::cout << "{\"chunks\":" << result.chunks << ",\"notes\":" << result.notes
                      << ",\"blocks\":" << result.blocks << ",\"files\":" << result.files
                      << ",\"verified_bytes\":" << result.verified_bytes << ",\"tail_bytes\":" << result.discarded_bytes
                      << ",\"repaired\":" << (command=="checkpoint-recover"?"true":"false")
                      << ",\"valid\":true}\n";return 0;
        }
        if(command=="encode-prefix-chunk" || command=="serve-prefix-chunks"){
            const bool serve=command=="serve-prefix-chunks";
            bool persistent_workers=true;
            if(!serve && argc<5)throw std::runtime_error("missing prefix chunk paths");
            ghx::WriterOptions options;
            // Keep explicit historical CLI profiles and prefix layouts reproducible.
            options.indexed=false;options.compressed_manifest=false;options.block_size=1u<<20;
            for(int i=serve?2:5;i<argc;){
                std::string_view flag=argv[i++];
                if(flag=="--async-windows" && serve)persistent_workers=false;
                else if(flag=="--indexed")options.indexed=true;
                else if(flag=="--compact-blocks")options.compact_blocks=true;
                else if(flag=="--adaptive-blocks")options.adaptive_blocks=true;
                else{
                    if(i>=argc)throw std::runtime_error("missing prefix chunk option value");
                    std::string_view value=argv[i++];
                    if(flag=="--profile"){
                        if(value=="auto") options.profile=ghx::CompressionProfile::automatic;
                        else if(value=="rapid") options.profile=ghx::CompressionProfile::rapid;
                        else if(value=="fast") options.profile=ghx::CompressionProfile::fast;
                        else if(value=="balanced") options.profile=ghx::CompressionProfile::balanced;
                        else if(value=="max") options.profile=ghx::CompressionProfile::maximum;
                        else if(value=="v11-absolute") options.profile=ghx::CompressionProfile::v11_absolute;
                        else if(value=="v12-absolute") options.profile=ghx::CompressionProfile::v12_absolute;
                        else if(value=="v13-absolute") options.profile=ghx::CompressionProfile::v13_absolute;
                        else if(value=="v14-absolute") options.profile=ghx::CompressionProfile::v14_absolute;
                        else if(value=="v20-absolute") options.profile=ghx::CompressionProfile::v20_absolute;
                        else if(value=="v21-absolute") options.profile=ghx::CompressionProfile::v21_absolute;
                        else if(value=="v22-absolute") options.profile=ghx::CompressionProfile::v22_absolute;
                        else if(value=="v23-absolute") options.profile=ghx::CompressionProfile::v23_absolute;
                        else if(value=="v25-absolute") options.profile=ghx::CompressionProfile::v25_absolute;
                        else if(value=="v26-absolute") options.profile=ghx::CompressionProfile::v26_absolute;
                        else if(value=="v38-absolute") options.profile=ghx::CompressionProfile::v38_absolute;
                        else if(value=="absolute") options.profile=ghx::CompressionProfile::absolute;
                        else throw std::runtime_error("unknown native profile");
                    }else if(flag=="--workers"){
                        auto n=number(value);if(n<1 || n>4)throw std::runtime_error("invalid worker count");
                        options.workers=static_cast<unsigned>(n);
                    }else if(flag=="--block-size"){
                        auto n=number(value);if(!n || n>ghx::max_block)throw std::runtime_error("invalid block size");
                        options.block_size=static_cast<std::size_t>(n);
                    }else if(flag=="--max-notes")options.max_notes=number(value);
                    else throw std::runtime_error("unknown prefix chunk option");
                }
            }
            if(serve){serve_prefix_chunks(options,persistent_workers);return 0;}
            namespace fs=std::filesystem;
            fs::path input=argv[2],frames=argv[3],rows=argv[4];
            if(fs::weakly_canonical(input)==fs::weakly_canonical(frames) ||
               fs::weakly_canonical(input)==fs::weakly_canonical(rows) ||
               fs::weakly_canonical(frames)==fs::weakly_canonical(rows) ||
               fs::symlink_status(frames).type()!=fs::file_type::not_found ||
               fs::symlink_status(rows).type()!=fs::file_type::not_found)
                throw std::runtime_error("prefix chunk output paths must be fresh and distinct");
            std::ifstream in(input,std::ios::binary);
            if(!in)throw std::runtime_error("cannot open explicit records");
            std::ofstream out(frames,std::ios::binary),log(rows,std::ios::binary);
            if(!out || !log)throw std::runtime_error("cannot open prefix chunk outputs");
            auto result=ghx::encode_prefix_chunk(in,out,log,options);
            out.close();log.close();if(!out || !log)throw std::runtime_error("prefix chunk close failed");
            std::cout << "{\"actual_notes\":" << result.notes << ",\"blocks\":" << result.blocks
                      << ",\"bytes\":" << result.bytes << ",\"valid\":true}\n";return 0;
        }
        if(command=="reframe-groups"){
            if(argc<4)throw std::runtime_error("missing output file");
            std::vector<std::size_t> widths{16,64,256};bool force=false;std::uint64_t limit=ghx::default_note_budget;
            for(int i=4;i<argc;){
                std::string_view flag=argv[i++];
                if(flag=="--force")force=true;
                else if(flag=="--max-notes" && i<argc)limit=number(argv[i++]);
                else if(flag=="--widths"){
                    widths.clear();while(i<argc && std::string_view(argv[i]).substr(0,2)!="--"){
                        auto n=number(argv[i++]);if(n!=0 && n!=16 && n!=64 && n!=256)throw std::runtime_error("invalid group width");
                        widths.push_back(static_cast<std::size_t>(n));
                    }
                }else throw std::runtime_error("invalid group option");
            }
            auto r=ghx::reframe_groups(argv[2],argv[3],widths,limit,force);
            std::cout << "{\"actual_notes\":" << r.notes << ",\"source_bytes\":" << r.source_bytes << ",\"bytes\":" << r.bytes
                      << ",\"group_width\":" << r.width << ",\"candidates\":[";
            bool first=true;for(auto item:r.candidates){if(!first)std::cout << ',';first=false;
                std::cout << "{\"group_width\":" << item.first << ",\"bytes\":" << item.second << '}';}
            std::cout << "],\"valid\":true}\n";return 0;
        }
        if(command=="edit"){
            if(argc<5)throw std::runtime_error("missing edit output or plan");
            ghx::WriterOptions options;
            // Keep explicit historical CLI profiles and prefix layouts reproducible.
            options.indexed=false;options.compressed_manifest=false;options.block_size=1u<<20;
            for(int i=5;i<argc;){
                std::string_view flag=argv[i++];
                if(flag=="--compressed-manifest")options.compressed_manifest=true;
                else{
                    if(i>=argc)throw std::runtime_error("missing edit option value");
                    std::string_view value=argv[i++];
                    if(flag=="--max-notes")options.max_notes=number(value);
                    else if(flag=="--block-size"){
                        auto n=number(value);if(!n || n>ghx::max_block)throw std::runtime_error("invalid edit block size");
                        options.block_size=static_cast<std::size_t>(n);
                    }else if(flag=="--profile"){
                        if(value=="auto")options.profile=ghx::CompressionProfile::automatic;
                        else if(value=="rapid") options.profile=ghx::CompressionProfile::rapid;
                        else if(value=="fast")options.profile=ghx::CompressionProfile::fast;
                        else if(value=="balanced")options.profile=ghx::CompressionProfile::balanced;
                        else if(value=="max")options.profile=ghx::CompressionProfile::maximum;
                        else if(value=="absolute")options.profile=ghx::CompressionProfile::absolute;
                        else if(value=="v38-absolute")options.profile=ghx::CompressionProfile::v38_absolute;
                        else throw std::runtime_error("invalid edit profile");
                    }else throw std::runtime_error("unknown edit option");
                }
            }
            if(ghx::uses_automatic_layout(options.profile))options.compressed_manifest=true;
            auto r=ghx::edit_archive(argv[2],argv[3],argv[4],options);
            std::cout << "{\"actual_notes\":" << r.actual_notes << ",\"source_notes\":" << r.source_notes
                      << ",\"copied_blocks\":" << r.copied_blocks
                      << ",\"rewritten_source_blocks\":" << r.rewritten_source_blocks
                      << ",\"new_blocks\":" << r.new_blocks << ",\"record_sha256\":\"";
            constexpr char hex[]="0123456789abcdef";
            for(auto b:r.record_sha256)std::cout << hex[b>>4] << hex[b&15];
            std::cout << "\",\"valid\":true}\n";return 0;
        }
        if(command=="embed-hierarchy" || command=="extract-hierarchy" || command=="verify-embedded"){
            bool verify=command=="verify-embedded";
            if(!verify && argc<4)throw std::runtime_error("missing output file");
            std::uint64_t limit=ghx::default_note_budget;
            for(int i=verify?3:4;i<argc;){
                std::string_view flag=argv[i++];
                if(flag=="--max-notes" && i<argc)limit=number(argv[i++]);
                else throw std::runtime_error("invalid embedded option");
            }
            if(verify)ghx::verify_embedded_hierarchy(argv[2],limit);
            else if(command=="embed-hierarchy")ghx::embed_hierarchy(argv[2],argv[3],limit);
            else ghx::extract_embedded_archive(argv[2],argv[3],limit);
            std::cout << "{\"valid\":true}\n";return 0;
        }
        if(command=="embedded-range" || command=="embedded-overlap"){
            if(argc<5)throw std::runtime_error("missing embedded query arguments");
            bool trusted=false,stats=false;std::uint64_t limit=ghx::default_note_budget;
            for(int i=5;i<argc;){
                std::string_view flag=argv[i++];
                if(flag=="--trusted-index")trusted=true;
                else if(flag=="--stats")stats=true;
                else if(flag=="--max-notes" && i<argc)limit=number(argv[i++]);
                else throw std::runtime_error("invalid embedded query option");
            }
            if(!trusted)throw std::runtime_error("embedded query requires previously verified immutable file; pass --trusted-index");
            binary_stdout();
            auto r=ghx::query_embedded_hierarchy(argv[2],argv[3],argv[4],record,limit,
                    command=="embedded-overlap"?ghx::QueryMode::overlaps:ghx::QueryMode::starts);
            std::cout.flush();if(!std::cout)throw std::runtime_error("output failed");
            if(stats)std::cerr << "{\"nodes\":" << r.nodes << ",\"pages\":" << r.pages
                               << ",\"blocks\":" << r.blocks << ",\"notes\":" << r.notes << "}\n";
            return 0;
        }
        if(command=="build-hierarchy" || command=="verify-hierarchy"){
            if(argc<4)throw std::runtime_error("missing hierarchy file");
            std::uint64_t limit=ghx::default_note_budget;
            for(int i=4;i<argc;){
                std::string_view flag=argv[i++];
                if(flag=="--max-notes" && i<argc)limit=number(argv[i++]);
                else throw std::runtime_error("invalid hierarchy option");
            }
            if(command=="build-hierarchy")ghx::build_hierarchy(argv[2],argv[3],limit);
            else ghx::verify_hierarchy(argv[2],argv[3],limit);
            std::cout << "{\"valid\":true}\n";return 0;
        }
        if(command=="hierarchy-range" || command=="hierarchy-overlap"){
            if(argc<6)throw std::runtime_error("missing hierarchy query arguments");
            bool trusted=false,stats=false;std::uint64_t limit=ghx::default_note_budget;
            for(int i=6;i<argc;){
                std::string_view flag=argv[i++];
                if(flag=="--trusted-index")trusted=true;
                else if(flag=="--stats")stats=true;
                else if(flag=="--max-notes" && i<argc)limit=number(argv[i++]);
                else throw std::runtime_error("invalid hierarchy query option");
            }
            if(!trusted)throw std::runtime_error("hierarchy query requires previously verified immutable archive and index; pass --trusted-index");
            binary_stdout();
            auto r=ghx::query_hierarchy(argv[2],argv[3],argv[4],argv[5],record,limit,
                    command=="hierarchy-overlap"?ghx::QueryMode::overlaps:ghx::QueryMode::starts);
            std::cout.flush();if(!std::cout)throw std::runtime_error("output failed");
            if(stats)std::cerr << "{\"nodes\":" << r.nodes << ",\"pages\":" << r.pages
                               << ",\"blocks\":" << r.blocks << ",\"notes\":" << r.notes << "}\n";
            return 0;
        }
        if(command=="train"){
            if(argc<4)throw std::runtime_error("missing output file");
            std::uint64_t limit=ghx::default_note_budget;bool force=false;
            for(int i=4;i<argc;){
                std::string_view flag=argv[i++];
                if(flag=="--force" && !force)force=true;
                else if(flag=="--max-notes" && i<argc)limit=number(argv[i++]);
                else throw std::runtime_error("invalid training option");
            }
            auto result=ghx::train_archive(argv[2],argv[3],limit,force);
            std::cout << "{\"actual_notes\":" << result.notes
                      << ",\"source_bytes\":" << result.source_bytes
                      << ",\"candidate_bytes\":" << result.candidate_bytes
                      << ",\"bytes\":" << result.bytes << ",\"revision\":" << result.revision
                      << ",\"valid\":true}\n";
            return 0;
        }
        if(command=="pack") {
            if(argc<4) throw std::runtime_error("missing output file");
            ghx::WriterOptions options;
            // Keep explicit historical CLI profiles and prefix layouts reproducible.
            options.indexed=false;options.compressed_manifest=false;options.block_size=1u<<20;
            std::vector<std::size_t> targets,section_targets,group_targets;
            std::filesystem::path checkpoint,stage;std::uint64_t stop_after=0;
            bool explicit_size=false,compare_layouts=false,compare_segments=false,compare_headers=false,train=false,force_train=false;
            for(int i=4;i<argc;) {
                std::string_view flag=argv[i++];
                if(flag=="--indexed") options.indexed=true;
                else if(flag=="--compact-blocks") options.compact_blocks=true;
                else if(flag=="--train-models" || flag=="--force-trained"){
                    if(train)throw std::runtime_error("duplicate training option");
                    train=true;force_train=flag=="--force-trained";
                }
                else if(flag=="--optimize-headers") compare_headers=true;
                else if(flag=="--compressed-manifest") options.compressed_manifest=true;
                else if(flag=="--no-block-cache") options.reuse_identical_blocks=false;
                else if(flag=="--adaptive-blocks") {if(compare_segments)throw std::runtime_error("conflicting segmentation options");options.adaptive_blocks=true;}
                else if(flag=="--optimize-segments") {if(options.adaptive_blocks)throw std::runtime_error("conflicting segmentation options");compare_segments=true;}
                else if(flag=="--optimize-layouts") {if(compare_layouts || options.page_rows)throw std::runtime_error("conflicting layouts");compare_layouts=true;}
                else if(flag=="--group-targets"){
                    if(!group_targets.empty())throw std::runtime_error("duplicate group targets");
                    while(i<argc && std::string_view(argv[i]).substr(0,2)!="--"){
                        auto n=number(argv[i++]);if(n!=16 && n!=64 && n!=256)throw std::runtime_error("invalid group target");
                        if(group_targets.size()>=3)throw std::runtime_error("too many group targets");
                        group_targets.push_back(static_cast<std::size_t>(n));
                    }
                    if(group_targets.empty())throw std::runtime_error("missing group targets");
                }
                else if(flag=="--section-targets"){
                    if(!section_targets.empty() || options.section_rows)throw std::runtime_error("conflicting section options");
                    while(i<argc && std::string_view(argv[i]).substr(0,2)!="--"){
                        auto n=number(argv[i++]);
                        if(!n || n>4096 || section_targets.size()>=8)throw std::runtime_error("invalid section target");
                        section_targets.push_back(static_cast<std::size_t>(n));
                    }
                    if(section_targets.empty())throw std::runtime_error("missing section targets");
                }
                else if(flag=="--optimize-blocks") {
                    if(!targets.empty() || explicit_size) throw std::runtime_error("conflicting block options");
                    while(i<argc && std::string_view(argv[i]).substr(0,2)!="--") {
                        auto n=number(argv[i++]);
                        if(n<1 || n>ghx::max_block || targets.size()>=16)
                            throw std::runtime_error("invalid block target");
                        targets.push_back(static_cast<std::size_t>(n));
                    }
                    if(targets.empty()) throw std::runtime_error("missing block targets");
                } else {
                    if(i>=argc) throw std::runtime_error("missing pack option value");
                    std::string_view value=argv[i++];
                    if(flag=="--profile") {
                        if(value=="auto") options.profile=ghx::CompressionProfile::automatic;
                        else if(value=="rapid") options.profile=ghx::CompressionProfile::rapid;
                        else if(value=="fast") options.profile=ghx::CompressionProfile::fast;
                        else if(value=="balanced") options.profile=ghx::CompressionProfile::balanced;
                        else if(value=="max") options.profile=ghx::CompressionProfile::maximum;
                        else if(value=="v11-absolute") options.profile=ghx::CompressionProfile::v11_absolute;
                        else if(value=="v12-absolute") options.profile=ghx::CompressionProfile::v12_absolute;
                        else if(value=="v13-absolute") options.profile=ghx::CompressionProfile::v13_absolute;
                        else if(value=="v14-absolute") options.profile=ghx::CompressionProfile::v14_absolute;
                        else if(value=="v20-absolute") options.profile=ghx::CompressionProfile::v20_absolute;
                        else if(value=="v21-absolute") options.profile=ghx::CompressionProfile::v21_absolute;
                        else if(value=="v22-absolute") options.profile=ghx::CompressionProfile::v22_absolute;
                        else if(value=="v23-absolute") options.profile=ghx::CompressionProfile::v23_absolute;
                        else if(value=="v25-absolute") options.profile=ghx::CompressionProfile::v25_absolute;
                        else if(value=="v26-absolute") options.profile=ghx::CompressionProfile::v26_absolute;
                        else if(value=="v38-absolute") options.profile=ghx::CompressionProfile::v38_absolute;
                        else if(value=="absolute") options.profile=ghx::CompressionProfile::absolute;
                        else throw std::runtime_error("unknown native profile");
                    } else if(flag=="--checkpoint") {
                        if(!checkpoint.empty())throw std::runtime_error("duplicate checkpoint");
                        checkpoint=std::filesystem::path(std::string(value));
                        if(checkpoint.empty())throw std::runtime_error("empty checkpoint");
                    } else if(flag=="--stage") {
                        if(!stage.empty())throw std::runtime_error("duplicate stage");
                        stage=std::filesystem::path(std::string(value));if(stage.empty())throw std::runtime_error("empty stage");
                    } else if(flag=="--stop-after-blocks") {
                        if(stop_after)throw std::runtime_error("duplicate pause threshold");
                        stop_after=number(value);if(!stop_after)throw std::runtime_error("invalid pause threshold");
                    } else if(flag=="--workers") {
                        auto n=number(value);
                        if(n<1 || n>4) throw std::runtime_error("workers must be 1..4");
                        options.workers=static_cast<unsigned>(n);
                    } else if(flag=="--block-size") {
                        if(explicit_size || !targets.empty()) throw std::runtime_error("conflicting block options");
                        explicit_size=true;
                        auto n=number(value);
                        if(n<1 || n>ghx::max_block) throw std::runtime_error("invalid block size");
                        options.block_size=static_cast<std::size_t>(n);
                    } else if(flag=="--page-rows") {
                        auto n=number(value);
                        if(compare_layouts || options.page_rows || n<1 || n>4096)throw std::runtime_error("invalid page rows or conflicting layouts");
                        options.page_rows=static_cast<std::size_t>(n);
                    } else if(flag=="--section-rows") {
                        auto n=number(value);
                        if(options.section_rows || !section_targets.empty() || n<1 || n>4096)throw std::runtime_error("invalid section rows");
                        options.section_rows=static_cast<std::size_t>(n);
                    } else if(flag=="--max-notes") options.max_notes=number(value);
                    else throw std::runtime_error("unknown pack option");
                }
            }
            const bool require_index=options.indexed;
            if(ghx::uses_automatic_layout(options.profile)) {
                // Explicit paged layouts keep their original opt-in index.
                // A plain paged archive cannot be used to build a GHXI tree.
                const bool paged=options.page_rows || options.section_rows || train ||
                                 compare_layouts || !section_targets.empty() || !group_targets.empty();
                if(!paged)options.indexed=true;
                options.compressed_manifest=true;
                if(!explicit_size)options.block_size=2u<<20;
            }
            const bool search=!targets.empty() || compare_layouts || compare_segments || compare_headers || !section_targets.empty() || !group_targets.empty();
            if((stop_after || !stage.empty()) && checkpoint.empty())throw std::runtime_error("pause and staged input require checkpoint");
            if(!checkpoint.empty() && (search || train))throw std::runtime_error("checkpoint does not support training or global search");
            if(force_train && search)throw std::runtime_error("forced training requires one explicit layout");
            if(train && !search){
                options.compact_blocks=true;if(!options.page_rows)options.page_rows=256;
                auto result=ghx::pack_trained_json(argv[2],argv[3],options,force_train);
                std::cout << "{\"actual_notes\":" << result.notes
                          << ",\"source_bytes\":" << result.source_bytes
                          << ",\"candidate_bytes\":" << result.candidate_bytes
                          << ",\"bytes\":" << result.bytes << ",\"revision\":" << result.revision
                          << ",\"valid\":true}\n";
                return 0;
            }
            if(options.section_rows){
                if(compare_layouts || compare_headers)throw std::runtime_error("section paging requires explicit compact layout");
                options.compact_blocks=true;
                if(!options.page_rows)options.page_rows=256;
            }
            if((train || !section_targets.empty() || !group_targets.empty()) && !options.page_rows && !compare_layouts)options.page_rows=256;
            if(compare_headers && (options.compact_blocks || (!options.page_rows && !compare_layouts)))throw std::runtime_error("header search requires paged layout candidates");
            if(options.compact_blocks && (!options.page_rows || compare_layouts))throw std::runtime_error("compact blocks require explicit page rows");
            if(search) {
                if(targets.empty())targets.push_back(options.block_size);
                auto layouts=compare_layouts?std::vector<std::size_t>{0,64,256,1024}:std::vector<std::size_t>{};
                auto result=ghx::optimize_json(argv[2],argv[3],options,targets,layouts,compare_segments,compare_headers,section_targets,train,group_targets);
                std::cout << "{\"actual_notes\":" << result.notes
                          << ",\"block_size\":" << result.block_size
                          << ",\"bytes\":" << result.bytes << ",\"revision\":" << result.revision
                          << ",\"page_rows\":" << result.page_rows << ",\"section_rows\":" << result.section_rows
                          << ",\"directory_groups\":" << result.directory_groups << ",\"base_revision\":" << result.base_revision
                          << ",\"candidates\":" << result.candidates << ",\"adaptive\":" << (result.adaptive?"true":"false") << ",\"valid\":true}\n";
                return 0;
            }
            if(!checkpoint.empty()){
                auto result=ghx::resume_pack_json(argv[2],argv[3],checkpoint,options,stop_after,stage);
                std::cout << "{\"actual_notes\":" << result.notes << ",\"reused_blocks\":" << result.reused_blocks
                          << ",\"new_blocks\":" << result.new_blocks << ",\"repaired_tail\":" << (result.repaired_tail?"true":"false")
                          << ",\"paused\":" << (result.paused?"true":"false") << ",\"valid\":" << (result.paused?"false":"true") << "}\n";
                return 0;
            }
            std::uint64_t n;
            try {
                n=ghx::pack_json(argv[2],argv[3],options);
            } catch(const ghx::TemporalLimit&) {
                // A failed attempt has not published anything. Only the
                // implicit flat index can be omitted for exceptional decimals.
                if(require_index || options.page_rows || !ghx::uses_automatic_layout(options.profile))throw;
                options.indexed=false;
                n=ghx::pack_json(argv[2],argv[3],options);
            }
            std::cout << "{\"actual_notes\":" << n << ",\"valid\":true}\n";
            return 0;
        }
        if(command=="note"){
            std::vector<std::uint64_t> ordinals;
            ghx::StreamingOptions options;
            for(int i=3;i<argc;++i){
                if(std::string_view(argv[i])=="--max-notes" && i+1<argc)options.max_notes=number(argv[++i]);
                else ordinals.push_back(number(argv[i]));
            }
            if(ordinals.empty() || ordinals.size()>options.max_notes)
                throw std::runtime_error("expected one or more ordinals within the note budget");
            ghx::TemporalReader reader(argv[2],options);
            for(auto n:ordinals)if(n>=reader.notes())throw std::runtime_error("note ordinal out of range");
            binary_stdout();
            for(auto n:ordinals)reader.visit_note(n,record);
            std::cout.flush();
            if(!std::cout)throw std::runtime_error("output failed");
            return 0;
        }
        if(command!="validate" && command!="records" && command!="inspect" && command!="block" && command!="section-page" && command!="range" && command!="overlap") {
            usage(); return 2;
        }
        int next=3; std::uint64_t index=0,limit=ghx::default_note_budget;
        if(command=="block" || command=="section-page") {
            if(argc<=next) throw std::runtime_error("missing block index");
            index=number(argv[next++]);
        }
        std::string_view begin,end;
        if(command=="range" || command=="overlap") {
            if(argc<next+2) throw std::runtime_error("missing interval bounds");
            begin=argv[next++]; end=argv[next++];
        }
        bool trusted=false;unsigned validation_workers=1;bool parallel_validation=false;
        std::size_t validation_buffer=64u<<20;
        while(next<argc) {
            std::string_view option=argv[next++];
            if(option=="--trusted-index" && (command=="range" || command=="overlap")) trusted=true;
            else if(option=="--max-notes" && next<argc) limit=number(argv[next++]);
            else if(option=="--workers" && next<argc && (command=="validate" || command=="records")){
                auto n=number(argv[next++]);if(n<1 || n>4)throw std::runtime_error("validation workers must be 1..4");
                validation_workers=static_cast<unsigned>(n);parallel_validation=true;
            }else if(option=="--validation-buffer-mib" && next<argc && (command=="validate" || command=="records")){
                auto n=number(argv[next++]);if(n<16 || n>256)throw std::runtime_error("validation buffer must be 16..256 MiB");
                validation_buffer=static_cast<std::size_t>(n)<<20;parallel_validation=true;
            }else throw std::runtime_error("invalid arguments");
        }
        if(command=="range" || command=="overlap") {
            ghx::StreamingOptions options; options.max_notes=limit; options.trust_embedded_index=trusted;
            ghx::TemporalReader reader(argv[2],options);
            binary_stdout(); reader.query(begin,end,record,limit,command=="overlap"?ghx::QueryMode::overlaps:ghx::QueryMode::starts);
            std::cout.flush();
            if(!std::cout) throw std::runtime_error("output failed");
            return 0;
        }
        ghx::Reader reader(argv[2]);
        if(command=="inspect") {
            std::cout << "{\"declared_notes\":" << reader.declared_notes()
                      << ",\"blocks\":" << reader.blocks() << ",\"revision\":" << reader.revision()
                      << ",\"base_revision\":" << reader.base_revision() << ",\"directory_groups\":" << reader.directory_group_width()
                      << ",\"pages\":" << reader.directory_pages()
                      << ",\"sections\":" << reader.sections() << ",\"section_pages\":" << reader.section_pages()
                      << ",\"section_rows\":" << reader.section_page_rows()
                      << ",\"records_verified\":false}\n";
        } else if(command=="section-page") {
            binary_stdout();auto data=reader.section_page_json(index);
            std::cout.write(data.data(),static_cast<std::streamsize>(data.size()));
            std::cout.flush();if(!std::cout)throw std::runtime_error("output failed");
        } else if(command=="validate") {
            auto n=parallel_validation?reader.visit_all_parallel({},limit,validation_workers,validation_buffer):
                reader.revision()==2?ghx::TemporalReader(argv[2],ghx::StreamingOptions{limit}).notes():reader.visit_all({},limit);
            std::cout << "{\"actual_notes\":" << n << ",\"valid\":true}\n";
        } else {
            binary_stdout();
            if(command=="records"){
                if(parallel_validation)reader.visit_all_parallel(record,limit,validation_workers,validation_buffer);
                else reader.visit_all(record,limit);
            }
            else {
                if(index>std::numeric_limits<std::size_t>::max())
                    throw std::runtime_error("block index exceeds native range");
                reader.visit_block(static_cast<std::size_t>(index),record,limit);
            }
            std::cout.flush();
            if(!std::cout) throw std::runtime_error("output failed");
        }
        return 0;
    } catch(const std::exception& e) {
        std::cerr << "GHX: " << e.what() << '\n'; return 1;
    }
}
