// RB-WRS v1: Register-Bounded Bilinear Window Re-Synthesizer (C++20, Apple M4)
//
// Driven directly by our 7-axis forensic X-ray of all 1,000 Santa 2026 puzzles:
//   - Never builds from scratch; preserves the finely-tuned Phase-A / shared backbone.
//   - Rips out K in [1..12] expensive targets (highest private-cone + dead-zone bloat,
//     shared-subtree clusters, or chronological suffix windows), freeing f instructions.
//   - Re-synthesizes all K targets jointly using:
//       1) Dense Half-Width Bilinear Scanning: X = A*B +- R with A, B in V U S1(V)
//          (scanning ALL V and dense S1(V) in half-width band, O(1) FlatMap lookup on R).
//       2) Congruence Quotient-Remainder Engine: X = A*Q +- R (A in V U S1(V), R in V U S1(V)).
//       3) Exact-Divisibility Jump & Division Overshoot: X = Y / d.
//       4) Target-to-Target Difference Chaining: X = T_other +- Delta.
//       5) Hcub-style Joint K-Target Shared-Intermediate Frequency Scoring (Top-K plans
//          across all K ripped targets simultaneously -> shared factors & shared remainders!).
//       6) Exact Built-In 48-Register Precedence-Window + Derivation-Switching SA Scheduler!
//
// Input: P-block format (same as triwalk). Output: R-block verified 48-reg strictly shorter programs.
// Usage: ./rb_wrs --time 10 --seed 1 [--maxk 10] [--beam 28] [--verbose]

#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <iomanip>
#include <iostream>
#include <numeric>
#include <queue>
#include <set>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

using namespace std;
using u64 = uint64_t;
using i64 = int64_t;
using u128 = __uint128_t;

static inline double now_sec() {
    using namespace std::chrono;
    return duration<double>(steady_clock::now().time_since_epoch()).count();
}

struct Rng {
    u64 s;
    explicit Rng(u64 seed = 20261130ULL) : s(seed ? seed : 1) {}
    inline u64 next() {
        u64 z = (s += 0x9e3779b97f4a7c15ULL);
        z = (z ^ (z >> 30)) * 0xbf58476d1ce4e5b9ULL;
        z = (z ^ (z >> 27)) * 0x94d049bb133111ebULL;
        return z ^ (z >> 31);
    }
    inline u64 operator()(u64 n) { return next() % n; }
    inline double u() { return (next() >> 11) * (1.0 / 9007199254740992.0); }
};

struct Puzzle {
    string id;
    vector<u64> start, targets;
    u64 L;
    int regs;
    vector<array<int, 4>> prog;
};

static bool readPuzzle(istream& in, Puzzle& p) {
    string tag;
    while (in >> tag) {
        if (tag == "P") break;
        string dummy;
        getline(in, dummy);
    }
    if (!in) return false;
    int ns, nt, np;
    in >> p.id >> ns;
    p.start.resize(ns);
    for (int i = 0; i < ns; i++) in >> p.start[i];
    in >> nt;
    p.targets.resize(nt);
    for (int i = 0; i < nt; i++) in >> p.targets[i];
    in >> p.L >> p.regs >> np;
    p.prog.resize(np);
    for (int i = 0; i < np; i++) {
        string op;
        int a, b, d;
        in >> op >> a >> b >> d;
        p.prog[i] = {(int)op[0], a, b, d};
    }
    return true;
}

struct FlatMap {
    vector<u64> K;
    vector<uint32_t> V;
    size_t mask = 0, used = 0;
    void init(size_t cap_pow2) {
        K.assign(cap_pow2, 0);
        V.assign(cap_pow2, 0);
        mask = cap_pow2 - 1;
        used = 0;
    }
    inline size_t h(u64 x) const {
        return (size_t)((x * 0x9E3779B97F4A7C15ULL) >> (64 - __builtin_ctzll(mask + 1)));
    }
    inline bool insert(u64 key, uint32_t val) {
        if (used * 10 >= mask * 6) return false;
        size_t i = h(key);
        while (K[i]) {
            if (K[i] == key) return false;
            i = (i + 1) & mask;
        }
        K[i] = key;
        V[i] = val;
        used++;
        return true;
    }
    inline i64 find(u64 key) const {
        size_t i = h(key);
        while (K[i]) {
            if (K[i] == key) return (i64)V[i];
            i = (i + 1) & mask;
        }
        return -1;
    }
};

struct Step {
    char op;
    u64 a, b, v;
};

struct S1Entry {
    u64 val;
    uint16_t a, b;
    char op;
};

struct BeamNode {
    u64 X;
    int ops;
    double score;
    int parent;
    uint8_t kind; // 1: P=A*X, par=P+-R | 2: par=A*B+-X | 3: par=A+-X | 4: par=X/d
    uint32_t cA, cB, cR;
    char sgn;
};

// =========================================================================
// Exact 48-Register Value-Set Scheduler (with multi-derivation switching!)
// =========================================================================
struct RegScheduler {
    static constexpr int MV = 512;
    struct Tri {
        int a, b, c;
        uint8_t type; // 0: a+b=c, 1: a*b=c
    };

    static inline int opOf(int t2, int kind) {
        return t2 == 0 ? (kind == 0 ? '+' : '-') : (kind == 0 ? '*' : '/');
    }

