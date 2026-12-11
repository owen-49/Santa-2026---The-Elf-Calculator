// LNS: destroy k targets (and values only they need), rebuild them from the rest of the DAG, accept if not worse.
#include <bits/stdc++.h>
using namespace std;
typedef unsigned long long u64; typedef __int128 i128;

struct HMap {
    vector<u64> keys; vector<int> vals; u64 mask = 0; size_t cnt = 0;
    void init(size_t cap) { size_t n = 16; while (n < cap * 2) n <<= 1; if (keys.size() == n) { fill(keys.begin(), keys.end(), 0); } else { keys.assign(n, 0); vals.assign(n, -1); } mask = n - 1; cnt = 0; }
    static inline u64 h(u64 x) { x ^= x >> 33; x *= 0xff51afd7ed558ccdULL; x ^= x >> 33; x *= 0xc4ceb9fe1a85ec53ULL; x ^= x >> 33; return x; }
    inline int get(u64 k) const { u64 i = h(k) & mask; while (keys[i]) { if (keys[i] == k) return vals[i]; i = (i + 1) & mask; } return -1; }
    inline bool put(u64 k, int v) { u64 i = h(k) & mask; while (keys[i]) { if (keys[i] == k) return false; i = (i + 1) & mask; } keys[i] = k; vals[i] = v; cnt++; return true; }
};

struct Puzzle { string id; u64 limit; vector<u64> starts, targets; };
struct Node { char op; int a, b; u64 v; double key; bool dead; };

static inline bool apply(char op, u64 a, u64 b, u64 lim, u64 &r) {
    switch (op) {
        case '+': r = a + b; return r <= lim;
        case '-': if (a <= b) return false; r = a - b; return true;
        case '*': { i128 p = (i128)a * b; if (p > (i128)lim) return false; r = (u64)p; return true; }
        case '/': if (b == 0 || a % b) return false; r = a / b; return r >= 1;
    }
    return false;
}

struct Rec { char op; int a, b; }; // a,b >= 0 node ids; negative -(k+1) = k-th new node of this derivation

struct G {
    Puzzle P; vector<Node> N; int nStart = 0; mt19937_64 rng;
    set<u64> tset;
    int beamW = 30, maxF1 = 300000, deepK = 3;

