// lns.cpp - DAG-level Large Neighborhood Search optimizer for Santa 2026.
// Original implementation.
//
// The search state is a value DAG: one node per distinct value, with its
// producing operation and source *values*.  Cost = number of non-start nodes.
// Moves delete nodes and re-derive the affected values from the surviving pool
// with exact one-operation matching (or two operations through one fresh
// helper).  A move is kept only if the resulting DAG is shorter (or equal-cost
// with small probability, as a diversification kick).  Every new best is
// scheduled into <=48 registers and replayed with the exact referee before it
// is written out.
#include "elfcore.hpp"
#include <thread>
#include <mutex>
#include <atomic>
#include <fstream>
#include <iostream>

// ---------- flat hash map u64 -> int ----------
struct ValMap {
    static constexpr int LOG = 10;  // 1024 slots; DAGs stay small
    static constexpr int SZ = 1 << LOG;
    static constexpr int MASK = SZ - 1;
    u64 k[SZ];
    int v[SZ];
    void clear() { memset(k, 0, sizeof k); memset(v, -1, sizeof v); }
    void put(u64 key, int val) {
        u64 h = key * 0x9E3779B97F4A7C15ULL;
        int i = (int)(h >> (64 - LOG));
        while (k[i] != 0 && k[i] != key) i = (i + 1) & MASK;
        k[i] = key; v[i] = val;
    }
    int get(u64 key) const {
        if (key == 0) return -1;
        u64 h = key * 0x9E3779B97F4A7C15ULL;
        int i = (int)(h >> (64 - LOG));
        while (k[i] != 0) {
            if (k[i] == key) return v[i];
            i = (i + 1) & MASK;
        }
        return -1;
    }
};

struct N2 { u64 v; char op; u64 s1, s2; long long pos; };  // op 'S' -> start value

struct State {
    std::vector<N2> nodes;
    ValMap pos;
    std::unordered_map<u64, std::vector<int>> cons;

    int cost() const {
        int c = 0;
        for (const auto& n : nodes) if (n.op != 'S') c++;
        return c;
    }
    void reindex() {
        pos.clear();
        cons.clear();
        for (size_t i = 0; i < nodes.size(); i++) {
            pos.put(nodes[i].v, (int)i);
            if (nodes[i].op != 'S') {
                cons[nodes[i].s1].push_back((int)i);
                cons[nodes[i].s2].push_back((int)i);
            }
        }
    }
    void prune(const std::unordered_set<u64>& tset) {
        int n = (int)nodes.size();
        std::vector<char> need(n, 0);
        std::vector<int> stack;
        for (int i = 0; i < n; i++) if (tset.count(nodes[i].v)) { need[i] = 1; stack.push_back(i); }
        while (!stack.empty()) {
            int u = stack.back(); stack.pop_back();
            const N2& nd = nodes[u];
            if (nd.op == 'S') continue;
            int a = pos.get(nd.s1), b = pos.get(nd.s2);
            if (a >= 0 && !need[a]) { need[a] = 1; stack.push_back(a); }
            if (b >= 0 && !need[b]) { need[b] = 1; stack.push_back(b); }
        }
        std::vector<N2> out;
        out.reserve(n);
        for (int i = 0; i < n; i++) {
            if (nodes[i].op == 'S') { out.push_back(nodes[i]); continue; }
            if (need[i]) out.push_back(nodes[i]);
        }
        nodes.swap(out);
        reindex();
    }
};

static inline State copyState(const State& s) {
    State t;
    t.nodes = s.nodes;
    t.reindex();
    return t;
}

// Convert the value-referenced search DAG into the index-referenced DAG used
// by the register scheduler.
static inline std::vector<Node> toNodeDag(const State& st) {
    std::vector<Node> out;
    out.reserve(st.nodes.size());
    std::unordered_map<u64,int> idx;
    idx.reserve(st.nodes.size() * 2);
    for (size_t i = 0; i < st.nodes.size(); i++) idx[st.nodes[i].v] = (int)i;
    for (const auto& nd : st.nodes) {
        if (nd.op == 'S') { out.push_back({nd.v, 'S', -1, -1, nd.pos}); continue; }
        auto i1 = idx.find(nd.s1), i2 = idx.find(nd.s2);
        int a = (i1 == idx.end()) ? -1 : i1->second;
        int b = (i2 == idx.end()) ? -1 : i2->second;
        out.push_back({nd.v, nd.op, a, b, nd.pos});
    }
    return out;
}