    static bool schedule(const Puzzle& P, const vector<u64>& orderedVals, Rng& rng,
                         vector<array<int, 4>>& outProg, int tries = 4, int iters = 45000) {
        // Build full node list: starts first, then orderedVals
        vector<u64> vals;
        unordered_map<u64, int> v2id;
        vector<int> startIds;
        int oneId = -1;
        for (u64 s : P.start) {
            if (!v2id.count(s)) {
                int id = (int)vals.size();
                v2id[s] = id;
                vals.push_back(s);
                startIds.push_back(id);
                if (s == 1) oneId = id;
            }
        }
        int nStart = (int)vals.size();
        vector<double> posv(MV, 0.0);
        for (int i = 0; i < nStart; i++) posv[i] = -1.0;
        int ix = 0;
        for (u64 v : orderedVals) {
            if (!v2id.count(v)) {
                int id = (int)vals.size();
                if (id >= MV - 2) return false;
                v2id[v] = id;
                vals.push_back(v);
                posv[id] = (double)(ix++);
                if (v == 1) oneId = id;
            }
        }
        int N = (int)vals.size();
        int nNonStart = N - nStart;
        for (u64 t : P.targets) if (!v2id.count(t)) return false;

        // Enumerate all exact triples (a+b=c, a*b=c) inside vals!
        vector<Tri> tris;
        vector<vector<int>> inc(N);
        u64 L = P.L;
        for (int i = 0; i < N; i++) {
            u64 a = vals[i], La = L / a;
            for (int j = i; j < N; j++) {
                u64 b = vals[j];
                if (b <= L - a) {
                    auto it = v2id.find(a + b);
                    if (it != v2id.end()) {
                        int c = it->second;
                        int tid = (int)tris.size();
                        tris.push_back({i, j, c, 0});
                        inc[i].push_back(tid);
                        if (j != i) inc[j].push_back(tid);
                        inc[c].push_back(tid);
                    }
                }
                if (a > 1 && b > 1 && b <= La) {
                    auto it = v2id.find(a * b);
                    if (it != v2id.end()) {
                        int c = it->second;
                        int tid = (int)tris.size();
                        tris.push_back({i, j, c, 1});
                        inc[i].push_back(tid);
                        if (j != i) inc[j].push_back(tid);
                        inc[c].push_back(tid);
                    }
                }
            }
        }

        vector<int> seq;
        vector<int> da(N, -1), db(N, -1);
        vector<uint8_t> dop(N, 0);
        vector<int> lastU(N), die_(nNonStart + 2), idxOf(N);

        auto calcOverflow = [&]() -> int {
            int m = (int)seq.size();
            fill(lastU.begin(), lastU.end(), -1);
            for (int i = 0; i < m; i++) {
                int x = seq[i];
                lastU[da[x]] = i;
                lastU[db[x]] = i;
            }
            fill(die_.begin(), die_.begin() + m + 1, 0);
            int cur = 0, ov = 0;
            for (int s : startIds) if (lastU[s] >= 0) { cur++; die_[lastU[s]]++; }
            for (int i = 0; i < m; i++) {
                int x = seq[i];
                int need = cur - die_[i] + 1;
                if (need > P.regs) ov += (need - P.regs);
                cur -= die_[i];
                if (lastU[x] > i) { cur++; die_[lastU[x]]++; }
            }
            return ov;
        };

        for (int tr = 0; tr < tries; tr++) {
            // Guided topological closure
            seq.clear();
            using PD = pair<double, int>;
            priority_queue<PD, vector<PD>, greater<PD>> pq;
            vector<char> inq(N, 0), done(N, 0);
            auto pushReady = [&](int v) {
                for (int tid : inc[v]) {
                    const auto& T = tris[tid];
                    if (T.a == T.b) {
                        if (T.a == v && !inq[T.c]) {
                            inq[T.c] = 1;
                            pq.push({posv[T.c] + (tr ? rng.u() * 2.5 : 0.0), T.c});
                        }
                        continue;
                    }
                    int cnt = done[T.a] + done[T.b] + done[T.c];
                    if (cnt != 2) continue;
                    int th = !done[T.a] ? T.a : (!done[T.b] ? T.b : T.c);
                    if (!inq[th]) {
                        inq[th] = 1;
                        pq.push({posv[th] + (tr ? rng.u() * 2.5 : 0.0), th});
                    }
                }
            };
            for (int s : startIds) { done[s] = 1; inq[s] = 1; }
            for (int s : startIds) pushReady(s);
            if (oneId >= nStart && !inq[oneId]) {
                inq[oneId] = 1;
                pq.push({posv[oneId], oneId});
            }
            bool initOK = true;
            while (!pq.empty()) {
                int x = pq.top().second; pq.pop();
                bool ok = false;
                if (x == oneId) { da[x] = db[x] = startIds[0]; dop[x] = '/'; ok = true; }
                int nd = 0;
                for (int tid : inc[x]) {
                    const auto& T = tris[tid];
                    int p = -1, q = -1, op = 0;
                    if (T.a == T.b) {
                        if (T.c != x || !done[T.a]) continue;
                        p = q = T.a; op = opOf(T.type, 0);
                    } else if (T.c == x) {
                        if (!done[T.a] || !done[T.b]) continue;
                        p = T.a; q = T.b; op = opOf(T.type, 0);
                    } else {
                        int o = (T.a == x ? T.b : T.a);
                        if (!done[T.c] || !done[o]) continue;
                        p = T.c; q = o; op = opOf(T.type, 1);
                    }
                    if (rng(++nd) == 0) { da[x] = p; db[x] = q; dop[x] = op; ok = true; }
                }
                if (!ok) { initOK = false; break; }
                done[x] = 1;
                seq.push_back(x);
                pushReady(x);
            }
            if (!initOK || (int)seq.size() != nNonStart) continue;

            int curOv = calcOverflow();
            if (curOv > 0) {
                int m = (int)seq.size();
                for (int i = 0; i < m; i++) idxOf[seq[i]] = i;
                for (int s : startIds) idxOf[s] = -1;
                vector<vector<int>> users(N);
                for (int x : seq) {
                    users[da[x]].push_back(x);
                    if (db[x] != da[x]) users[db[x]].push_back(x);
                }
                auto rmUser = [&](int p, int x) {
                    auto& v = users[p];
                    for (size_t i = 0; i < v.size(); i++) if (v[i] == x) { v[i] = v.back(); v.pop_back(); return; }
                };
                double Ts = 1.5;
                for (int it = 0; it < iters && curOv > 0; it++) {
                    double T = Ts * (1.0 - (double)it / iters) + 0.05;
                    int i = (int)rng(m), x = seq[i];
                    if (rng(8) == 0 && x != oneId) {
                        const auto& I = inc[x];
                        if (I.size() < 2) continue;
                        const auto& Tr = tris[I[rng(I.size())]];
                        int p, q, op;
                        if (Tr.a == Tr.b) { if (Tr.c != x) continue; p = q = Tr.a; op = opOf(Tr.type, 0); }
                        else if (Tr.c == x) { p = Tr.a; q = Tr.b; op = opOf(Tr.type, 0); }
                        else { p = Tr.c; q = (Tr.a == x ? Tr.b : Tr.a); op = opOf(Tr.type, 1); }
                        if (idxOf[p] >= i || idxOf[q] >= i || (p == da[x] && q == db[x])) continue;
                        int oa = da[x], ob = db[x]; uint8_t oo = dop[x];
                        da[x] = p; db[x] = q; dop[x] = op;
                        int c2 = calcOverflow();
                        if (c2 <= curOv || rng.u() < exp((curOv - c2) / T)) {
                            curOv = c2;
                            rmUser(oa, x); if (ob != oa) rmUser(ob, x);
                            users[p].push_back(x); if (q != p) users[q].push_back(x);
                        } else { da[x] = oa; db[x] = ob; dop[x] = oo; }
                        continue;
                    }
                    int lo = max(idxOf[da[x]], idxOf[db[x]]) + 1, hi = m - 1;
                    for (int u : users[x]) hi = min(hi, idxOf[u] - 1);
                    if (hi <= lo) continue;
                    int j = lo + (int)rng(hi - lo + 1);
                    if (j == i) continue;
                    auto mv = [&](int f, int t) {
                        if (f < t) rotate(seq.begin() + f, seq.begin() + f + 1, seq.begin() + t + 1);
                        else rotate(seq.begin() + t, seq.begin() + f, seq.begin() + f + 1);
                    };
                    mv(i, j);
                    int c2 = calcOverflow();
                    if (c2 <= curOv || rng.u() < exp((curOv - c2) / T)) {
                        curOv = c2;
                        for (int k = min(i, j); k <= max(i, j); k++) idxOf[seq[k]] = k;
                    } else {
                        mv(j, i);
                    }
                }
            }
            if (curOv == 0) {
                // Emit exact 48-register program
                int m = (int)seq.size();
                fill(lastU.begin(), lastU.end(), -1);
                for (int i = 0; i < m; i++) {
                    int x = seq[i];
                    lastU[da[x]] = i;
                    lastU[db[x]] = i;
                }
                vector<int> reg(N, -1), occ(P.regs, -1);
                for (int k = 0; k < (int)P.start.size(); k++) {
                    int s = v2id[P.start[k]];
                    if (reg[s] < 0) {
                        reg[s] = k;
                        if (lastU[s] >= 0) occ[k] = s;
                    }
                }
                outProg.clear();
                bool emitOK = true;
                for (int i = 0; i < m; i++) {
                    int x = seq[i], a = da[x], b = db[x];
                    int r1 = reg[a], r2 = reg[b];
                    if (r1 < 0 || r2 < 0) { emitOK = false; break; }
                    if (lastU[a] == i) occ[r1] = -1;
                    if (lastU[b] == i) occ[r2] = -1;
                    int d = -1;
                    for (int r = 0; r < P.regs; r++) if (occ[r] < 0) { d = r; break; }
                    if (d < 0) { emitOK = false; break; }
                    outProg.push_back({(int)dop[x], r1, r2, d});
                    reg[x] = d;
                    if (lastU[x] > i) occ[d] = x;
                }
                if (emitOK) return true;
            }
        }
        return false;
    }
};