    bool parse(const string &js) {
        N.clear(); nStart = P.starts.size(); tset = set<u64>(P.targets.begin(), P.targets.end());
        int regNode[48]; for (int i = 0; i < 48; i++) regNode[i] = -1;
        for (int i = 0; i < nStart; i++) { N.push_back({0, i, -1, P.starts[i], -1.0, false}); regNode[i] = i; }
        size_t p = 0; int cnt = 0;
        while (true) {
            size_t q = js.find("[\"", p); if (q == string::npos) break;
            char op = js[q + 2]; int a, b, d;
            if (sscanf(js.c_str() + q + 4, ",%d,%d,%d", &a, &b, &d) != 3) return false;
            p = q + 4;
            int na = regNode[a], nb = regNode[b]; if (na < 0 || nb < 0) return false;
            u64 r; if (!apply(op, N[na].v, N[nb].v, P.limit, r)) return false;
            N.push_back({op, na, nb, r, (double)cnt++, false}); regNode[d] = N.size() - 1;
        }
        return true;
    }
    // target -> producing node (smallest key among live nodes); starts excluded
    map<u64, int> tnode;
    void computeTargets() {
        tnode.clear(); set<u64> startv(P.starts.begin(), P.starts.end());
        for (int i = nStart; i < (int)N.size(); i++) { if (N[i].dead || !tset.count(N[i].v) || startv.count(N[i].v)) continue;
            auto it = tnode.find(N[i].v); if (it == tnode.end() || N[i].key < N[it->second].key) tnode[N[i].v] = i; }
    }
    void closure(int x, vector<char> &mark) { vector<int> st{x}; while (!st.empty()) { int y = st.back(); st.pop_back(); if (y < 0 || mark[y]) continue; mark[y] = 1; if (N[y].op) { st.push_back(N[y].a); st.push_back(N[y].b); } } }
    void compact() {
        computeTargets();
        vector<char> need(N.size(), 0);
        for (auto &kv : tnode) closure(kv.second, need);
        for (int i = 0; i < nStart; i++) need[i] = 1;
        vector<int> remap(N.size(), -1); vector<Node> M;
        for (int i = 0; i < (int)N.size(); i++) if (need[i] && !N[i].dead) { remap[i] = M.size(); M.push_back(N[i]); }
        for (auto &m : M) if (m.op) { m.a = remap[m.a]; m.b = remap[m.b]; }
        N = M; computeTargets();
    }
    int length() { int c = 0; for (int i = nStart; i < (int)N.size(); i++) if (!N[i].dead) c++; return c; }
    bool schedule(vector<array<int,4>> *prog) {
        int M = N.size(); vector<int> indeg(M, 0); vector<vector<int>> users(M);
        for (int i = nStart; i < M; i++) if (!N[i].dead) { users[N[i].a].push_back(i); if (N[i].b != N[i].a) users[N[i].b].push_back(i); indeg[i] = (N[i].b != N[i].a) ? 2 : 1; }
        priority_queue<pair<double,int>, vector<pair<double,int>>, greater<>> pq;
        vector<int> order;
        for (int i = 0; i < nStart; i++) for (int u : users[i]) if (--indeg[u] == 0) pq.push({N[u].key, u});
        while (!pq.empty()) { int x = pq.top().second; pq.pop(); order.push_back(x); for (int u : users[x]) if (--indeg[u] == 0) pq.push({N[u].key, u}); }
        vector<int> last(M, -1);
        for (int i = 0; i < (int)order.size(); i++) { auto &n = N[order[i]]; last[n.a] = max(last[n.a], i); last[n.b] = max(last[n.b], i); }
        vector<int> rg(M, -1); int owner[48]; for (int r = 0; r < 48; r++) owner[r] = -1;
        for (int i = 0; i < nStart; i++) { rg[i] = i; owner[i] = i; }
        if (prog) prog->clear();
        for (int i = 0; i < (int)order.size(); i++) {
            int x = order[i]; auto &n = N[x]; int ra = rg[n.a], rb = rg[n.b];
            for (int r = 0; r < 48; r++) if (owner[r] >= 0 && last[owner[r]] <= i) owner[r] = -1;
            int d = -1; for (int r = 0; r < 48; r++) if (owner[r] < 0) { d = r; break; }
            if (d < 0) return false;
            owner[d] = x; rg[x] = d;
            if (prog) prog->push_back({(int)n.op, ra, rb, d});
        }
        return true;
    }


