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

struct LNS {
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

    // ------------- repair search over a pool of node ids -------------
    vector<int> pool; HMap PS; vector<u64> f1v; vector<Rec> f1r; HMap F1;
    void buildPool() {
        pool.clear(); for (int i = 0; i < (int)N.size(); i++) if (!N[i].dead) pool.push_back(i);
        PS.init(pool.size() + 16); for (int id : pool) PS.put(N[id].v, id);
        size_t cap = min((size_t)maxF1, pool.size() * pool.size() * 2 + 64);
        F1.init(cap); f1v.clear(); f1r.clear();
        const char ops[4] = {'+', '-', '*', '/'};
        for (size_t i = 0; i < pool.size(); i++) for (size_t j = 0; j < pool.size(); j++) for (char op : ops) {
            if ((op == '+' || op == '*') && j < i) continue;
            u64 r; if (!apply(op, N[pool[i]].v, N[pool[j]].v, P.limit, r)) continue;
            if (PS.get(r) >= 0) continue;
            if (F1.cnt * 2 + 2 > F1.keys.size()) return;
            if (F1.put(r, f1v.size())) { f1v.push_back(r); f1r.push_back({op, pool[i], pool[j]}); }
        }
    }
    inline int inv(u64 T, u64 c, u64 *X, char *op, char *side) {
        int n = 0; u64 L = P.limit;
        if (T > c) { X[n] = T - c; op[n] = '+'; side[n++] = 0; }
        if (T + c <= L) { X[n] = T + c; op[n] = '-'; side[n++] = 0; }
        if (c > T) { X[n] = c - T; op[n] = '-'; side[n++] = 1; }
        if (c >= 2 && T % c == 0) { X[n] = T / c; op[n] = '*'; side[n++] = 0; }
        if (c >= 2 && (i128)T * c <= (i128)L) { X[n] = T * c; op[n] = '/'; side[n++] = 0; }
        if (T >= 2 && c % T == 0 && c != T) { X[n] = c / T; op[n] = '/'; side[n++] = 1; }
        return n;
    }
    // shallow: depth <= maxd (maxd <= 3). out lists new nodes; last produces T. returns depth or -1
    int shallow(u64 T, int maxd, vector<Rec> &out) {
        out.clear();
        if (PS.get(T) >= 0) return 0;
        if (maxd >= 1) { int k = F1.get(T); if (k >= 0) { out.push_back(f1r[k]); return 1; } }
        u64 X[6]; char op[6], sd[6];
        if (maxd >= 2) {
            for (int c : pool) { int n = inv(T, N[c].v, X, op, sd); for (int q = 0; q < n; q++) { int k = F1.get(X[q]); if (k >= 0) {
                out.push_back(f1r[k]); out.push_back(sd[q] ? Rec{op[q], c, -1} : Rec{op[q], -1, c}); return 2; } } }
        }
        if (maxd >= 3) {
            for (size_t k = 0; k < f1v.size(); k++) { int n = inv(T, f1v[k], X, op, sd); for (int q = 0; q < n; q++) { int j = F1.get(X[q]); if (j >= 0) {
                out.push_back(f1r[j]); out.push_back(f1r[k]); out.push_back(sd[q] ? Rec{op[q], -2, -1} : Rec{op[q], -1, -2}); return 3; } } }
            for (int d : pool) { u64 Z[6]; char o1[6], s1[6]; int n1 = inv(T, N[d].v, Z, o1, s1);
                for (int q1 = 0; q1 < n1; q1++) { if (Z[q1] > P.limit || PS.get(Z[q1]) >= 0) continue;
                    for (int c : pool) { int n2 = inv(Z[q1], N[c].v, X, op, sd); for (int q = 0; q < n2; q++) { int k = F1.get(X[q]); if (k >= 0) {
                        out.push_back(f1r[k]); out.push_back(sd[q] ? Rec{op[q], c, -1} : Rec{op[q], -1, c});
                        out.push_back(s1[q1] ? Rec{o1[q1], d, -2} : Rec{o1[q1], -2, d}); return 3; } } } } }
        }
        return -1;
    }
    // beam over residual y with pair moves (y-r)/v, (y+r)/v, y/v and single moves y-s, s-y, y+s.
    struct BN { u64 y; int par; char op; int s1, s2; int cost; };
    int repair(u64 T, int budget, vector<Rec> &out) {
        out.clear();
        if (budget <= 0) return -1;
        int d = shallow(T, min(budget, budget >= 3 ? 3 : budget), out);
        if (d >= 0) return d;
        if (budget <= 3) return -1;
        vector<BN> nodes; nodes.push_back({T, -1, 0, -1, -1, 0});
        vector<vector<int>> lv(budget + 3); lv[0].push_back(0);
        unordered_map<u64, int> seen; seen[T] = 0;
        int best = budget + 1, bestNode = -1; vector<Rec> bestTail;
        vector<Rec> tail;
        auto add = [&](u64 y, int par, char op, int s1, int s2, int cost) {
            if (y == 0 || y > P.limit || cost >= best) return;
            auto it = seen.find(y); if (it != seen.end() && it->second <= cost) return; seen[y] = cost;
            int id = nodes.size(); nodes.push_back({y, par, op, s1, s2, cost});
            int rem = best - 1 - cost; if (rem >= 0) { int dd = shallow(y, min(rem, 1), tail); if (dd >= 0 && cost + dd < best) { best = cost + dd; bestNode = id; bestTail = tail; } }
            lv[cost].push_back(id);
        };
        for (int c = 0; c < best && c <= budget + 1; c++) {
            auto &L = lv[c]; if (L.empty()) continue;
            sort(L.begin(), L.end(), [&](int a, int b) { return nodes[a].y < nodes[b].y; });
            if ((int)L.size() > beamW) L.resize(beamW);
            int rk = 0;
            for (int id : L) {
                u64 y = nodes[id].y;
                if (c > 0) { int rem = best - 1 - c; int dmax = min(rem, rk < deepK ? 3 : 2); rk++;
                    if (dmax >= 2) { int dd = shallow(y, dmax, tail); if (dd >= 0 && c + dd < best) { best = c + dd; bestNode = id; bestTail = tail; } } }
                for (int vi : pool) { u64 v = N[vi].v;
                    if (v >= 2 && v <= y) { u64 r = y % v;
                        if (r == 0) add(y / v, id, 'D', vi, -1, c + 1);
                        else { int j = PS.get(r); if (j >= 0) add((y - r) / v, id, 'P', vi, j, c + 2);
                               int k = PS.get(v - r); if (k >= 0 && y + (v - r) <= P.limit) add((y + v - r) / v, id, 'Q', vi, k, c + 2); } }
                    if (v < y && v >= (y >> 16)) add(y - v, id, 'S', vi, -1, c + 1);
                    if (v > y && v - y < y) add(v - y, id, 'R', vi, -1, c + 1);
                }
            }
        }
        if (bestNode < 0) return -1;
        // forward: tail builds nodes[bestNode].y; then undo moves from bestNode up to root
        out = bestTail; int curRef;
        if (out.empty()) curRef = PS.get(nodes[bestNode].y); else curRef = -(int)out.size();
        for (int x = bestNode; nodes[x].par != -1; x = nodes[x].par) {
            auto &n = nodes[x];
            switch (n.op) {
                case 'D': out.push_back({'*', curRef, n.s1}); break;
                case 'P': out.push_back({'*', curRef, n.s1}); out.push_back({'+', -(int)out.size(), n.s2}); break;
                case 'Q': out.push_back({'*', curRef, n.s1}); out.push_back({'-', -(int)out.size(), n.s2}); break;
                case 'S': out.push_back({'+', curRef, n.s1}); break;
                case 'R': out.push_back({'-', n.s1, curRef}); break;
            }
            curRef = -(int)out.size();
        }
        return out.size();
    }
    // append derivation nodes; returns false if values inconsistent
    bool appendRec(const vector<Rec> &rec, double key, u64 expect) {
        int base = N.size();
        for (size_t q = 0; q < rec.size(); q++) {
            auto &r = rec[q]; int a = r.a < 0 ? base + (-r.a - 1) : r.a, b = r.b < 0 ? base + (-r.b - 1) : r.b;
            u64 v; if (!apply(r.op, N[a].v, N[b].v, P.limit, v)) return false;
            N.push_back({r.op, a, b, v, key - 0.0001 * (rec.size() - q), false});
        }
        return rec.empty() || expect == 0 || N.back().v == expect;
    }


