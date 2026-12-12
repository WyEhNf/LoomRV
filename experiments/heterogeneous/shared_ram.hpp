// Optional checking hooks in the memory slave, never visible to the DUT.
#include <unordered_map>
struct SharedRam {
    struct Cell {u32 initial=0,value=0,golden=0,mask=0;int owner=-2;};
    std::unordered_map<u32,Cell> cells;
    bool selected(u32 a)const{return (a>>24)==0x40||(a>>24)==0x41;}
    void load(const char* path){
        std::ifstream f(path);require(bool(f),"missing shared-memory fixture");
        std::string kind,addr,val;int owner;
        while(f>>kind>>addr>>val>>owner){
            u32 a=std::stoul(addr,nullptr,16),v=std::stoul(val,nullptr,16);
            require(selected(a)&&!(a&3),"invalid shared fixture word");
            auto &c=cells[a];
            if(kind=="I"){c.initial=c.value=v;}
            else{require(kind=="O","bad shared fixture record");c.golden=v;c.owner=owner;}
        }
    }
    u32 read(u32 a)const{
        auto it=cells.find(a);return it==cells.end()?0:it->second.value;
    }
    void write(u32 a,u32 data,u32 strb){
        require((a>>24)==0x40,"write to read-only shared input");
        auto &c=cells[a];
        for(unsigned i=0;i<4;i++)if(strb&(1u<<i)){
            u32 mask=255u<<(8*i);c.value=(c.value&~mask)|(data&mask);c.mask|=1u<<i;
        }
    }
    void verify(int owner)const{
        for(const auto& pair:cells){
            auto &c=pair.second;
            if(c.owner<0||(owner>=0&&c.owner!=owner))continue;
            require(c.mask==15&&c.golden==c.value,"unpublished/incorrect shared output at "+
                std::to_string(pair.first)+" owner "+std::to_string(c.owner)+" expected "+std::to_string(c.golden)+" observed "+std::to_string(c.value));
        }
    }
    size_t outputs()const{size_t out=0;for(const auto&p:cells)out+=p.second.owner>=0;return out;}
};