// Values that transitively depend on `v` (including v itself).  A replacement
// expression for v must not use any of them, otherwise the DAG gets a cycle.
static inline std::unordered_set<u64> computeTaint(const State& st, u64 v) {
    std::unordered_set<u64> taint;
    taint.insert(v);
    std::vector<u64> stack{v};
    while (!stack.empty()) {
        u64 x = stack.back(); stack.pop_back();
        auto it = st.cons.find(x);
        if (it == st.cons.end()) continue;
        for (int ci : it->second) {
            u64 cv = st.nodes[ci].v;
            if (taint.insert(cv).second) stack.push_back(cv);
        }
    }
    return taint;
}

// Find an existing pair (a,b) with a op b == target.  Values in `banned` are excluded.
static inline bool find1op(const State& st, u64 target, const std::unordered_set<u64>& banned,
                           u64& oa, u64& ob, char& oop) {
    for (const auto& nd : st.nodes) {
        u64 a = nd.v;
        if (banned.count(a)) continue;
        if (target > a) {
            u64 b = target - a;
            if (!banned.count(b) && st.pos.get(b) >= 0) { oa = a; ob = b; oop = '+'; return true; }
        }
        if (a > target) {
            u64 b = a - target;
            if (!banned.count(b) && st.pos.get(b) >= 0) { oa = a; ob = b; oop = '-'; return true; }
        }
        if (a != 0 && target % a == 0) {
            u64 b = target / a;
            if (b >= 1 && !banned.count(b) && st.pos.get(b) >= 0) { oa = a; ob = b; oop = '*'; return true; }
        }
        if (target != 0 && a % target == 0) {
            u64 b = a / target;
            if (b >= 1 && !banned.count(b) && st.pos.get(b) >= 0) { oa = a; ob = b; oop = '/'; return true; }
        }
    }
    return false;
}

// Try target = (x op1 y) op2 z with x,y,z existing.  Adds nothing; returns recipe.
static inline bool findDeep(const State& st, u64 target, const std::unordered_set<u64>& banned, u64 limit, N2& hOut, N2& vOut) {
    for (const auto& nz : st.nodes) {
        u64 z = nz.v;
        if (banned.count(z)) continue;
        u64 hs[6];
        char vops[6];
        int nh = 0;
        if (target > z) { hs[nh] = target - z; vops[nh] = '+'; nh++; }
        { u128 h = (u128)target + z; if (h <= (u128)UINT64_MAX) { hs[nh] = (u64)h; vops[nh] = '-'; nh++; } }
        if (z > target) { hs[nh] = z - target; vops[nh] = 'r'; nh++; }   // z - h = target
        if (z > 0 && target % z == 0) { hs[nh] = target / z; vops[nh] = '*'; nh++; }
        { u128 h = (u128)target * z; if (h <= (u128)UINT64_MAX) { hs[nh] = (u64)h; vops[nh] = '/'; nh++; } }
        if (target > 0 && z % target == 0) { hs[nh] = z / target; vops[nh] = 'R'; nh++; } // z / h = target
        for (int q = 0; q < nh; q++) {
            u64 h = hs[q];
            if (banned.count(h) || h == target || h == 0 || h > limit || st.pos.get(h) >= 0) continue;
            u64 a, b; char op;
            if (!find1op(st, h, banned, a, b, op)) continue;
            if (a == h || b == h) continue;
            hOut = {h, op, a, b};
            char vo = vops[q];
            if (vo == 'r') vOut = {target, '-', z, h};
            else if (vo == 'R') vOut = {target, '/', z, h};
            else vOut = {target, vo, h, z};
            return true;
        }
    }
    return false;
}

static inline void addNode(State& st, const N2& nd) {
    if (st.pos.get(nd.v) >= 0) return;  // value already present
    int idx = (int)st.nodes.size();
    st.nodes.push_back(nd);
    st.pos.put(nd.v, idx);
    if (nd.op != 'S') {
        st.cons[nd.s1].push_back(idx);
        st.cons[nd.s2].push_back(idx);
    }
}

