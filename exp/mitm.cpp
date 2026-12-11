#include <iostream>
#include <fstream>
#include <sstream>
#include <vector>
#include <string>
#include <unordered_set>
#include <algorithm>
#include <chrono>
#include <cctype>
using namespace std;
using u64 = unsigned long long;

// minimal CSV row parse: find quoted JSON arrays
static string slurp(const string& p){ ifstream f(p); stringstream ss; ss<<f.rdbuf(); return ss.str(); }

vector<u64> parseArr(const string& s){
    vector<u64> v; size_t i=0;
    while(i<s.size() && s[i]!='[') i++;
    i++;
    while(i<s.size() && s[i]!=']'){
        while(i<s.size() && !isdigit((unsigned char)s[i])) i++;
        if(i>=s.size()||s[i]==']') break;
        u64 x=0; while(i<s.size() && isdigit((unsigned char)s[i])) x=x*10+(s[i++]-'0');
        v.push_back(x);
    }
    return v;
}

struct Puzzle { string id; vector<u64> starts, targets; u64 cap; };

int main(int argc,char**argv){
    string path=argv[1]; string want=argv[2];
    string data=slurp(path);
    // split lines
    vector<string> lines; { string cur; for(char c:data){ if(c=='\n'){lines.push_back(cur);cur.clear();} else if(c!='\r') cur+=c;} if(!cur.empty()) lines.push_back(cur);}
    Puzzle pz; bool found=false;
    for(size_t li=1; li<lines.size(); ++li){
        string& L=lines[li];
        if(L.rfind(want,0)!=0) continue;
        // parse CSV respecting quotes
        vector<string> cells; string cur; bool q=false;
        for(char c:L){ if(c=='"'){q=!q;cur+=c;} else if(c==','&&!q){cells.push_back(cur);cur.clear();} else cur+=c; }
        cells.push_back(cur);
        pz.id=cells[0]; pz.starts=parseArr(cells[1]); pz.targets=parseArr(cells[2]); pz.cap=stoll(cells[3]);
        found=true; break;
    }
    if(!found){ cerr<<"not found\n"; return 1; }
    cerr<<"puzzle "<<pz.id<<" starts="<<pz.starts.size()<<" targets="<<pz.targets.size()<<" cap="<<pz.cap<<"\n";

    auto t0=chrono::steady_clock::now();
    // S1: reachable <=1 op (including starts, cost0)
    unordered_set<u64> S1(pz.starts.begin(), pz.starts.end());
    vector<u64> base=pz.starts;
    for(size_t i=0;i<base.size();++i)for(size_t j=0;j<base.size();++j){
        u64 a=base[i],b=base[j];
        if(a+b<=pz.cap) S1.insert(a+b);
        if(a>b) S1.insert(a-b);
        if(a<=pz.cap/b) S1.insert(a*b);
        if(b&&a%b==0) S1.insert(a/b);
    }
    vector<u64> v1(S1.begin(),S1.end()); sort(v1.begin(),v1.end());
    // S2 from S1 x S1
    unordered_set<u64> S2(S1.begin(),S1.end());
    for(u64 a:v1) for(u64 b:v1){
        u64 v=a+b; if(v<=pz.cap) S2.insert(v);
        if(a>b) S2.insert(a-b);
        if(a<=pz.cap/b) S2.insert(a*b);
        if(b&&a%b==0) S2.insert(a/b);
    }
    vector<u64> v2(S2.begin(),S2.end()); sort(v2.begin(),v2.end());
    auto ms=[&]{ return chrono::duration_cast<chrono::milliseconds>(chrono::steady_clock::now()-t0).count(); };
    cerr<<"S1="<<v1.size()<<" S2="<<v2.size()<<" t="<<ms()<<"ms\n";
    // S3 from S2 x S2 (huge)
    unordered_set<u64> S3; S3.reserve(1<<22);
    for(size_t i=0;i<v2.size();++i){ u64 a=v2[i];
        for(size_t j=0;j<v2.size();++j){ u64 b=v2[j];
            u64 v=a+b; if(v<=pz.cap) S3.insert(v);
            if(a>b) S3.insert(a-b);
            if(a<=pz.cap/b) S3.insert(a*b);
            if(b&&a%b==0) S3.insert(a/b);
        }
        if(i%2000==0){ cerr<<"  i="<<i<<" S3="<<S3.size()<<" t="<<ms()<<"ms\r"; }
    }
    cerr<<"\nS3="<<S3.size()<<" t="<<ms()<<"ms\n";
    // check targets: t = a op b with a in S2, b in S3 (or symmetric)
    int hit=0;
    vector<pair<u64,string>> res;
    for(u64 t:pz.targets){
        bool ok=false; string how;
        // t = a+b: a in S2, b=t-a in S3 ; also b in S2 side covered since S2 subset S3
        for(u64 a:v2){
            if(a>=t) break; u64 b=t-a; if(S3.count(b)){ ok=true; how="a+b"; break; }
        }
        if(!ok) for(u64 a:v2){ if(a>t) break; if(t%a==0 && S3.count(t/a)){ ok=true; how="a*b"; break; } }
        if(!ok) for(u64 a:v2){ u64 b=a-t; if(b>0 && S3.count(b)){ ok=true; how="a-b"; break; } }
        if(!ok) for(u64 a:v2){ if(a%t==0 && S3.count(a/t)){ ok=true; how="a/b"; break; } }
        if(ok) hit++;
        res.push_back({t, ok?how:"MISS"});
    }
    cerr<<"hits "<<hit<<"/"<<pz.targets.size()<<"\n";
    for(auto&r:res) cout<<r.first<<" "<<r.second<<"\n";
    return 0;
}