    // ---------- joint pair move: one new shared helper X (in F1) serving two targets ----------
    struct JR { int type; int p, q, y; char o1, s1, o2, s2; };
    template<class F> void enumCands(u64 T, F f) {
        u64 X[6], Z[6]; char op[6], sd[6], op2[6], sd2[6];
        for (int p : pool) { int n = inv(T, N[p].v, X, op, sd); for (int i = 0; i < n; i++) if (f(X[i], 1, JR{1, p, -1, -1, op[i], sd[i], 0, 0})) return; }
        if (T % 2 == 0) if (f(T / 2, 1, JR{2, -1, -1, -1, '+', 0, 0, 0})) return;
        { u64 r = (u64)sqrtl((long double)T); while (r * r > T) r--; while ((r + 1) * (r + 1) <= T) r++; if (r * r == T && f(r, 1, JR{2, -1, -1, -1, '*', 0, 0, 0})) return; }
        for (int q : pool) { int n = inv(T, N[q].v, Z, op2, sd2);
            for (int j = 0; j < n; j++) { if (Z[j] > P.limit || PS.get(Z[j]) >= 0) continue;
                for (int p : pool) { int m = inv(Z[j], N[p].v, X, op, sd); for (int i = 0; i < m; i++) if (f(X[i], 2, JR{3, p, q, -1, op[i], sd[i], op2[j], sd2[j]})) return; } } }
        if (useF1Y) for (size_t k = 0; k < f1v.size(); k++) { int n = inv(T, f1v[k], X, op, sd); for (int i = 0; i < n; i++) if (f(X[i], 2, JR{4, -1, -1, (int)k, op[i], sd[i], 0, 0})) return; }
    }
    bool useF1Y = true;
    HMap C1; vector<u64> c1keys;
    // append recipe nodes for T given X is new node ref xr; returns nodes appended
    void emitJR(const JR &r, int xr, vector<Rec> &out) {
        auto two = [&](char o, char sd, int a, int b) { return sd ? Rec{o, b, a} : Rec{o, a, b}; };
        if (r.type == 1) out.push_back(two(r.o1, r.s1, xr, r.p));
        else if (r.type == 2) out.push_back({r.o1, xr, xr});
        else if (r.type == 3) { out.push_back(two(r.o1, r.s1, xr, r.p)); int zr = -(int)out.size(); out.push_back(two(r.o2, r.s2, zr, r.q)); }
        else { out.push_back(f1r[r.y]); int yr = -(int)out.size(); out.push_back(two(r.o1, r.s1, xr, yr)); }
    }
    // try to rebuild targets t1,t2 (values) jointly with cost <= budget; returns cost or -1
    int jointPair(u64 T1, u64 T2, int budget, vector<Rec> &out) {
        if (budget < 3) return -1;
        C1.init(1 << 21); 
        enumCands(T1, [&](u64 X, int c, const JR &) { if (X == 0 || X > P.limit || PS.get(X) >= 0) return false; int k = F1.get(X); if (k < 0) return false;
            u64 i = HMap::h(X) & C1.mask; while (C1.keys[i]) { if (C1.keys[i] == X) { if (c < C1.vals[i]) C1.vals[i] = c; return false; } i = (i + 1) & C1.mask; }
            if (C1.cnt * 2 + 2 > C1.keys.size()) return true; C1.keys[i] = X; C1.vals[i] = c; C1.cnt++; return false; });
        int best = budget + 1; u64 bX = 0; int bc1 = 0, bc2 = 0; JR r2{};
        enumCands(T2, [&](u64 X, int c, const JR &r) { int c1 = C1.get(X); if (c1 < 0) return false; int tot = 1 + c1 + c; if (tot < best) { best = tot; bX = X; bc1 = c1; bc2 = c; r2 = r; } return best <= 3; });
        if (!bX) return -1;
        JR r1{}; bool got = false;
        enumCands(T1, [&](u64 X, int c, const JR &r) { if (X == bX && c == bc1) { r1 = r; got = true; return true; } return false; });
        if (!got) return -1;
        out.clear(); out.push_back(f1r[F1.get(bX)]);
        emitJR(r1, -1, out); emitJR(r2, -1, out);
        (void)bc2;
        return out.size();
    }
    long pairTried = 0, pairHit = 0;
    bool pairStep() {
        computeTargets();
        vector<int> tl; for (auto &kv : tnode) tl.push_back(kv.second);
        if (tl.size() < 2) return false;
        int M = N.size();
        int t1 = tl[rng() % tl.size()], t2 = tl[rng() % tl.size()]; if (t1 == t2) return false;
        vector<char> other(M, 0), mine(M, 0);
        for (int t : tl) if (t != t1 && t != t2) closure(t, other);
        closure(t1, mine); closure(t2, mine);
        if (other[t1] || other[t2]) return false;
        vector<int> rem; for (int i = nStart; i < M; i++) if (mine[i] && !other[i] && !N[i].dead) rem.push_back(i);
        int removed = rem.size(); if (removed < 4) return false;
        vector<Node> backup = N;
        u64 T1 = N[t1].v, T2 = N[t2].v; double k1 = N[t1].key, k2 = N[t2].key;
        for (int i : rem) N[i].dead = true;
        buildPool();
        vector<Rec> rec; pairTried++;
        int c = jointPair(T1, T2, removed - 1, rec);
        if (c < 0) { N = backup; return false; }
        if (!appendRec(rec, min(k1, k2), 0)) { N = backup; return false; }
        compact(); computeTargets();
        if (!tnode.count(T1) || !tnode.count(T2) || !schedule(nullptr)) { N = backup; return false; }
        pairHit++;
        return true;
    }

