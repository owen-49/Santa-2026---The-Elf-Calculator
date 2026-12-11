#include "../src/elfcore.hpp"
#include <fstream>
#include <iostream>
#include <random>
int main(int argc,char**argv){
    std::vector<Puzzle> ps; loadPuzzles("puzzles.csv", ps);
    std::string data; { std::ifstream f(argv[1]); std::stringstream ss; ss<<f.rdbuf(); data=ss.str(); }
    std::unordered_map<std::string,std::vector<Ins>> progs;
    { size_t pos=0; bool header=true; int idCol=0,progCol=1;
      while(pos<data.size()){ size_t e=data.find('\n',pos); if(e==std::string::npos)e=data.size(); std::string line=data.substr(pos,e-pos); pos=e+1;
        auto c=splitCSV(line);
        if(header){header=false; for(size_t i=0;i<c.size();i++){ if(c[i]=="id")idCol=i; if(c[i]=="program")progCol=i;} continue;}
        std::vector<Ins> pr; if(parseProgram(c[progCol],pr)) progs[c[idCol]]=pr; } }
    int ok=0,bad=0;
    for(auto&p:ps){
        auto it=progs.find(p.id); if(it==progs.end())continue;
        auto sim=simulateProgram(p,it->second);
        if(!sim.ok){ std::cerr<<p.id<<" sim fail "<<sim.err<<"\n"; continue; }
        std::mt19937_64 rng(1);
        auto code=scheduleDag(p,sim.nodes,rng,200);
        if(code && code->size()==it->second.size()) ok++; else { bad++; std::cerr<<p.id<<" schedule fail nodes="<<sim.nodes.size()<<" len="<<it->second.size()<<"\n"; if(getenv("STOP1")) break; }
    }
    std::cerr<<"schedule ok="<<ok<<" bad="<<bad<<"\n";
    return 0;
}