static inline void removeNode(State& st, int idx) {
    st.nodes[idx] = st.nodes.back();
    st.nodes.pop_back();
    st.reindex();
}

// delete u; re-derive u.v with one op
static inline bool moveRewrite(State& st, std::mt19937_64& rng) {
    int n = (int)st.nodes.size();
    if (n <= 1) return false;
    int idx = (int)(rng() % n);
    if (st.nodes[idx].op == 'S') return false;
    u64 v = st.nodes[idx].v;
    long long pos = st.nodes[idx].pos;
    u64 olda = st.nodes[idx].s1, oldb = st.nodes[idx].s2;
    std::unordered_set<u64> taint = computeTaint(st, v);
    // forbid the current derivation so the search must find a different one
    taint.insert(olda);
    taint.insert(oldb);
    removeNode(st, idx);
    if (st.pos.get(v) >= 0) return false;
    u64 a, b; char op;
    if (!find1op(st, v, taint, a, b, op)) return false;
    addNode(st, {v, op, a, b, pos});
    return true;
}

// delete u; re-derive all its consumers with one op each
static inline bool moveDeleteRepair(State& st, std::mt19937_64& rng, const std::unordered_set<u64>& tset, u64 limit) {
    int n = (int)st.nodes.size();
    if (n <= 1) return false;
    int idx = (int)(rng() % n);
    if (st.nodes[idx].op == 'S') return false;
    u64 v = st.nodes[idx].v;
    if (tset.count(v)) return false;
    auto it = st.cons.find(v);
    if (it == st.cons.end() || it->second.empty() || it->second.size() > 6) return false;
    std::unordered_set<u64> taint = computeTaint(st, v);
    std::vector<std::pair<u64,long long>> userVals;
    {
        std::vector<int> users = it->second;
        std::sort(users.begin(), users.end());
        users.erase(std::unique(users.begin(), users.end()), users.end());
        if (users.size() > 6) return false;
        for (int ui : users) userVals.push_back({st.nodes[ui].v, st.nodes[ui].pos});
    }
    removeNode(st, idx);
    // Rewrite consumers in a fixpoint loop: a consumer that still depends on v
    // cannot be used to repair another one, but once repaired it becomes usable.
    std::vector<char> done(userVals.size(), 0);
    bool progress = true;
    while (progress) {
        progress = false;
        std::unordered_set<u64> t = computeTaint(st, v);
        for (size_t k = 0; k < userVals.size(); k++) {
            if (done[k]) continue;
            u64 cv = userVals[k].first;
            int ci = st.pos.get(cv);
            if (ci < 0) return false;
            u64 a, b; char op;
            bool repaired = false;
            if (find1op(st, cv, t, a, b, op)) {
                st.nodes[ci].s1 = a;
                st.nodes[ci].s2 = b;
                st.nodes[ci].op = op;
                repaired = true;
            } else {
                N2 hh, vv;
                if (findDeep(st, cv, t, limit, hh, vv)) {
                    addNode(st, hh);
                    int ci2 = st.pos.get(cv);
                    if (ci2 >= 0) {
                        st.nodes[ci2].s1 = vv.s1;
                        st.nodes[ci2].s2 = vv.s2;
                        st.nodes[ci2].op = vv.op;
                        repaired = true;
                    }
                }
            }
            if (!repaired) continue;
            st.reindex();
            done[k] = 1;
            progress = true;
            t = computeTaint(st, v);
        }
    }
    for (char d : done) if (!d) return false;
    st.reindex();
    return true;
}

// replace a node's operand pair with another pair yielding the same value (same cost)
static inline bool moveRetarget(State& st, std::mt19937_64& rng) {
    int n = (int)st.nodes.size();
    if (n <= 1) return false;
    int idx = (int)(rng() % n);
    if (st.nodes[idx].op == 'S') return false;
    u64 v = st.nodes[idx].v;
    u64 olda = st.nodes[idx].s1, oldb = st.nodes[idx].s2;
    char oldop = st.nodes[idx].op;
    std::unordered_set<u64> taint = computeTaint(st, v);
    taint.insert(olda);
    taint.insert(oldb);
    u64 a, b; char op;
    if (!find1op(st, v, taint, a, b, op)) return false;
    st.nodes[idx].s1 = a; st.nodes[idx].s2 = b; st.nodes[idx].op = op;
    return true;
}

