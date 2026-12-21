// Build separately against each library under test. No timing thresholds in CI.
#include "ghx/temporal.hpp"
#include <algorithm>
#include <chrono>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

using Clock=std::chrono::steady_clock;
double elapsed_us(Clock::time_point start) {
    return std::chrono::duration<double,std::micro>(Clock::now()-start).count();
}
double median(std::vector<double> samples) {
    std::sort(samples.begin(),samples.end());
    return samples[samples.size()/2];
}
int main(int argc,char** argv) {
    if(argc!=2 && argc!=3){
        std::cerr<<"usage: window-benchmark chart.ghx [first-window-ms]\n";
        return 2;
    }
    try {
        const std::int64_t first=argc==3?std::stoi(argv[2]):350000;
        std::vector<double> full,opens,queries,ready,windows;
        std::uint64_t notes=0,matches=0,initial=0,cache=0;
        for(int i=0;i<7;++i){
            {
                auto start=Clock::now();
                ghx::Reader reader(argv[1]);
                notes=reader.visit_all();
                full.push_back(elapsed_us(start));
            }
            auto start=Clock::now();
            ghx::TemporalReader reader(argv[1]);
            opens.push_back(elapsed_us(start));
            if(!reader.fully_verified() || notes!=reader.notes())
                throw std::runtime_error("unverified reader or record count mismatch");
            auto query=[&](int j){
                const auto t=first+j*1000;
                return reader.query(std::to_string(t),std::to_string(t+100));
            };
            auto now=Clock::now();
            auto count=query(0);
            queries.push_back(elapsed_us(now));
            ready.push_back(elapsed_us(start));
            if(i && initial!=count)throw std::runtime_error("first query count changed");
            initial=count;
            for(int j=1;j<=31;++j){
                now=Clock::now();
                count+=query(j);
                windows.push_back(elapsed_us(now));
            }
            if(i && matches!=count)throw std::runtime_error("window count changed");
            matches=count;
            cache=reader.stats().cached_bytes;
        }
        std::cout<<"{\"notes\":"<<notes<<",\"record_scan_us\":"<<median(full)
                 <<",\"verified_open_us\":"<<median(opens)<<",\"first_query_us\":"<<median(queries)
                 <<",\"open_to_first_us\":"<<median(ready)<<",\"first_matches\":"<<initial
                 <<",\"warm_query_us\":"<<median(windows)<<",\"matches\":"<<matches
                 <<",\"cached_bytes\":"<<cache<<"}\n";
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