// =========================================================================
// Core RB-WRS Synthesizer Engine
// =========================================================================
struct RbWrs {
    const Puzzle& P;
    u64 L;
    Rng rng;
    int maxB = 1;

    vector<u64> V;
    unordered_map<u64, Step> recipe;
    FlatMap vmap;

    vector<S1Entry> S1;
    FlatMap s1map;

    vector<pair<u64, uint32_t>> pool;      // sorted all V U S1
    vector<pair<u64, uint32_t>> halfPool;  // sorted half-width factors [0.22*B .. 0.72*B]
    vector<pair<u64, uint32_t>> smallDivs; // sorted divisors <= 2^26
    bool poolDirty = true;

    RbWrs(const Puzzle& p, u64 seed) : P(p), L(p.L), rng(seed) {
        for (u64 t : P.targets) maxB = max(maxB, 64 - __builtin_clzll(t));
        resetEmpty();
    }

    void resetEmpty() {
        V.clear(); recipe.clear(); S1.clear();
        vmap.init(2048);
        s1map.init(1 << 19);
        for (u64 s : P.start) {
            if (vmap.find(s) < 0) {
                vmap.insert(s, (uint32_t)V.size());
                V.push_back(s);
            }
        }
        int n = (int)V.size();
        for (int i = 0; i < n; i++)
            for (int j = i; j < n; j++) addPairs(i, j);
        poolDirty = true;
    }

    inline void offerS1(u64 val, uint16_t ia, uint16_t ib, char op) {
        if (val < 1 || val > L || vmap.find(val) >= 0) return;
        if (s1map.insert(val, (uint32_t)S1.size())) S1.push_back({val, ia, ib, op});
    }

    inline void addPairs(int i, int j) {
        u64 a = V[i], b = V[j];
        if (a <= L - b) offerS1(a + b, i, j, '+');
        if (b > a) offerS1(b - a, j, i, '-');
        if (a > b) offerS1(a - b, i, j, '-');
        if (a > 1 && b > 1 && a <= L / b) offerS1(a * b, i, j, '*');
        if (a > 0 && b % a == 0 && b / a >= 1) offerS1(b / a, j, i, '/');
        if (b > 0 && a % b == 0 && a / b >= 1) offerS1(a / b, i, j, '/');
    }