    vector<vector<int>> users;
    void buildUsers() { users.assign(N.size(), {}); for (int i = nStart; i < (int)N.size(); i++) if (!N[i].dead) { users[N[i].a].push_back(i); if (N[i].b != N[i].a) users[N[i].b].push_back(i); } }
    void downstream(int u, vector<char> &D) { D.assign(N.size(), 0); vector<int> st{u}; while (!st.empty()) { int y = st.back(); st.pop_back(); if (D[y]) continue; D[y] = 1; for (int z : users[y]) st.push_back(z); } }
    unordered_map<u64, vector<int>> vmap;
    void buildV() { vmap.clear(); for (int i = 0; i < (int)N.size(); i++) if (!N[i].dead) vmap[N[i].v].push_back(i); }
    int findNode(u64 v, const vector<char> &forb, int h) { auto it = vmap.find(v); if (it == vmap.end()) return -1; for (int x : it->second) if (!forb[x] && x != h && !N[x].dead) return x; return -1; }
    bool altDerive(int u, int h, Rec &r) {
        vector<char> D; downstream(u, D);
        u64 U = N[u].v, L = P.limit;
        vector<int> cand; for (int p = 0; p < (int)N.size(); p++) if (!N[p].dead && !D[p] && p != h) cand.push_back(p);
        shuffle(cand.begin(), cand.end(), rng);
        for (int p : cand) {
            u64 a = N[p].v; int q;
            if (U > a) { q = findNode(U - a, D, h); if (q >= 0) { r = {'+', p, q}; return true; } }
            if (a > U) { q = findNode(a - U, D, h); if (q >= 0) { r = {'-', p, q}; return true; } }
            if (U + a <= L) { q = findNode(U + a, D, h); if (q >= 0) { r = {'-', q, p}; return true; } }
            if (a >= 2 && U % a == 0) { q = findNode(U / a, D, h); if (q >= 0) { r = {'*', p, q}; return true; } }
            if ((i128)U * a <= (i128)L && a >= 2) { q = findNode(U * a, D, h); if (q >= 0) { r = {'/', q, p}; return true; } }
            if (a % U == 0 && a != U) { q = findNode(a / U, D, h); if (q >= 0) { r = {'/', p, q}; return true; } }
        }
        return false;
    }
    bool killNode(int h) {
        if (h < nStart || N[h].dead) return false;
        computeTargets();
        auto it = tnode.find(N[h].v); bool isT = (it != tnode.end() && it->second == h);
        vector<Node> backup = N; int len0 = length();
        buildV();
        if (isT) {
            vector<int> &vs = vmap[N[h].v]; int other = -1; for (int x : vs) if (x != h && !N[x].dead && x >= nStart) other = x;
            if (other < 0) return false;
        }
        buildUsers(); buildV();
        vector<int> us = users[h];
        for (int u : us) {
            Rec r; if (!altDerive(u, h, r)) { N = backup; return false; }
            N[u].op = r.op; N[u].a = r.a; N[u].b = r.b;
            buildUsers();
        }
        N[h].dead = true;
        compact();
        if (length() >= len0 || !schedule(nullptr)) { N = backup; return false; }
        return true;
    }
};
static string toJson(const vector<array<int,4>> &p) {
    string s = "["; char buf[64];
    for (size_t i = 0; i < p.size(); i++) { snprintf(buf, sizeof buf, "%s[\"%c\",%d,%d,%d]", i ? "," : "", (char)p[i][0], p[i][1], p[i][2], p[i][3]); s += buf; }
    return s + "]";
}


int main(int argc, char **argv) {
    ifstream in(argv[1]); string line; map<string, Puzzle> pz;
    while (getline(in, line)) { istringstream ss(line); Puzzle p; int n, m; ss >> p.id >> p.limit >> n; p.starts.resize(n); for (auto &x : p.starts) ss >> x; ss >> m; p.targets.resize(m); for (auto &x : p.targets) ss >> x; pz[p.id] = p; }
    int from = argc > 4 ? atoi(argv[4]) : 0, to = argc > 5 ? atoi(argv[5]) : 1 << 30;
    ifstream pin(argv[2]); FILE *out = fopen(argv[3], "w"); long long tot0 = 0, tot1 = 0; int idx = 0;
    while (getline(pin, line)) {
        if (line.empty()) continue;
        int cur = idx++; if (cur < from || cur >= to) continue;
        istringstream ss(line); string id; int c; ss >> id >> c; string js; getline(ss, js);
        G g; g.P = pz[id]; g.rng.seed(cur * 7919 + 17);
        if (!g.parse(js)) { fprintf(stderr, "parse fail %s\n", id.c_str()); continue; }
        g.compact(); int L0 = g.length();
        bool imp = true; int rounds = 0;
        while (imp && rounds < 20) { imp = false; rounds++;
            for (int h = (int)g.N.size() - 1; h >= g.nStart; h--) { if (h < (int)g.N.size() && g.killNode(h)) imp = true; }
        }
        vector<array<int,4>> pg; bool ok = g.schedule(&pg);
        if (!ok) { fprintf(stderr, "sched fail %s\n", id.c_str()); continue; }
        tot0 += c; tot1 += pg.size();
        fprintf(out, "%s %d %s\n", id.c_str(), (int)pg.size(), toJson(pg).c_str()); fflush(out);
        if ((int)pg.size() < c) fprintf(stderr, "%s %d -> %d\n", id.c_str(), c, (int)pg.size());
    }
    fprintf(stderr, "total %lld -> %lld\n", tot0, tot1);
}
