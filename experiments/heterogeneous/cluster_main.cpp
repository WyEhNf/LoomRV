// A single instance of the generated cluster owns *all* processor, arbiter and
// sequencer state. This testbench supplies the external RAM and pre-start job list.
#include "Vcluster_top.h"
#include "verilated.h"
#include <algorithm>
#include <array>
#include <cstdint>
#include <deque>
#include <fstream>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>
using u32=uint32_t;
using u64=uint64_t;
static void require(bool cond,const std::string& msg){if(!cond)throw std::runtime_error(msg);}
struct Job{unsigned core;u32 expected;std::string name,image;u64 ack=0;u32 observed=0;};
#ifdef HET_SHARED
#include "shared_ram.hpp"
#endif
struct Ram {
    static constexpr u32 window=1<<20,exit_base=0x80000000;
    struct WD{u32 data,strb;}; struct R{u32 data,resp;u64 due;}; struct B{u32 data,resp;int job;u64 due;};
    std::deque<u32> ar,aw; std::deque<WD>w; std::deque<R>r; std::deque<B>b;
    std::vector<uint8_t> data; std::vector<Job>& jobs;
#ifdef HET_SHARED
    SharedRam shared;
#endif
    u32 rng=1;u64 cycle=0,reads=0,writes=0;unsigned latency;bool stress;
    bool pool=false;
    u32 step_rng(){rng^=rng<<13;rng^=rng>>17;rng^=rng<<5;return rng;}
    Ram(std::vector<Job>& j,unsigned lat,bool st):data(j.size()*window),jobs(j),latency(lat),stress(st){
        for(unsigned k=0;k<j.size();k++){
            std::ifstream in(j[k].image);require(bool(in),"missing image "+j[k].image);
            u32 loc=0;std::string line,tok;
            while(std::getline(in,line)){
                auto n=line.find("//");if(n!=std::string::npos)line.resize(n);
                n=line.find('#');if(n!=std::string::npos)line.resize(n);
                std::istringstream ss(line);
                while(ss>>tok){
                    if(tok[0]=='@')loc=std::stoul(tok.substr(1),nullptr,16);
                    else{auto v=std::stoul(tok,nullptr,16);require(v<256&&loc<window,"image exceeds private window");data[k*window+loc++]=uint8_t(v);}
                }
            }
        }
    }
    void drive(Vcluster_top& t){
        t.arready=!t.reset&&ar.size()<16&&(!stress||(cycle%7)!=2);
        t.awready=!t.reset&&aw.size()<16&&(!stress||cycle%4==1);
        t.wready=!t.reset&&w.size()<16&&(!stress||cycle%5==3);
        t.rvalid=!t.reset&&!r.empty()&&r.front().due<=cycle;t.rresp=r.empty()?0:r.front().resp;t.rdata=r.empty()?0:r.front().data;
        t.bvalid=!t.reset&&!b.empty()&&b.front().due<=cycle;t.bresp=b.empty()?0:b.front().resp;
    }
    void read(){
        auto a=ar.front();ar.pop_front();
#ifdef HET_SHARED
        if(shared.selected(a)){require(!(a&3),"unaligned shared read");r.push_back({shared.read(a),0,cycle+latency});++reads;return;}
#endif
        require(!(a&3)&&uint64_t(a)+4<=data.size(),"bad physical read "+std::to_string(a));
        u32 q=0;for(int i=0;i<4;i++)q|=u32(data[a+i])<<(8*i);
        r.push_back({q,0,cycle+latency});++reads;
    }
    void write(){
        auto a=aw.front();aw.pop_front();auto d=w.front();w.pop_front();int id=-1;
        if(a>=exit_base&&a<exit_base+4*jobs.size()){
            require(!(a&3)&&d.strb==15,"unaligned or partial exit store");id=(a-exit_base)/4;
        }
#ifdef HET_SHARED
        else if(shared.selected(a)){require(!(a&3),"unaligned shared write");shared.write(a,d.data,d.strb);}
#endif
        else{
            require(!(a&3)&&uint64_t(a)+4<=data.size(),"bad physical write "+std::to_string(a));
            for(int i=0;i<4;i++)if(d.strb&(1<<i))data[a+i]=d.data>>(8*i);
        }
        b.push_back({d.data,0,id,cycle+latency});++writes;
    }
    void step(const Vcluster_top& t){
        if(t.reset){require(ar.empty()&&aw.empty()&&w.empty()&&b.empty()&&r.empty(),"reset with live RAM transactions");cycle=0;return;}
        ++cycle;
        if(t.rvalid&&t.rready)r.pop_front();
        if(t.bvalid&&t.bready){
            auto s=b.front();b.pop_front();
            if(s.job>=0){
                auto& j=jobs.at(s.job);require(!j.ack,"duplicate job exit");
#ifdef HET_SHARED
                shared.verify(s.job);
#endif
                if(pool){
                    unsigned observed=0;while(observed<HET_N&&!(t.watch_ack&(1u<<observed)))++observed;
                    require(observed<HET_N && t.watch_ack==(1u<<observed),"invalid pool completion owner");
                    if(s.job<HET_N)require(observed==j.core,"initial job routed to wrong core");
                    j.core=observed;
                }else require(t.watch_ack==(1u<<j.core),"write response routed to wrong core");
#if HET_N <= 12
                require(((u64(t.watch_job)>>(5*j.core))&31u)==unsigned(s.job),"exit address does not match live job on acknowledging tile");
#endif
                require(j.expected==s.data,"incorrect exit value for "+j.name+" got "+std::to_string(s.data));
                j.ack=cycle;j.observed=s.data;
            }else require(!t.watch_ack,"ordinary write recorded as exit");
        }else require(!t.watch_ack,"exit without external response");
        bool can_r=!ar.empty()&&r.size()<16,can_w=!aw.empty()&&!w.empty()&&b.size()<16;
        bool write_first=can_r&&can_w&&(step_rng()&1);
        if(can_w&&write_first)write();if(can_r)read();if(can_w&&!write_first)write();
        if(t.arvalid&&t.arready)ar.push_back(t.araddr);
        if(t.awvalid&&t.awready)aw.push_back(t.awaddr);
        if(t.wvalid&&t.wready)w.push_back({t.wdata,t.wstrb});
    }
};
int main(int argc,char**argv){
 try{
    require(argc>=2,"sim_cluster MANIFEST [foreground_id] [latency] [stress] [cycle_limit]");
    unsigned fg=argc>2?std::stoul(argv[2]):0,latency=argc>3?std::stoul(argv[3]):10;
    bool stress=argc>4&&std::stoi(argv[4]);u64 limit=argc>5?std::stoull(argv[5]):100000000;
    std::ifstream input(argv[1]);require(bool(input),"missing manifest");
    std::vector<Job> jobs;std::vector<std::vector<unsigned>> lanes(HET_N);
    std::string line;
    while(std::getline(input,line)){
        if(line.empty()||line[0]=='#')continue;
        std::istringstream ss(line);Job j{};std::string path;
        require(bool(ss>>j.core>>j.expected>>j.name),"expected core expected name image");
        std::getline(ss>>std::ws,j.image);if(!j.image.empty()&&j.image.back()=='\r')j.image.pop_back();
        require(j.core<HET_N&&!j.image.empty()&&jobs.size()<32,"invalid job/core/window");
        lanes.at(j.core).push_back(jobs.size());jobs.push_back(j);
    }
    require(fg<jobs.size(),"foreground out of range");
    VerilatedContext ctx;ctx.threads(1);ctx.commandArgs(argc,argv);
    Vcluster_top top{&ctx};Ram mem(jobs,latency,stress);
#ifdef HET_SHARED
    if(argc>6&&std::string(argv[6])!="-")mem.shared.load(argv[6]);
    mem.pool=argc>7&&std::stoi(argv[7]);top.dyn_mode=mem.pool;
    if(mem.pool)for(unsigned i=0;i<std::min(size_t(HET_N),jobs.size());++i)require(jobs[i].core==i,"dynamic initial head order");
#endif
    std::array<u64,HET_N> busy{},wait{};bool measure=false;
    auto tick=[&](){
        top.clock=0;mem.drive(top);top.eval();
        if(measure){for(unsigned i=0;i<HET_N;i++){busy[i]+=(top.watch_run>>i)&1;wait[i]+=(top.watch_wait>>i)&1;}
            require((top.watch_error&top.watch_run)==0,"core reported error");
        }
        mem.step(top);ctx.timeInc(1);top.clock=1;top.eval();ctx.timeInc(1);
        require(!ctx.gotFinish(),"unexpected RTL finish");
    };
    top.reset=1;top.start=0;top.cfg_valid=0;top.front_job=fg;
    for(int i=0;i<5;i++)tick();top.reset=0;
    for(unsigned core=0;core<HET_N;core++)for(size_t p=0;p<lanes[core].size();p++){
        top.cfg_valid=1;top.cfg_core=core;top.cfg_head=mem.pool?(lanes[core][p]<HET_N):(p==0);top.cfg_job=lanes[core][p];
        top.cfg_has_next=(p+1<lanes[core].size());top.cfg_next=top.cfg_has_next?lanes[core][p+1]:0;tick();
    }
    top.cfg_valid=0;top.start=1;tick();top.start=0;auto release=mem.cycle;measure=true;
    while(!top.finished && mem.cycle-release<limit)tick();
    require(top.finished,"timeout");u64 last=0;
    for(const auto& j:jobs){require(j.ack>release,"missing job exit");last=std::max(last,j.ack-release);}
    require(mem.ar.empty()&&mem.aw.empty()&&mem.w.empty()&&mem.r.empty()&&mem.b.empty(),"unfinished memory transactions");
    std::cout<<"{\"cycles\":"<<last;
#ifdef HET_SHARED
    mem.shared.verify(-1);std::cout<<",\"checked_output_words\":"<<mem.shared.outputs();
#endif
    std::cout<<",\"drained_cycles\":"<<(mem.cycle-release)<<",\"reads\":"<<mem.reads<<",\"writes\":"<<mem.writes<<",\"jobs\":[";
    for(size_t k=0;k<jobs.size();k++){auto& j=jobs[k]; if(k)std::cout<<",";std::cout<<"{\"id\":"<<k<<",\"core\":"<<j.core<<",\"name\":\""<<j.name<<"\",\"completed\":"<<(j.ack-release)<<",\"result\":"<<j.observed<<"}";}
    std::cout<<"],\"cores\":[";for(int k=0;k<HET_N;k++){if(k)std::cout<<",";std::cout<<"{\"busy\":"<<busy[k]<<",\"bus_wait\":"<<wait[k]<<"}";}std::cout<<"]}\n";
    top.final();return 0;
 }catch(const std::exception&e){std::cerr<<"FAIL: "<<e.what()<<"\n";return 2;}
}