    bool addValue(char op, u64 a, u64 b) {
        if (vmap.find(a) < 0 || vmap.find(b) < 0) return false;
        u64 v = 0;
        if (op == '+') { if (a <= L - b) v = a + b; }
        else if (op == '-') { if (a > b) v = a - b; }
        else if (op == '*') { if (b == 0 || a <= L / b) v = a * b; }
        else if (op == '/') { if (b > 0 && a % b == 0) v = a / b; }
        if (v < 1 || v > L) return false;
        if (vmap.find(v) >= 0) return true;
        uint32_t idx = (uint32_t)V.size();
        vmap.insert(v, idx);
        V.push_back(v);
        recipe[v] = {op, a, b, v};
        for (uint32_t i = 0; i <= idx; i++) addPairs(i, idx);
        poolDirty = true;
        return true;
    }

    bool loadFromProgram(const vector<array<int, 4>>& prog) {
        resetEmpty();
        vector<u64> regs(P.regs, 0);
        for (size_t i = 0; i < P.start.size(); i++) regs[i] = P.start[i];
        for (const auto& ins : prog) {
            char op = (char)ins[0];
            u64 a = regs[ins[1]], b = regs[ins[2]];
            u64 v = (op == '+') ? a + b : (op == '-') ? a - b : (op == '*') ? a * b : a / b;
            regs[ins[3]] = v;
            if (!addValue(op, a, b)) return false;
        }
        return true;
    }

    void loadFromRecipeSubset(const unordered_map<u64, Step>& recMap, const vector<u64>& keepOrder) {
        resetEmpty();
        for (u64 v : keepOrder) {
            auto it = recMap.find(v);
            if (it != recMap.end()) addValue(it->second.op, it->second.a, it->second.b);
        }
    }

    inline int codeCost(uint32_t code) const { return (code >> 31) ? 1 : 0; }
    inline u64 codeVal(uint32_t code) const { return (code >> 31) ? S1[code & 0x7FFFFFFFu].val : V[code]; }
    void emitCode(uint32_t code, vector<Step>& out) const {
        if (code == 0xFFFFFFFFu) return;
        if (code >> 31) {
            const auto& e = S1[code & 0x7FFFFFFFu];
            out.push_back({e.op, V[e.a], V[e.b], e.val});
        }
    }
    inline int lookup(u64 val, uint32_t& code) const {
        i64 iv = vmap.find(val);
        if (iv >= 0) { code = (uint32_t)iv; return 0; }
        i64 is = s1map.find(val);
        if (is >= 0) { code = ((uint32_t)is) | 0x80000000u; return 1; }
        return -1;
    }

    void rebuildPool() {
        if (!poolDirty) return;
        pool.clear(); halfPool.clear(); smallDivs.clear();
        pool.reserve(V.size() + S1.size());
        int hbLo = max(6, (int)(maxB * 0.22));
        int hbHi = max(14, (int)(maxB * 0.72));
        for (uint32_t i = 0; i < (uint32_t)V.size(); i++) {
            u64 v = V[i];
            pool.push_back({v, i});
            int b = 64 - __builtin_clzll(v);
            if (v >= 2 && b >= hbLo && b <= hbHi) halfPool.push_back({v, i});
            if (v >= 2 && v <= (1ULL << 38)) smallDivs.push_back({v, i});
        }
        for (uint32_t i = 0; i < (uint32_t)S1.size(); i++) {
            u64 v = S1[i].val;
            if (vmap.find(v) < 0) {
                uint32_t cd = i | 0x80000000u;
                pool.push_back({v, cd});
                int b = 64 - __builtin_clzll(v);
                if (v >= 2 && b >= hbLo && b <= hbHi) halfPool.push_back({v, cd});
                if (v >= 2 && v <= (1ULL << 36)) smallDivs.push_back({v, cd});
            }
        }
        sort(pool.begin(), pool.end());
        sort(halfPool.begin(), halfPool.end());
        sort(smallDivs.begin(), smallDivs.end());
        poolDirty = false;
    }

    vector<Step> tracePlan(const vector<BeamNode>& arch, int idx, const vector<Step>& baseSteps) const {
        vector<Step> raw = baseSteps;
        int cur = idx;
        while (arch[cur].parent >= 0) {
            const auto& nd = arch[cur];
            u64 X = nd.X, parX = arch[nd.parent].X;
            if (nd.kind == 1) {
                emitCode(nd.cA, raw);
                u64 A = codeVal(nd.cA);
                u64 P_val = A * X;
                raw.push_back({'*', A, X, P_val});
                if (nd.cR != 0xFFFFFFFFu) {
                    emitCode(nd.cR, raw);
                    u64 R = codeVal(nd.cR);
                    if (nd.sgn == '+') raw.push_back({'+', P_val, R, parX});
                    else if (nd.sgn == '-') raw.push_back({'-', P_val, R, parX});
                    else raw.push_back({'-', R, P_val, parX});
                }
            } else if (nd.kind == 2) {
                emitCode(nd.cA, raw);
                if (nd.cB != nd.cA) emitCode(nd.cB, raw);
                u64 A = codeVal(nd.cA), B = codeVal(nd.cB);
                u64 P_val = A * B;
                raw.push_back({'*', A, B, P_val});
                if (nd.sgn == '+') raw.push_back({'+', P_val, X, parX});
                else if (nd.sgn == '-') raw.push_back({'-', P_val, X, parX});
                else raw.push_back({'-', X, P_val, parX});
            } else if (nd.kind == 3) {
                emitCode(nd.cA, raw);
                u64 A = codeVal(nd.cA);
                if (nd.sgn == '+') raw.push_back({'+', A, X, parX});
                else if (nd.sgn == '-') raw.push_back({'-', A, X, parX});
                else raw.push_back({'-', X, A, parX});
            } else if (nd.kind == 4) {
                emitCode(nd.cA, raw);
                u64 d = codeVal(nd.cA);
                raw.push_back({'/', X, d, parX});
            }
            cur = nd.parent;
        }
        unordered_set<u64> have(V.begin(), V.end());
        vector<Step> clean;
        for (const auto& s : raw) {
            if (have.insert(s.v).second) clean.push_back(s);
        }
        return clean;
    }

    struct Plan {
        int cost = 999;
        vector<Step> steps;
    };