// delete u; re-derive u.v with two ops through one new helper
static inline bool moveDeep(State& st, std::mt19937_64& rng, u64 limit) {
    int n = (int)st.nodes.size();
    if (n <= 1) return false;
    int idx = (int)(rng() % n);
    if (st.nodes[idx].op == 'S') return false;
    u64 v = st.nodes[idx].v;
    long long pos = st.nodes[idx].pos;
    u64 olda = st.nodes[idx].s1, oldb = st.nodes[idx].s2;
    std::unordered_set<u64> taint = computeTaint(st, v);
    taint.insert(olda);
    taint.insert(oldb);
    removeNode(st, idx);
    if (st.pos.get(v) >= 0) return false;
    N2 h, vn;
    if (!findDeep(st, v, taint, limit, h, vn)) return false;
    h.pos = pos - 1;
    vn.pos = pos;
    addNode(st, h);
    addNode(st, vn);
    return true;
}

// Move: pick two values x,y with g = gcd(x,y) > 1 that is not in the pool;
// construct g once and rewrite both as g*(x/g), g*(y/g).  This exposes shared
// composite factors that the local search may have built twice.
static inline bool moveGcd(State& st, std::mt19937_64& rng, u64 limit) {
    int n = (int)st.nodes.size();
    if (n < 6) return false;
    int i = (int)(rng() % n), j = (int)(rng() % n);
    if (i == j) return false;
    if (st.nodes[i].op == 'S' || st.nodes[j].op == 'S') return false;
    u64 x = st.nodes[i].v, y = st.nodes[j].v;
    u64 g = std::gcd(x, y);
    if (g <= 1 || g == x || g == y || st.pos.get(g) >= 0) return false;
    u64 a = x / g, b = y / g;
    // everything new must be independent of x and y (avoid cycles)
    std::unordered_set<u64> banned = computeTaint(st, x);
    for (u64 t : computeTaint(st, y)) banned.insert(t);
    banned.insert(x); banned.insert(y);
    // g, a, b derivations
    auto derive = [&](u64 val, N2& out) -> bool {
        if (st.pos.get(val) >= 0) return false;  // already present: not a new node
        u64 p, q; char op;
        if (find1op(st, val, banned, p, q, op)) { out = {val, op, p, q, 0}; return true; }
        return false;
    };
    N2 gn, an, bn;
    if (!derive(g, gn)) return false;
    bool needA = st.pos.get(a) < 0, needB = st.pos.get(b) < 0;
    if (needA && !derive(a, an)) return false;
    if (needB && !derive(b, bn)) return false;
    // apply
    long long px = st.nodes[i].pos, py = st.nodes[j].pos;
    int xi = i, yi = j;
    addNode(st, gn);
    if (needA) addNode(st, an);
    if (needB) addNode(st, bn);
    st.nodes[xi].op = '*'; st.nodes[xi].s1 = g; st.nodes[xi].s2 = a; st.nodes[xi].pos = px;
    st.nodes[yi].op = '*'; st.nodes[yi].s1 = g; st.nodes[yi].s2 = b; st.nodes[yi].pos = py;
    st.reindex();
    return true;
}

// ---------- depth-3 repair ----------
// One-operation reachability table over the current value pool.  Used by the
// deep repair move to decide in O(1) whether a candidate helper is one
// instruction away from the pool.
struct D1Table {
    static constexpr int LOG = 18;
    static constexpr int SZ = 1 << LOG;
    static constexpr int MASK = SZ - 1;
    std::vector<u64> key;
    std::vector<u64> pa, pb;
    std::vector<char> pop;
    D1Table() : key(SZ, 0), pa(SZ, 0), pb(SZ, 0), pop(SZ, 0) {}
    void reset() { std::fill(key.begin(), key.end(), 0); }
    void put(u64 r, u64 a, u64 b, char op) {
        u64 h = r * 0x9E3779B97F4A7C15ULL;
        int i = (int)(h >> (64 - LOG));
        while (key[i] != 0) { if (key[i] == r) return; i = (i + 1) & MASK; }
        key[i] = r; pa[i] = a; pb[i] = b; pop[i] = op;
    }
    bool get(u64 r, u64& a, u64& b, char& op) const {
        if (r == 0) return false;
        u64 h = r * 0x9E3779B97F4A7C15ULL;
        int i = (int)(h >> (64 - LOG));
        while (key[i] != 0) {
            if (key[i] == r) { a = pa[i]; b = pb[i]; op = pop[i]; return true; }
            i = (i + 1) & MASK;
        }
        return false;
    }
};