    // one LNS move
    bool step(int k) {
        computeTargets();
        vector<int> tl; for (auto &kv : tnode) tl.push_back(kv.second);
        if (tl.empty()) return false;
        int M = N.size();
        // users count
        vector<int> usedBy(M, 0); for (int i = nStart; i < M; i++) if (!N[i].dead) { usedBy[N[i].a]++; usedBy[N[i].b]++; }
        // pick seed target and related ones (sharing closure)
        vector<int> chosen; chosen.push_back(tl[rng() % tl.size()]);
        vector<char> cl0(M, 0); closure(chosen[0], cl0);
        vector<pair<int,int>> rel;
        for (int t : tl) { if (t == chosen[0]) continue; vector<char> c2(M, 0); closure(t, c2); int sh = 0; for (int i = nStart; i < M; i++) if (cl0[i] && c2[i]) sh++; rel.push_back({-(sh * 4 + (int)(rng() % 4)), t}); }
        sort(rel.begin(), rel.end());
        for (auto &p : rel) { if ((int)chosen.size() >= k) break; if (rng() % 3 == 0 && (int)rel.size() > k) continue; chosen.push_back(p.second); }
        // removal set: nodes in closure of chosen but not in closure of any other target
        vector<char> other(M, 0), mine(M, 0);
        set<int> cs(chosen.begin(), chosen.end());
        for (int t : tl) if (!cs.count(t)) closure(t, other);
        for (int t : chosen) closure(t, mine);
        vector<int> rem; for (int i = nStart; i < M; i++) if (mine[i] && !other[i] && !N[i].dead) rem.push_back(i);
        // a chosen target node used by others cannot be removed: drop such targets
        vector<int> tgt; for (int t : chosen) if (!other[t]) tgt.push_back(t);
        if (tgt.empty() || rem.empty()) return false;
        int removed = rem.size();
        vector<Node> backup = N;
        for (int i : rem) N[i].dead = true;
        shuffle(tgt.begin(), tgt.end(), rng);
        int added = 0;
        vector<Rec> rec;
        for (int t : tgt) {
            u64 T = backup[t].v;
            buildPool();
            if (PS.get(T) >= 0) continue;
            int budget = removed - added;
            int c = repair(T, budget, rec);
            if (c < 0) { N = backup; return false; }
            if (!appendRec(rec, backup[t].key, T)) { N = backup; return false; }
            added += c;
            if (added > removed) { N = backup; return false; }
        }
        compact();
        if (!schedule(nullptr)) { N = backup; return false; }
        return true;
    }
};