    // High-density Half-Width Bilinear + Congruence + Target-Diff Beam Search!
    vector<Plan> beamSolveTopK(u64 T, int beamWidth, int maxCost, int keepK, double noise) {
        vector<Plan> sols;
        int bestC = maxCost + 1;

        uint32_t c0;
        int k0 = lookup(T, c0);
        if (k0 >= 0) {
            Plan pl; pl.cost = k0; emitCode(c0, pl.steps);
            return {pl};
        }

        auto recordSol = [&](vector<Step> st) {
            int c = (int)st.size();
            if (c > min(bestC + 1, maxCost)) return;
            if (c < bestC) bestC = c;
            sols.push_back({c, std::move(st)});
        };

        vector<BeamNode> arch;
        arch.reserve(1024);
        arch.push_back({T, 0, (double)(64 - __builtin_clzll(T)) / 9.5, -1, 0, 0, 0, 0, 0});
        vector<int> frontier = {0};
        unordered_map<u64, int> seenMinOps;
        seenMinOps[T] = 0;

        for (int layer = 0; layer < 6 && !frontier.empty(); layer++) {
            vector<BeamNode> nextLayer;
            nextLayer.reserve(beamWidth * 64);

            for (int fidx : frontier) {
                u64 X = arch[fidx].X;
                int baseOps = arch[fidx].ops;
                int curCap = min(bestC + 1, maxCost);
                if (baseOps + 1 > curCap) continue;

                // Terminal Check A: 1..2-op X = v op w (v in V, w in V U S1)
                if (baseOps + 2 <= curCap) {
                    for (uint32_t i = 0; i < (uint32_t)V.size(); i++) {
                        u64 v = V[i];
                        auto chk2 = [&](u64 w, char op, u64 oa, u64 ob) {
                            uint32_t cw;
                            int cc = lookup(w, cw);
                            if (cc >= 0 && baseOps + cc + 1 <= min(bestC + 1, maxCost)) {
                                vector<Step> st;
                                emitCode(cw, st);
                                st.push_back({op, oa, ob, X});
                                recordSol(tracePlan(arch, fidx, st));
                            }
                        };
                        if (X > v) chk2(X - v, '+', X - v, v);
                        if (X <= L - v) chk2(X + v, '-', X + v, v);
                        if (v > X) chk2(v - X, '-', v, v - X);
                        if (v > 1 && X % v == 0) chk2(X / v, '*', X / v, v);
                        if (v > 1 && X <= L / v) chk2(X * v, '/', X * v, v);
                    }
                }
                if (baseOps + 2 > min(bestC + 1, maxCost)) continue;

                auto pushChild = [&](u64 nx, int addOps, uint8_t kind, uint32_t cA, uint32_t cB, uint32_t cR, char sgn) {
                    if (nx < 1 || nx > L || nx == X) return;
                    int totOps = baseOps + addOps;
                    int capNow = min(bestC + 1, maxCost);
                    if (totOps > capNow) return;
                    uint32_t cnx;
                    int knx = lookup(nx, cnx);
                    if (knx >= 0) {
                        if (totOps + knx <= capNow) {
                            BeamNode tmp = {nx, totOps, 0.0, fidx, kind, cA, cB, cR, sgn};
                            int tid = (int)arch.size();
                            arch.push_back(tmp);
                            vector<Step> baseSt;
                            emitCode(cnx, baseSt);
                            recordSol(tracePlan(arch, tid, baseSt));
                        }
                        return;
                    }
                    int nxb = 64 - __builtin_clzll(nx);
                    // Penalize dead-zone children (58..92% of X's bits) slightly to favor half-width drops!
                    double sc = totOps + (double)nxb / 9.5 + (noise > 0 ? rng.u() * noise : 0.0);
                    if (sc > min(bestC, maxCost) + 3.8) return;
                    auto it = seenMinOps.find(nx);
                    if (it != seenMinOps.end() && it->second <= totOps) return;
                    nextLayer.push_back({nx, totOps, sc, fidx, kind, cA, cB, cR, sgn});
                };

                // WEAPON 1: DENSE HALF-WIDTH BILINEAR SCAN X = A * B +- R
                auto scanBilinear = [&](u64 A, uint32_t cA) {
                    if (A < 2 || A > X) return;
                    u64 q = X / A;
                    if (q < 2) return;
                    auto it = lower_bound(pool.begin(), pool.end(), make_pair(q, 0u));
                    int rad = (layer == 0) ? 3 : 2;
                    for (int d = -rad; d <= rad; d++) {
                        auto jt = it + d;
                        if (jt < pool.begin() || jt >= pool.end()) continue;
                        u64 B = jt->first; uint32_t cB = jt->second;
                        if (B < 2 || (u128)A * B > (u128)L) continue;
                        u64 P_val = A * B;
                        int addOps = codeCost(cA) + (cB == cA ? 0 : codeCost(cB)) + 2;
                        if (baseOps + addOps > min(bestC + 1, maxCost)) continue;
                        if (P_val == X) {
                            vector<Step> st;
                            emitCode(cA, st);
                            if (cB != cA) emitCode(cB, st);
                            st.push_back({'*', A, B, P_val});
                            recordSol(tracePlan(arch, fidx, st));
                        } else if (P_val < X) {
                            pushChild(X - P_val, addOps, 2, cA, cB, 0xFFFFFFFFu, '+');
                        } else {
                            pushChild(P_val - X, addOps, 2, cA, cB, 0xFFFFFFFFu, '-');
                        }
                    }
                };
                for (uint32_t i = 0; i < (uint32_t)V.size(); i++) scanBilinear(V[i], i);
                if (layer <= 1) {
                    // Dense scan of halfPool (up to 6,000 at layer 0, 3,000 at layer 1!)
                    size_t nH = halfPool.size();
                    size_t budgetH = (layer == 0) ? 6000 : 3000;
                    size_t hstep = nH > budgetH ? nH / budgetH : 1;
                    size_t hoff = hstep > 1 ? rng(hstep) : 0;
                    for (size_t i = hoff; i < nH; i += hstep) {
                        uint32_t cd = halfPool[i].second;
                        u64 A = halfPool[i].first;
                        if ((cd >> 31) && (u128)A * A <= (u128)X * 3) {
                            scanBilinear(A, cd);
                        }
                    }
                }

                // WEAPON 2: FULL-RANGE Congruence Quotient-Remainder X = A * Q +- R (up to 36b A in V U S1!)
                // Scans ALL V first, then dense S1(V) up to 35,000 divisors at layer 0, 12,000 at layer 1!
                size_t nD = smallDivs.size();
                size_t budgetD = (layer == 0) ? 35000 : 12000;
                size_t dstep = nD > budgetD ? nD / budgetD : 1;
                size_t doff = dstep > 1 ? rng(dstep) : 0;
                for (size_t i = doff; i < nD; i += dstep) {
                    u64 A = smallDivs[i].first;
                    uint32_t cA = smallDivs[i].second;
                    if (A >= X) break;
                    int ca = codeCost(cA);
                    if (baseOps + ca + 2 > min(bestC + 1, maxCost)) continue;
                    u64 q = X / A;
                    u64 r = X - q * A;
                    if (r == 0) {
                        if (q >= 2) pushChild(q, ca + 1, 1, cA, 0, 0xFFFFFFFFu, '+');
                    } else {
                        uint32_t cR;
                        int cr = lookup(r, cR);
                        if (cr >= 0 && q >= 2) pushChild(q, ca + cr + 2, 1, cA, 0, cR, '+');
                        u64 r2 = A - r;
                        if ((u128)A * (q + 1) <= (u128)L) {
                            uint32_t cR2;
                            int cr2 = lookup(r2, cR2);
                            if (cr2 >= 0) pushChild(q + 1, ca + cr2 + 2, 1, cA, 0, cR2, '-');
                        }
                    }
                }

                // WEAPON 3: Additive Near-Miss (includes Target-to-Target Diffs!)
                {
                    auto it = lower_bound(pool.begin(), pool.end(), make_pair(X, 0u));
                    for (int d = -10; d <= 10; d++) {
                        auto jt = it + d;
                        if (jt < pool.begin() || jt >= pool.end()) continue;
                        u64 A = jt->first; uint32_t cA = jt->second;
                        if (A == X) continue;
                        int addOps = codeCost(cA) + 1;
                        if (A < X) pushChild(X - A, addOps, 3, cA, 0, 0xFFFFFFFFu, '+');
                        else pushChild(A - X, addOps, 3, cA, 0, 0xFFFFFFFFu, '-');
                    }
                }

                // WEAPON 4: Exact Division Overshoot X = Y / d
                if (layer <= 1) {
                    for (uint32_t i = 0; i < (uint32_t)V.size(); i++) {
                        u64 d = V[i];
                        if (d >= 2 && d <= 128 && (u128)X * d <= (u128)L) {
                            pushChild(X * d, 1, 4, i, 0, 0xFFFFFFFFu, '/');
                        }
                    }
                }
            }

            if (nextLayer.empty()) break;
            sort(nextLayer.begin(), nextLayer.end(), [](const BeamNode& a, const BeamNode& b) {
                return a.score < b.score;
            });
            frontier.clear();
            for (const auto& nd : nextLayer) {
                if ((int)frontier.size() >= beamWidth) break;
                if (nd.ops + 1 > min(bestC + 1, maxCost)) continue;
                auto it = seenMinOps.find(nd.X);
                if (it != seenMinOps.end() && it->second <= nd.ops) continue;
                seenMinOps[nd.X] = nd.ops;
                int id = (int)arch.size();
                arch.push_back(nd);
                frontier.push_back(id);
            }
        }

        sort(sols.begin(), sols.end(), [](const Plan& a, const Plan& b) { return a.cost < b.cost; });
        vector<Plan> uniq;
        set<vector<u64>> seenS;
        for (auto& pl : sols) {
            if (pl.cost > bestC + 1) break;
            vector<u64> sig;
            for (const auto& s : pl.steps) sig.push_back(s.v);
            sort(sig.begin(), sig.end());
            if (seenS.insert(sig).second) {
                uniq.push_back(std::move(pl));
                if ((int)uniq.size() >= keepK) break;
            }
        }
        return uniq;
    }