static inline void buildD1(const State& st, u64 limit, D1Table& t) {
    t.reset();
    int n = (int)st.nodes.size();
    for (int i = 0; i < n; i++) {
        u64 a = st.nodes[i].v;
        for (int j = i; j < n; j++) {
            u64 b = st.nodes[j].v;
            u64 r;
            r = a + b; if (r > a && r <= limit) t.put(r, a, b, '+');
            if (a > b) { r = a - b; if (r <= limit) t.put(r, a, b, '-'); }
            else if (b > a) { r = b - a; if (r <= limit) t.put(r, b, a, '-'); }
            u128 p = (u128)a * b;
            if (p <= (u128)limit) t.put((u64)p, a, b, '*');
            if (b && a % b == 0) { r = a / b; if (r >= 1) t.put(r, a, b, '/'); }
            if (a && b % a == 0) { r = b / a; if (r >= 1) t.put(r, b, a, '/'); }
        }
    }
}

// target = ((x op1 y) op2 z1) op3 z2, with H1 one op from the pool.
static inline bool findDeep3(const State& st, u64 target, const std::unordered_set<u64>& banned,
                             u64 limit, const D1Table& d1, N2& h1o, N2& h2o, N2& vo,
                             std::mt19937_64& rng) {
    int n = (int)st.nodes.size();
    if (n == 0) return false;
    int tries = std::min(n, 16);
    for (int t = 0; t < tries; t++) {
        u64 z2 = st.nodes[rng() % n].v;
        if (banned.count(z2)) continue;
        // candidate H2 values with target = H2 op3 z2
        u64 H2s[6]; char k3[6]; int m = 0;
        if (target > z2) { H2s[m] = target - z2; k3[m] = '+'; m++; }
        { u128 h = (u128)target + z2; if (h <= (u128)UINT64_MAX) { H2s[m] = (u64)h; k3[m] = '-'; m++; } }
        if (z2 > target) { H2s[m] = z2 - target; k3[m] = 'r'; m++; }
        if (z2 > 0 && target % z2 == 0) { H2s[m] = target / z2; k3[m] = '*'; m++; }
        { u128 h = (u128)target * z2; if (h <= (u128)UINT64_MAX) { H2s[m] = (u64)h; k3[m] = '/'; m++; } }
        if (target > 0 && z2 % target == 0) { H2s[m] = z2 / target; k3[m] = 'R'; m++; }
        for (int q = 0; q < m; q++) {
            u64 H2 = H2s[q];
            if (H2 == 0 || H2 > limit || H2 == target || banned.count(H2) || st.pos.get(H2) >= 0) continue;
            // H2 = H1 op2 z1
            for (int zz = 0; zz < n; zz++) {
                u64 z1 = st.nodes[zz].v;
                if (banned.count(z1)) continue;
                u64 H1s[6]; char k2[6]; int mm = 0;
                if (H2 > z1) { H1s[mm] = H2 - z1; k2[mm] = '+'; mm++; }
                { u128 h = (u128)H2 + z1; if (h <= (u128)UINT64_MAX) { H1s[mm] = (u64)h; k2[mm] = '-'; mm++; } }
                if (z1 > H2) { H1s[mm] = z1 - H2; k2[mm] = 'r'; mm++; }
                if (z1 > 0 && H2 % z1 == 0) { H1s[mm] = H2 / z1; k2[mm] = '*'; mm++; }
                { u128 h = (u128)H2 * z1; if (h <= (u128)UINT64_MAX) { H1s[mm] = (u64)h; k2[mm] = '/'; mm++; } }
                if (H2 > 0 && z1 % H2 == 0) { H1s[mm] = z1 / H2; k2[mm] = 'R'; mm++; }
                for (int w = 0; w < mm; w++) {
                    u64 H1 = H1s[w];
                    if (H1 == 0 || H1 > limit || H1 == H2 || H1 == target || banned.count(H1) || st.pos.get(H1) >= 0) continue;
                    u64 x, y; char op1;
                    if (!d1.get(H1, x, y, op1)) continue;
                    if (banned.count(x) || banned.count(y)) continue;
                    if (x == H1 || y == H1) continue;
                    h1o = {H1, op1, x, y, 0};
                    char o2 = k2[w];
                    if (o2 == 'r') h2o = {H2, '-', z1, H1, 0};
                    else if (o2 == 'R') h2o = {H2, '/', z1, H1, 0};
                    else h2o = {H2, o2, H1, z1, 0};
                    char o3 = k3[q];
                    if (o3 == 'r') vo = {target, '-', z2, H2, 0};
                    else if (o3 == 'R') vo = {target, '/', z2, H2, 0};
                    else vo = {target, o3, H2, z2, 0};
                    return true;
                }
            }
        }
    }
    return false;
}

