// Standalone warm-lookup benchmark. See docs/AUTOMATIC.md for build steps.
#include "ghx/temporal.hpp"
#include <algorithm>
#include <chrono>
#include <iostream>
#include <random>
#include <stdexcept>
#include <vector>

int main(int argc,char** argv){
    try{
        if(argc!=2)throw std::runtime_error("usage: ordinal-benchmark chart.ghx");
        ghx::TemporalReader reader(argv[1]);
        auto before=reader.stats();
        if(!reader.has_ordinal_index() || before.cached_blocks!=reader.blocks())
            throw std::runtime_error("need a nonempty, fully cached chart with a verified ordinal index");
        std::mt19937_64 random(437);
        std::vector<std::uint64_t> requests(100000);
        for(auto& n:requests)n=random()%reader.notes();
        std::vector<double> samples;
        using Clock=std::chrono::steady_clock;
        std::uint64_t calls=0,total_bytes=0;
        const ghx::NoteVisitor visit=[&](const ghx::NoteRecord& note){
            ++calls;
            total_bytes+=note.json.size();
        };
        for(unsigned pass=0;pass<7;++pass){
            const auto start=Clock::now();
            for(auto n:requests)reader.visit_note(n,visit);
            auto elapsed=std::chrono::duration<double,std::nano>(Clock::now()-start);
            samples.push_back(elapsed.count()/requests.size());
        }
        auto after=reader.stats();
        if(calls!=requests.size()*samples.size() || after.hits-before.hits!=calls ||
           after.decoded_blocks!=before.decoded_blocks)
            throw std::runtime_error("unexpected callback count or cold lookup");
        std::sort(samples.begin(),samples.end());
        std::cout<<"{\"notes\":"<<reader.notes()<<",\"index_bytes\":"<<after.ordinal_index_bytes
                 <<",\"requests\":"<<calls<<",\"json_bytes\":"<<total_bytes
                 <<",\"median_batch_ns_per_note\":"<<samples[samples.size()/2]<<"}\n";
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