    vector<u64> pruneLive() const {
        unordered_set<u64> starts(P.start.begin(), P.start.end());
        unordered_set<u64> needed;
        vector<u64> st;
        for (u64 t : P.targets) if (!starts.count(t)) st.push_back(t);
        while (!st.empty()) {
            u64 v = st.back(); st.pop_back();
            if (needed.count(v) || starts.count(v)) continue;
            needed.insert(v);
            auto it = recipe.find(v);
            if (it != recipe.end()) { st.push_back(it->second.a); st.push_back(it->second.b); }
        }
        vector<u64> ord;
        for (u64 v : V) if (needed.count(v)) ord.push_back(v);
        return ord;
    }

    // Attempt to rip target window `ripTargets` and jointly re-synthesize in <= f ops AND 48-reg valid!
    bool tryWindowRebuild(const vector<u64>& curOrd, const unordered_map<u64, Step>& savedRec,
                          const unordered_map<u64, unordered_set<u64>>& tCone,
                          const vector<u64>& targets, const vector<u64>& ripTargets,
                          int beamW, double noise, bool allowPlateau, vector<array<int, 4>>& outProg,
                          int& outNewCost, int& outFreed, int& outDiffVals, bool& outSchedFail) {
        outSchedFail = false;
        outDiffVals = 0;
        unordered_set<u64> rset(ripTargets.begin(), ripTargets.end());
        unordered_set<u64> keep;
        for (u64 t : targets) if (!rset.count(t)) keep.insert(tCone.at(t).begin(), tCone.at(t).end());
        vector<u64> keepOrd;
        for (u64 v : curOrd) if (keep.count(v)) keepOrd.push_back(v);
        int curCost = (int)curOrd.size();
        int f = curCost - (int)keepOrd.size();
        outFreed = f;
        if (f < 2) return false;

        loadFromRecipeSubset(savedRec, keepOrd);

        vector<u64> rem;
        for (u64 t : ripTargets) if (vmap.find(t) < 0) rem.push_back(t);
        int budget = allowPlateau ? f : (f - 1);
        int added = 0;

        while (!rem.empty()) {
            if (added > budget) return false;
            rebuildPool();

            // Joint K-Target Hcub-style Top-6 plan evaluation!
            vector<vector<Plan>> allPlans(rem.size());
            unordered_map<u64, int> s1Freq;
            int minC = 999;
            int remBud = budget - added;
            if (remBud <= 0) return false;
            for (size_t i = 0; i < rem.size(); i++) {
                int capI = min(remBud, minC + 2);
                if (capI <= 0) break;
                auto pls = beamSolveTopK(rem[i], beamW, capI, 6, noise);
                if (!pls.empty()) {
                    minC = min(minC, pls[0].cost);
                    unordered_set<u64> tw;
                    for (const auto& pl : pls)
                        for (const auto& s : pl.steps)
                            if (s1map.find(s.v) >= 0) tw.insert(s.v);
                    for (u64 w : tw) s1Freq[w]++;
                }
                allPlans[i] = std::move(pls);
            }
            if (minC > remBud) return false;

            // Materialize any super-hub in S1(V) wanted by >= 3 remaining targets!
            u64 bestHub = 0; int bestHF = 2;
            for (const auto& [w, fr] : s1Freq) if (fr > bestHF) { bestHF = fr; bestHub = w; }
            if (bestHub && minC >= 3 && remBud >= minC + 1) {
                i64 si = s1map.find(bestHub);
                if (si >= 0) {
                    const auto& e = S1[si];
                    if (addValue(e.op, V[e.a], V[e.b])) { added++; continue; }
                }
            }

            // Pick (target, plan) minimizing cost - 0.70 * shared_s1_bonus, with mild novelty bonus on plateau!
            unordered_set<u64> oldSet(curOrd.begin(), curOrd.end());
            int bi = -1, bp = -1;
            double bsc = 1e18;
            for (size_t i = 0; i < rem.size(); i++) {
                for (size_t j = 0; j < allPlans[i].size(); j++) {
                    const auto& pl = allPlans[i][j];
                    if (pl.cost > min(remBud, minC + 1)) continue;
                    double bonus = 0.0;
                    int nov = 0;
                    for (const auto& s : pl.steps) {
                        auto it = s1Freq.find(s.v);
                        if (it != s1Freq.end() && it->second >= 2) bonus += (it->second - 1);
                        if (!oldSet.count(s.v)) nov++;
                    }
                    double sc = pl.cost - 0.70 * bonus - (allowPlateau ? 0.12 * nov : 0.0) + (noise > 0 ? rng.u() * noise * 0.5 : 0.0);
                    if (sc < bsc) { bsc = sc; bi = (int)i; bp = (int)j; }
                }
            }
            if (bi < 0) return false;
            for (const auto& s : allPlans[bi][bp].steps) {
                if (!addValue(s.op, s.a, s.b)) return false;
                added++;
            }
            rem.erase(rem.begin() + bi);
        }

        auto newOrd = pruneLive();
        int nc = (int)newOrd.size();
        if (nc > curCost) return false;
        unordered_set<u64> oldSet(curOrd.begin(), curOrd.end());
        int diffV = 0;
        for (u64 v : newOrd) if (!oldSet.count(v)) diffV++;
        outDiffVals = diffV;
        if (nc == curCost && (!allowPlateau || diffV == 0)) return false;
        outNewCost = nc;

        // Immediately certify 48-register schedulability!
        vector<array<int, 4>> schedProg;
        if (RegScheduler::schedule(P, newOrd, rng, schedProg, nc < curCost ? 5 : 2, nc < curCost ? 60000 : 15000)) {
            outProg = std::move(schedProg);
            return true;
        }
        outSchedFail = true;
        return false;
    }