// Move: delete a node and rebuild it with up to three operations through two
// fresh helpers (the community-verified "deep reverse search" direction).
static inline bool moveDeep3(State& st, std::mt19937_64& rng, u64 limit, D1Table& d1) {
    int n = (int)st.nodes.size();
    if (n < 8) return false;
    int idx = (int)(rng() % n);
    if (st.nodes[idx].op == 'S') return false;
    u64 v = st.nodes[idx].v;
    long long pos = st.nodes[idx].pos;
    u64 olda = st.nodes[idx].s1, oldb = st.nodes[idx].s2;
    std::unordered_set<u64> taint = computeTaint(st, v);
    taint.insert(olda);
    taint.insert(oldb);
    removeNode(st, idx);
    if (st.pos.get(v) >= 0) return false;
    buildD1(st, limit, d1);
    N2 h1, h2, vn;
    if (!findDeep3(st, v, taint, limit, d1, h1, h2, vn, rng)) return false;
    h1.pos = pos - 2;
    h2.pos = pos - 1;
    vn.pos = pos;
    addNode(st, h1);
    addNode(st, h2);
    addNode(st, vn);
    return true;
}

// ---------- output ----------
static void writeProgramCell(std::ostream& os, const std::vector<Ins>& prog) {
    os << "\"";
    for (size_t k = 0; k < prog.size(); k++) {
        if (k) os << ',';
        const Ins& in = prog[k];
        os << "[\"\"" << in.op << "\"\"," << (int)in.a << "," << (int)in.b << "," << (int)in.d << "]";
    }
    os << "\"";
}

