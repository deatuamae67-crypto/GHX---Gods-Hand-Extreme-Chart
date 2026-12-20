// Build separately against the library under test. No timing thresholds in CI.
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
    if(argc!=2){
        std::cerr<<"usage: window-benchmark chart.ghx\n";
        return 2;
    }
    try {
        std::vector<double> full,windows;
        for(int i=0;i<7;++i){
            auto start=Clock::now();
            ghx::Reader reader(argv[1]);
            reader.visit_all();
            full.push_back(elapsed_us(start));
        }
        auto start=Clock::now();
        ghx::TemporalReader reader(argv[1]);
        const double open=elapsed_us(start);
        if(!reader.fully_verified())throw std::runtime_error("unverified reader");
        auto query=[&](int i){
            const int t=350000+i*1000;
            return reader.query(std::to_string(t),std::to_string(t+100));
        };
        start=Clock::now();
        auto matches=query(0);
        const double first=elapsed_us(start);
        for(int i=1;i<=31;++i){
            start=Clock::now();
            matches+=query(i);
            windows.push_back(elapsed_us(start));
        }
        std::cout<<"{\"notes\":"<<reader.notes()<<",\"record_scan_us\":"<<median(full)
                 <<",\"verified_open_us\":"<<open<<",\"first_query_us\":"<<first
                 <<",\"warm_query_us\":"<<median(windows)<<",\"matches\":"<<matches
                 <<",\"cached_bytes\":"<<reader.stats().cached_bytes<<"}\n";
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