    // Full time-budgeted RB-WRS v2 optimization loop with Macro-Plateau Surfing!
    int optimize(double secs, int maxK, int beamW, bool verbose, vector<array<int, 4>>& bestProg,
                 vector<array<int, 4>>& endProg, double& outOverlap) {
        double t0 = now_sec();
        bestProg = P.prog;
        endProg = P.prog;
        int bestCost = (int)P.prog.size();
        if (!loadFromProgram(bestProg)) { outOverlap = 1.0; return bestCost; }
        auto origOrd = pruneLive();
        unordered_set<u64> origSet(origOrd.begin(), origOrd.end());
        outOverlap = 1.0;

        unordered_set<u64> starts(P.start.begin(), P.start.end());
        vector<u64> targets;
        for (u64 t : P.targets) if (!starts.count(t)) targets.push_back(t);

        int wins = 0, plateaus = 0, tries = 0, strictDagHits = 0, strictSchedFails = 0;

        while (now_sec() - t0 < secs) {
            auto curOrd = pruneLive();
            int curCost = (int)curOrd.size();
            auto savedRec = recipe;

            // Compute per-target cones & private-cone / dead-zone scores
            unordered_map<u64, unordered_set<u64>> tCone;
            unordered_map<u64, vector<u64>> valToTargets;
            for (u64 t : targets) {
                unordered_set<u64> vis;
                vector<u64> st = {t};
                while (!st.empty()) {
                    u64 v = st.back(); st.pop_back();
                    if (vis.count(v) || starts.count(v)) continue;
                    vis.insert(v);
                    auto it = savedRec.find(v);
                    if (it != savedRec.end()) { st.push_back(it->second.a); st.push_back(it->second.b); }
                }
                for (u64 v : vis) valToTargets[v].push_back(t);
                tCone[t] = std::move(vis);
            }

            // Rank targets by private cost + dead-zone private nodes
            struct TScore { double sc; int priv; int pos; u64 t; };
            vector<TScore> tScores;
            unordered_map<u64, int> ordPos;
            for (int i = 0; i < (int)curOrd.size(); i++) ordPos[curOrd[i]] = i;
            for (u64 t : targets) {
                int pr = 0, pd = 0;
                for (u64 u : tCone[t]) {
                    if (u != t && valToTargets[u].size() == 1) {
                        pr++;
                        int ub = 64 - __builtin_clzll(u);
                        if (ub > maxB * 0.58 && ub <= maxB * 0.92) pd++;
                    }
                }
                tScores.push_back({pr + 0.6 * pd, pr, ordPos[t], t});
            }
            sort(tScores.begin(), tScores.end(), [](const TScore& a, const TScore& b) { return a.sc > b.sc; });

            // Build diverse candidate target windows W (randomized order after top singles!)
            vector<vector<u64>> windows;
            for (int i = 0; i < min((int)tScores.size(), 12); i++) {
                if (tScores[i].priv >= 2) windows.push_back({tScores[i].t});
            }
            for (int K : {2, 3, 4, 6}) {
                if (K <= maxK && K <= (int)tScores.size()) {
                    vector<u64> w;
                    for (int i = 0; i < K; i++) w.push_back(tScores[i].t);
                    windows.push_back(std::move(w));
                }
            }
            set<vector<u64>> seenW;
            for (const auto& [v, tgs] : valToTargets) {
                if ((int)tgs.size() >= 2 && (int)tgs.size() <= min(4, maxK)) {
                    vector<u64> gt = tgs; sort(gt.begin(), gt.end());
                    if (seenW.insert(gt).second) windows.push_back(std::move(gt));
                }
            }
            int topM = min((int)tScores.size(), 18);
            for (int r = 0; r < 24; r++) {
                int K = 1 + (int)rng(max(1, min(4, topM)));
                vector<int> idx(topM); iota(idx.begin(), idx.end(), 0);
                for (int i = 0; i < K; i++) swap(idx[i], idx[i + rng(topM - i)]);
                vector<u64> w;
                for (int i = 0; i < K; i++) w.push_back(tScores[idx[i]].t);
                windows.push_back(std::move(w));
            }
            if (plateaus > 0 && windows.size() > 2) {
                for (size_t i = windows.size(); i > 1; i--) swap(windows[i - 1], windows[rng(i)]);
            }

            bool movedThisPass = false;
            for (size_t wi = 0; wi < windows.size() && now_sec() - t0 < secs; wi++) {
                tries++;
                vector<array<int, 4>> candProg;
                int nc = 0, freed = 0, diffV = 0;
                bool sfail = false;
                double noise = (wi < 6 && plateaus == 0) ? 0.0 : 0.30;
                if (tryWindowRebuild(curOrd, savedRec, tCone, targets, windows[wi], beamW, noise, true,
                                     candProg, nc, freed, diffV, sfail)) {
                    if (nc < bestCost) {
                        strictDagHits++;
                        int gain = bestCost - nc;
                        bestCost = nc;
                        bestProg = std::move(candProg);
                        endProg = bestProg;
                        wins++;
                        if (verbose) {
                            cerr << "  [RB-WRS WIN -" << gain << "] " << P.id
                                 << " K=" << windows[wi].size() << " freed=" << freed
                                 << " -> " << bestCost << " (plateaus=" << plateaus << " dt=" << fixed << setprecision(2) << (now_sec() - t0) << "s)\n";
                        }
                        loadFromProgram(bestProg);
                        movedThisPass = true;
                        break;
                    } else if (nc == curCost && diffV >= 1) {
                        plateaus++;
                        endProg = std::move(candProg);
                        loadFromProgram(endProg);
                        movedThisPass = true;
                        break;
                    }
                } else {
                    if (sfail && nc > 0 && nc < bestCost) { strictDagHits++; strictSchedFails++; }
                    loadFromRecipeSubset(savedRec, curOrd);
                }
            }
            if (!movedThisPass) loadFromProgram(endProg);
        }

        auto finalOrd = pruneLive();
        int common = 0;
        for (u64 v : finalOrd) if (origSet.count(v)) common++;
        outOverlap = (double)common / max(1, (int)origSet.size());

        if (verbose) {
            cerr << P.id << " | orig=" << P.prog.size() << " -> best=" << bestCost
                 << " (delta=" << (bestCost - (int)P.prog.size()) << ") | tries=" << tries
                 << " plateaus=" << plateaus << " ov=" << fixed << setprecision(3) << outOverlap
                 << " strictDag=" << strictDagHits << " sFail=" << strictSchedFails
                 << " dt=" << setprecision(2) << (now_sec() - t0) << "s\n";
        }
        return bestCost;
    }
};