static string toJson(const vector<array<int,4>> &p) {
    string s = "["; char buf[64];
    for (size_t i = 0; i < p.size(); i++) { snprintf(buf, sizeof buf, "%s[\"%c\",%d,%d,%d]", i ? "," : "", (char)p[i][0], p[i][1], p[i][2], p[i][3]); s += buf; }
    return s + "]";
}

int main(int argc, char **argv) {
    // lns puzzles.txt programs.txt out.txt seconds_per_puzzle [from] [to]
    ifstream in(argv[1]); string line; map<string, Puzzle> pz;
    while (getline(in, line)) { istringstream ss(line); Puzzle p; int n, m; ss >> p.id >> p.limit >> n; p.starts.resize(n); for (auto &x : p.starts) ss >> x; ss >> m; p.targets.resize(m); for (auto &x : p.targets) ss >> x; pz[p.id] = p; }
    double secs = argc > 4 ? atof(argv[4]) : 10; int from = argc > 5 ? atoi(argv[5]) : 0, to = argc > 6 ? atoi(argv[6]) : 1 << 30;
    int kmax = getenv("KMAX") ? atoi(getenv("KMAX")) : 3;
    int pairPct = getenv("PAIR") ? atoi(getenv("PAIR")) : 0;
    int beamW = getenv("LBEAM") ? atoi(getenv("LBEAM")) : 30;
    ifstream pin(argv[2]); FILE *out = fopen(argv[3], "w"); long long tot0 = 0, tot1 = 0; int idx = 0;
    while (getline(pin, line)) {
        if (line.empty()) continue;
        int cur = idx++; if (cur < from || cur >= to) continue;
        istringstream ss(line); string id; int c; ss >> id >> c; string js; getline(ss, js);
        LNS L; L.P = pz[id]; L.rng.seed(cur * 7919 + 17); L.beamW = beamW; if (getenv("DEEPK")) L.deepK = atoi(getenv("DEEPK"));
        if (!L.parse(js)) { fprintf(stderr, "parse fail %s\n", id.c_str()); continue; }
        L.compact();
        vector<Node> bestN = L.N; int bestLen = L.length(), L0 = bestLen;
        auto t0 = chrono::steady_clock::now(); long it = 0, acc = 0;
        while (chrono::duration<double>(chrono::steady_clock::now() - t0).count() < secs) {
            int k = 1 + L.rng() % kmax; it++;
            bool ok2 = (L.rng() % 100 < pairPct) ? L.pairStep() : L.step(k);
            if (ok2) { acc++; int len = L.length(); if (len < bestLen) { bestLen = len; bestN = L.N; } }
        }
        L.N = bestN; vector<array<int,4>> pg; bool ok = L.schedule(&pg);
        if (!ok) { fprintf(stderr, "sched fail %s\n", id.c_str()); continue; }
        tot0 += c; tot1 += pg.size();
        fprintf(out, "%s %d %s\n", id.c_str(), (int)pg.size(), toJson(pg).c_str()); fflush(out);
        fprintf(stderr, "%s %d -> %d (iters %ld acc %ld pair %ld/%ld)\n", id.c_str(), L0, (int)pg.size(), it, acc, L.pairHit, L.pairTried);
    }
    fprintf(stderr, "total %lld -> %lld\n", tot0, tot1);
}