int main(int argc, char** argv) {
    std::string puzzlesPath, subPath, outPath;
    double timePerPuzzle = 30.0;
    int threads = 12;
    u64 seed = 12345;
    int only = -1;
    std::string idsPath;
    for (int i = 1; i < argc; i++) {
        std::string a = argv[i];
        if (a == "--puzzles") puzzlesPath = argv[++i];
        else if (a == "--sub") subPath = argv[++i];
        else if (a == "--out") outPath = argv[++i];
        else if (a == "--time") timePerPuzzle = atof(argv[++i]);
        else if (a == "--threads") threads = atoi(argv[++i]);
        else if (a == "--seed") seed = strtoull(argv[++i], nullptr, 10);
        else if (a == "--limit") only = atoi(argv[++i]);
        else if (a == "--ids") idsPath = argv[++i];
    }
    if (puzzlesPath.empty() || subPath.empty() || outPath.empty()) {
        fprintf(stderr, "usage: --puzzles puzzles.csv --sub programs.csv --out out.csv [--time S] [--threads N] [--limit N]\n");
        return 1;
    }
    std::vector<Puzzle> puzzles;
    if (!loadPuzzles(puzzlesPath, puzzles)) { fprintf(stderr, "cannot load puzzles\n"); return 1; }
    FILE* f = fopen(subPath.c_str(), "rb");
    if (!f) { fprintf(stderr, "cannot load programs\n"); return 1; }
    std::string data;
    { char buf[1 << 16]; size_t n; while ((n = fread(buf, 1, sizeof buf, f)) > 0) data.append(buf, n); }
    fclose(f);
    std::unordered_map<std::string, std::vector<Ins>> progs;
    {
        size_t pos = 0; bool header = true;
        int idCol = 0, progCol = 1;
        while (pos < data.size()) {
            size_t e = data.find('\n', pos);
            if (e == std::string::npos) e = data.size();
            std::string line = data.substr(pos, e - pos);
            pos = e + 1;
            auto cells = splitCSV(line);
            if (header) {
                header = false;
                for (size_t i = 0; i < cells.size(); i++) {
                    if (cells[i] == "id" || cells[i] == "puzzle_id") idCol = (int)i;
                    if (cells[i] == "program") progCol = (int)i;
                }
                continue;
            }
            if (line.size() < 5) continue;
            if ((int)cells.size() <= std::max(idCol, progCol)) continue;
            std::vector<Ins> pr;
            if (!parseProgram(cells[progCol], pr)) { fprintf(stderr, "parse fail %s\n", cells[idCol].c_str()); continue; }
            progs[cells[idCol]] = std::move(pr);
        }
    }
    struct Job { const Puzzle* p; std::vector<Ins> prog; };
    std::vector<Job> jobs;
    for (auto& p : puzzles) {
        auto it = progs.find(p.id);
        if (it == progs.end()) continue;
        jobs.push_back({&p, it->second});
    }
    if (!idsPath.empty()) {
        std::unordered_set<std::string> want;
        FILE* idf = fopen(idsPath.c_str(), "r");
        if (idf) {
            char line[256];
            while (fgets(line, sizeof line, idf)) {
                std::string x(line);
                while (!x.empty() && (x.back() == '\n' || x.back() == '\r' || x.back() == ' ')) x.pop_back();
                if (!x.empty()) want.insert(x);
            }
            fclose(idf);
        }
        std::vector<Job> filtered;
        for (auto& j : jobs) if (want.count(j.p->id)) filtered.push_back(j);
        jobs.swap(filtered);
    }
    if (only > 0 && only < (int)jobs.size()) jobs.resize(only);

    std::ofstream* out = new std::ofstream(outPath, std::ios::app);
    *out << "id,program,old_len,new_len\n";

    std::atomic<size_t> next{0};
    std::atomic<int> totalGain{0};
    std::atomic<int> nImproved{0};
    std::mutex outMutex;
    auto worker = [&](int tid) {
        while (true) {
            size_t jobIdx = next.fetch_add(1);
            if (jobIdx >= jobs.size()) break;
            Job& job = jobs[jobIdx];
            const Puzzle& p = *job.p;
            std::mt19937_64 rng(seed * 1000003ULL + jobIdx * 7919ULL + tid * 101ULL);
            auto t0 = std::chrono::steady_clock::now();
            auto sim = simulateProgram(p, job.prog);
            if (!sim.ok) { fprintf(stderr, "[%s] input invalid: %s\n", p.id.c_str(), sim.err.c_str()); continue; }
            State st;
            for (auto& nd : sim.nodes) st.nodes.push_back({nd.v, nd.op, nd.op=='S'?0ULL:(u64)nd.a, nd.op=='S'?0ULL:(u64)nd.b, nd.pos});
            // translate index sources to value sources
            {
                std::unordered_map<int,u64> nodeVal;
                for (int i = 0; i < (int)sim.nodes.size(); i++) nodeVal[i] = sim.nodes[i].v;
                for (size_t i = 0; i < st.nodes.size(); i++) {
                    if (st.nodes[i].op != 'S') { st.nodes[i].s1 = nodeVal[(int)st.nodes[i].s1]; st.nodes[i].s2 = nodeVal[(int)st.nodes[i].s2]; }
                }
            }
            st.reindex();
            st.prune(p.tset);
            int origLen = (int)job.prog.size();
            int bestCost = st.cost();
            State best = st;
            std::vector<Ins> bestProg = job.prog;
            D1Table d1tab;
            long long iters = 0, nChanged = 0, nBetter = 0, nSchedFail = 0;
            long long mTry[6] = {0,0,0,0,0,0}, mOk[6] = {0,0,0,0,0,0}; int dtrc = 0;
            double elapsed = 0;
            while (true) {
                elapsed = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
                if (elapsed >= timePerPuzzle) break;
                iters++;
                State cand = copyState(st);
                bool changed = false;
                int r = (int)(rng() % 100);
                int mt = (r < 30) ? 0 : (r < 62 ? 1 : (r < 72 ? 2 : (r < 82 ? 3 : 4)));
                if ((rng() % 400) == 0) mt = 5;
                mTry[mt]++;
                if (mt == 0) changed = moveRewrite(cand, rng);
                else if (mt == 1) changed = moveDeleteRepair(cand, rng, p.tset, p.limit);
                else if (mt == 2) changed = moveDeep(cand, rng, p.limit);
                else if (mt == 3) changed = moveRetarget(cand, rng);
                else if (mt == 4) changed = moveGcd(cand, rng, p.limit);
                else changed = moveDeep3(cand, rng, p.limit, d1tab);
                if (changed) mOk[mt]++;
                if (changed && getenv("ELFLNS_DELTRACE") && dtrc++ < 12) fprintf(stderr, "  move mt=%d changed\n", mt);
                if (!changed) continue;
                nChanged++;
                cand.prune(p.tset);
                // greedy chain: after a successful structural move, keep deleting
                // cheaply within the same candidate before evaluating it
                if (mt == 1) {
                    for (int chain = 0; chain < 4; chain++) {
                        State nxt = copyState(cand);
                        if (!moveDeleteRepair(nxt, rng, p.tset, p.limit)) break;
                        nxt.prune(p.tset);
                        if (nxt.cost() > cand.cost()) break;
                        cand = std::move(nxt);
                        if (cand.cost() < st.cost() - 8) break;
                    }
                }
                int c = cand.cost();
                int s = st.cost();
                bool accept = false;
                if (getenv("ELFLNS_DELTRACE") && dtrc <= 12) fprintf(stderr, "    s=%d c=%d best=%d\n", s, c, bestCost);
                if (c < s) { nBetter++; accept = true;
                    if (getenv("ELFLNS_TRACE") && nBetter <= 8) fprintf(stderr, "  better move type=%d s=%d c=%d best=%d\n", mt, s, c, bestCost);
                }
                else if (c == s) accept = (rng() % 1000) < 80;
                else {
                    double temp = 0.25;
                    double prob = std::exp(-(double)(c - s) / temp);
                    accept = (std::uniform_real_distribution<double>(0, 1)(rng) < prob);
                }
                if (accept) {
                    st = std::move(cand);
                    if (c < bestCost) {
                        if (getenv("ELFLNS_TRACE")) fprintf(stderr, "    new best candidate c=%d best=%d -> scheduling\n", c, bestCost);
                        auto code = scheduleDag(p, toNodeDag(st), rng, 40);
                        if (code && (int)code->size() == c) {
                            bestCost = c;
                            best = st;
                            bestProg = *code;
                        } else nSchedFail++;
                    }
                }
                if (st.cost() > bestCost + 6) st = best;
            }
            if (getenv("ELFLNS_DBG")) fprintf(stderr, "[dbg %s] len=%d best=%d iters=%lld changed=%lld better=%lld schedfail=%lld | rw %lld/%lld del %lld/%lld deep %lld/%lld ret %lld/%lld gcd %lld/%lld\n", p.id.c_str(), origLen, bestCost, iters, nChanged, nBetter, nSchedFail, mOk[0], mTry[0], mOk[1], mTry[1], mOk[2], mTry[2], mOk[3], mTry[3], mOk[4], mTry[4]);
            if (bestCost < origLen) {
                auto sim2 = simulateProgram(p, bestProg);
                if (sim2.ok && (int)bestProg.size() < origLen) {
                    std::lock_guard<std::mutex> lk(outMutex);
                    *out << p.id << ',';
                    writeProgramCell(*out, bestProg);
                    *out << ',' << origLen << ',' << (int)bestProg.size() << "\n";
                    out->flush();
                    totalGain += origLen - (int)bestProg.size();
                    nImproved++;
                }
            }
        }
    };
    std::vector<std::thread> pool;
    for (int t = 0; t < threads; t++) pool.emplace_back(worker, t);
    for (auto& th : pool) th.join();
    out->close();
    fprintf(stderr, "improved %d puzzles, total gain %d\n", nImproved.load(), totalGain.load());
    return 0;
}