int main(int argc, char** argv) {
    double secs = 8.0;
    u64 seed = 20261130ULL;
    int maxK = 8, beamW = 24;
    bool verbose = false;
    for (int i = 1; i < argc; i++) {
        string a = argv[i];
        if (a == "--time") secs = atof(argv[++i]);
        else if (a == "--seed") seed = stoull(argv[++i]);
        else if (a == "--maxk") maxK = atoi(argv[++i]);
        else if (a == "--beam") beamW = atoi(argv[++i]);
        else if (a == "--verbose") verbose = true;
    }
    ios::sync_with_stdio(false);
    Puzzle p;
    u64 idx = 0;
    while (readPuzzle(cin, p)) {
        u64 sd = (seed * 0x9E3779B97F4A7C15ULL) ^ (hash<string>{}(p.id) + idx++);
        RbWrs eng(p, sd);
        vector<array<int, 4>> bestProg, endProg;
        double ov = 1.0;
        int bestC = eng.optimize(secs, maxK, beamW, verbose, bestProg, endProg, ov);
        if (bestC < (int)p.prog.size()) {
            cout << "R " << p.id << " " << p.prog.size() << " " << bestProg.size() << "\n";
            for (const auto& x : bestProg) {
                cout << (char)x[0] << " " << x[1] << " " << x[2] << " " << x[3] << "\n";
            }
            cout.flush();
        } else if (ov < 0.995 && endProg.size() == p.prog.size()) {
            cout << "V " << p.id << " " << p.prog.size() << " " << endProg.size() << "\n";
            for (const auto& x : endProg) {
                cout << (char)x[0] << " " << x[1] << " " << x[2] << " " << x[3] << "\n";
            }
            cout.flush();
        }
    }
    return 0;
}
