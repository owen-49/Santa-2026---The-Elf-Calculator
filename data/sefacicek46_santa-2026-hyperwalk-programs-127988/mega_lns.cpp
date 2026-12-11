// MEGA-LNS v2: Large-Scale Multi-Target & Hub Backbone Rip + Virtual-D2 CO-BEAM Re-Synthesis.
// Key features:
//   1. Rips K=2..8 target clusters OR full high-fanout hubs (freeing 10..60 instructions at once!)
//   2. MegaDict over ALL kept values (D0) + ALL 1-op pairs (D1 up to 450k)
//   3. 40M-entry Virtual-D2 terminal check: inv(v, c) in D1 for all c in D0 (~0.8ms/target!)
//   4. Big-divisor + Quotient-approx + Congruence + Exact division + Pollard-Rho + Snowball CO-BEAM
//   5. Exact closure verification & pruning, emitting direct wins (delta < 0) AND diverse macro-jump
//      value sets (delta <= +maxEmitDelta) for HYPERWALK 48-reg scheduling & basin collapse!
#include <algorithm>
#include <array>
#include <cassert>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <functional>
#include <iostream>
#include <numeric>
#include <random>
#include <set>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>
using namespace std;

using u64 = uint64_t;
using i64 = int64_t;
using u128 = __uint128_t;

static inline u64 hsh(u64 x) {
    x ^= x >> 30; x *= 0xbf58476d1ce4e5b9ULL;
    x ^= x >> 27; x *= 0x94d049bb133111ebULL;
    return x ^ (x >> 31);
}
static inline u64 mulmod(u64 a, u64 b, u64 m) { return (u128)a * b % m; }
static u64 powmod(u64 a, u64 e, u64 m) {
    u64 r = 1;
    while (e) { if (e & 1) r = mulmod(r, a, m); a = mulmod(a, a, m); e >>= 1; }
    return r;
}
static bool is_prime64(u64 n) {
    if (n < 2) return false;
    for (u64 p : {2ULL,3ULL,5ULL,7ULL,11ULL,13ULL,17ULL,19ULL,23ULL,29ULL,31ULL,37ULL}) {
        if (n == p) return true;
        if (n % p == 0) return false;
    }
    u64 d = n - 1, s = 0;
    while ((d & 1) == 0) { d >>= 1; s++; }
    for (u64 a : {2ULL,325ULL,9375ULL,28178ULL,450775ULL,9780504ULL,1795265022ULL}) {
        if (a % n == 0) continue;
        u64 x = powmod(a, d, n);
        if (x == 1 || x == n - 1) continue;
        bool comp = true;
        for (u64 r = 1; r < s; r++) {
            x = mulmod(x, x, n);
            if (x == n - 1) { comp = false; break; }
        }
        if (comp) return false;
    }
    return true;
}
static u64 pollard64(u64 n, mt19937_64& rng) {
    if ((n & 1) == 0) return 2;
    for (int att = 0; att < 3; att++) {
        u64 c = rng() % (n - 1) + 1, y = rng() % (n - 1) + 1;
        auto f = [&](u64 x) { return (mulmod(x, x, n) + c) % n; };
        u64 g = 1, q = 1, r = 1, x = y, ys = y;
        int steps = 0;
        while (g == 1 && steps < 3500) {
            x = y;
            for (u64 i = 0; i < r; i++) y = f(y);
            u64 k = 0;
            while (k < r && g == 1 && steps < 3500) {
                ys = y;
                u64 lim = min<u64>(64, r - k);
                for (u64 i = 0; i < lim; i++) {
                    y = f(y);
                    q = mulmod(q, x > y ? x - y : y - x, n);
                    steps++;
                }
                g = std::gcd(q, n);
                k += 64;
            }
            r <<= 1;
        }
        if (g == n) { do { ys = f(ys); g = std::gcd(x > ys ? x - ys : ys - x, n); } while (g == 1); }
        if (g > 1 && g < n) return g;
    }
    return n;
}
static void factor_fast(u64 n, mt19937_64& rng, vector<pair<u64,int>>& pf) {
    pf.clear();
    if (n <= 1) return;
    static const u64 SP[] = {2,3,5,7,11,13,17,19,23,29,31,37,41,43,47,53,59,61,67,71,73,79,83,89,97};
    vector<u64> fs;
    for (u64 p : SP) while (n % p == 0) { fs.push_back(p); n /= p; }
    if (n > 1) {
        vector<u64> st = {n};
        int bud = 10;
        while (!st.empty() && bud-- > 0) {
            u64 x = st.back(); st.pop_back();
            if (x <= 1) continue;
            if (is_prime64(x)) { fs.push_back(x); continue; }
            u64 d = pollard64(x, rng);
            if (d == x) { fs.push_back(x); continue; }
            st.push_back(d); st.push_back(x / d);
        }
    }
    sort(fs.begin(), fs.end());
    for (u64 p : fs) {
        if (pf.empty() || pf.back().first != p) pf.push_back({p, 1});
        else pf.back().second++;
    }
}

static inline u64 apply_op(char op, u64 a, u64 b, u64 L) {
    if (op == '+') return (a <= L - b) ? (a + b) : 0;
    if (op == '-') return (a > b) ? (a - b) : 0;
    if (op == '*') return ((u128)a * b <= (u128)L) ? (a * b) : 0;
    if (op == '/') return (b > 0 && a % b == 0) ? (a / b) : 0;
    return 0;
}

struct Puzzle {
    string id;
    vector<u64> starts, targets;
    u64 L;
    int regs;
    vector<array<int, 4>> prog;
};

static bool readPuzzle(istream& in, Puzzle& p) {
    string tag;
    while (in >> tag) if (tag == "P") break;
    if (!in) return false;
    p = Puzzle();
    int ns, nt, np;
    in >> p.id >> ns;
    p.starts.resize(ns);
    for (int i = 0; i < ns; i++) in >> p.starts[i];
    in >> nt;
    p.targets.resize(nt);
    for (int i = 0; i < nt; i++) in >> p.targets[i];
    in >> p.L >> p.regs >> np;
    p.prog.resize(np);
    for (int i = 0; i < np; i++) {
        string op; int a, b, d;
        in >> op >> a >> b >> d;
        p.prog[i] = {(int)op[0], a, b, d};
    }
    return true;
}

struct FlatMap {
    vector<u64> keys; vector<int> vals; vector<uint32_t> used;
    size_t mask = 0;
    void init(int bits) {
        size_t n = 1ULL << bits;
        keys.assign(n, 0); vals.assign(n, -1); mask = n - 1; used.clear();
    }
    void clear() { for (uint32_t i : used) keys[i] = 0; used.clear(); }
    inline int get(u64 k) const {
        if (!k) return -1;
        size_t i = hsh(k) & mask;
        while (true) {
            u64 kk = keys[i];
            if (kk == k) return vals[i];
            if (!kk) return -1;
            i = (i + 1) & mask;
        }
    }
    inline bool put(u64 k, int v) {
        if (!k || used.size() * 8 > keys.size() * 7) return false;
        size_t i = hsh(k) & mask;
        while (keys[i]) { if (keys[i] == k) return false; i = (i + 1) & mask; }
        keys[i] = k; vals[i] = v; used.push_back((uint32_t)i);
        return true;
    }
};

struct Expr { u64 v; int a, b; char op; int cost; };

struct MegaDict {
    u64 L;
    vector<Expr> e;
    FlatMap idx;
    int n0 = 0, n1 = 0;
    array<vector<pair<u64, int>>, 2> sorted;
    vector<int> big_divs;
    vector<int> small_divs; // D0 values in [2..128] for quotient approx & exact div
    struct CongFactor { int id; u64 f; unordered_map<u64, pair<int, int>> buck; };
    vector<CongFactor> cong;

    MegaDict(u64 lim) : L(lim) { idx.init(20); } // 1M slots

    void add(u64 v, int a, int b, char op, int c) {
        if (!v || v > L) return;
        int id = (int)e.size();
        if (idx.put(v, id)) e.push_back({v, a, b, op, c});
    }

    void combine(int i, int j, int c) {
        u64 a = e[i].v, b = e[j].v;
        if (a <= L - b) add(a + b, i, j, '+', c);
        if (a > b) add(a - b, i, j, '-', c);
        else if (b > a) add(b - a, j, i, '-', c);
        if (a > 1 && b > 1 && (u128)a * b <= (u128)L) add(a * b, i, j, '*', c);
        if (b > 1 && a % b == 0) add(a / b, i, j, '/', c);
        if (a > 1 && b % a == 0) add(b / a, j, i, '/', c);
    }

    void build(const vector<u64>& kept_vals) {
        e.clear(); idx.clear();
        sorted[0].clear(); sorted[1].clear();
        big_divs.clear(); small_divs.clear(); cong.clear();

        for (u64 v : kept_vals) add(v, -1, -1, 0, 0);
        n0 = (int)e.size();
        for (int i = 0; i < n0 && (int)e.size() < 450000; i++)
            for (int j = 0; j <= i && (int)e.size() < 450000; j++)
                combine(i, j, 1);
        n1 = (int)e.size();

        for (int i = 0; i < n1; i++) sorted[e[i].cost].push_back({e[i].v, i});
        sort(sorted[0].begin(), sorted[0].end());
        sort(sorted[1].begin(), sorted[1].end());

        for (int i = 0; i < n0; i++) {
            if (e[i].v >= 2) big_divs.push_back(i);
            if (e[i].v >= 2 && e[i].v <= 1024 && small_divs.size() < 24) small_divs.push_back(i);
        }
        vector<pair<u64, int>> d1b;
        for (int i = n0; i < n1; i++) if (e[i].v >= 256 && e[i].v <= (1ULL << 36)) d1b.push_back({e[i].v, i});
        sort(d1b.begin(), d1b.end());
        size_t stride = max<size_t>(1, d1b.size() / 1200);
        for (size_t i = 0; i < d1b.size(); i += stride) big_divs.push_back(d1b[i].second);

        vector<int> f_cands;
        for (int f = 0; f < n0; f++) if (e[f].v >= 3 && e[f].v <= (1ULL << 26)) f_cands.push_back(f);
        if (f_cands.size() > 64) {
            sort(f_cands.begin(), f_cands.end(), [&](int a, int b) {
                int ba = 64 - __builtin_clzll(e[a].v), bb = 64 - __builtin_clzll(e[b].v);
                return abs(ba - 16) < abs(bb - 16);
            });
            f_cands.resize(64);
        }
        size_t a_stride = max<size_t>(1, (size_t)max(1, n1 - n0) / 3000);
        for (int f : f_cands) {
            u64 fv = e[f].v;
            CongFactor cf; cf.id = f; cf.f = fv;
            cf.buck.reserve(2048);
            for (int i = 0; i < n0; i++) {
                if (i == f) continue;
                u64 r = e[i].v % fv;
                auto it = cf.buck.find(r);
                if (it == cf.buck.end()) cf.buck.emplace(r, make_pair(i, -1));
                else if (it->second.first < 0) it->second.first = i;
            }
            for (int i = n0; i < n1; i += (int)a_stride) {
                u64 r = e[i].v % fv;
                auto it = cf.buck.find(r);
                if (it == cf.buck.end()) cf.buck.emplace(r, make_pair(-1, i));
                else if (it->second.second < 0) it->second.second = i;
            }
            cong.push_back(std::move(cf));
        }
    }
};

// Link transforms child value `cv` -> parent value `pv`:
//   - if op == '/': pv = cv / factor (when factor >= 0, atom < 0)
//   - else: work = (factor >= 0 ? cv * factor : cv); pv = work ± atom (or atom - work)
struct Link { int factor = -1, atom = -1; char op = 0; };
struct BState { u64 v; int cost; int parent; Link link; double rank; };
struct BeamResult {
    int best_cost = 9999;
    int end_idx = -1;
    int terminal_id = -1;   // hit in D0 U D1
    int terminal_c = -1;    // if >= 0, virtual-D2 hit: v is 1 op from (terminal_id, terminal_c in D0)
    vector<BState> hist;
    vector<u64> d1_sub;
};

static BeamResult run_beam(const MegaDict& d, u64 target, int width, double alpha,
                           const unordered_map<u64, int>& shared_bonus, mt19937_64& rng) {
    BeamResult res;
    int tid = d.idx.get(target);
    if (tid >= 0) { res.best_cost = d.e[tid].cost; res.terminal_id = tid; return res; }

    auto expr_cost = [&](int id) { return id < 0 ? 0 : 1 + d.e[id].cost; };
    res.hist.push_back({target, 0, -1, {}, 0.0});
    vector<int> front = {0};
    unordered_map<u64, int> visited; visited.reserve(1024);
    visited[target] = 0;
    vector<BState> next;

    // 40M-entry Virtual-D2 exact terminal check: is inv(v, c) in D1 for ANY c in D0?
    auto check_virtual_d2 = [&](int p) {
        int cp = res.hist[p].cost;
        if (cp + 2 >= res.best_cost) return;
        u64 v = res.hist[p].v;
        auto try_hit = [&](u64 w, int ci) {
            if (!w || w > d.L) return;
            int hit = d.idx.get(w);
            if (hit < 0) return;
            int tot = cp + 1 + d.e[hit].cost;
            if (tot < res.best_cost) {
                res.best_cost = tot;
                res.end_idx = p;
                res.terminal_id = hit;
                res.terminal_c = ci;
            }
        };
        for (int ci = 0; ci < d.n0; ci++) {
            u64 c = d.e[ci].v;
            if (v > c) try_hit(v - c, ci);
            else if (c > v) try_hit(c - v, ci);
            if (v <= d.L - c) try_hit(v + c, ci);
            if (c > 1) {
                if (v % c == 0) try_hit(v / c, ci);
                if (c > v && c % v == 0) try_hit(c / v, ci);
                if ((u128)v * c <= (u128)d.L) try_hit(v * c, ci);
            }
            if (cp + 1 >= res.best_cost) return;
        }
    };

    auto offer = [&](int p, u64 v, int f, int a, char op) {
        if (!v || v > d.L) return;
        int c = res.hist[p].cost + expr_cost(f) + expr_cost(a);
        if (c >= res.best_cost) return;
        int hit = d.idx.get(v);
        if (hit >= 0) {
            int tot = c + d.e[hit].cost;
            if (tot < res.best_cost) {
                res.best_cost = tot;
                res.end_idx = (int)res.hist.size();
                res.terminal_id = hit;
                res.terminal_c = -1;
                res.hist.push_back({v, c, p, {f, a, op}, (double)tot});
            }
            return;
        }
        if (c + 1 >= res.best_cost) return;
        auto it = visited.find(v);
        if (it != visited.end() && it->second <= c) return;
        visited[v] = c;
        double bonus = 0.0;
        auto sb = shared_bonus.find(v);
        if (sb != shared_bonus.end() && sb->second >= 2) bonus = min(2.0, 0.85 * (sb->second - 1));
        double rk = (double)c + alpha * log2((double)v + 1.0) - bonus;
        if ((int)next.size() >= width && rk >= next.back().rank) return;
        for (auto& st : next) {
            if (st.v == v) {
                if (c < st.cost) { st.cost = c; st.parent = p; st.link = {f, a, op}; st.rank = rk; }
                return;
            }
        }
        auto pos = upper_bound(next.begin(), next.end(), rk, [](double x, const BState& s) { return x < s.rank; });
        next.insert(pos, {v, c, p, {f, a, op}, rk});
        if ((int)next.size() > width) next.pop_back();
    };

    for (int depth = 0; depth < 7 && !front.empty(); depth++) {
        for (int p : front) check_virtual_d2(p);
        next.clear();
        for (int p : front) {
            u64 v = res.hist[p].v;
            if (res.hist[p].cost + 1 >= res.best_cost) continue;

            // 1. Exact Congruence Lookup
            for (const auto& cf : d.cong) {
                u64 rem = v % cf.f;
                auto it1 = cf.buck.find(rem);
                if (it1 != cf.buck.end()) {
                    for (int aid : {it1->second.first, it1->second.second}) {
                        if (aid >= 0 && v > d.e[aid].v) offer(p, (v - d.e[aid].v) / cf.f, cf.id, aid, '+');
                    }
                }
                u64 nrem = (rem == 0) ? 0 : (cf.f - rem);
                auto it2 = cf.buck.find(nrem);
                if (it2 != cf.buck.end()) {
                    for (int aid : {it2->second.first, it2->second.second}) {
                        if (aid >= 0 && v <= d.L - d.e[aid].v) offer(p, (v + d.e[aid].v) / cf.f, cf.id, aid, '-');
                    }
                }
            }
            // 2. Nearest-value difference (D0 and D1)
            for (int c = 0; c < 2; c++) {
                const auto& arr = d.sorted[c];
                auto it = lower_bound(arr.begin(), arr.end(), make_pair(v, -1));
                int base = (int)(it - arr.begin());
                for (int k = -4; k <= 3; k++) {
                    int pos = base + k;
                    if (pos < 0 || pos >= (int)arr.size()) continue;
                    u64 av = arr[pos].first; int aid = arr[pos].second;
                    if (av == v) continue;
                    if (v > av) offer(p, v - av, -1, aid, '+');
                    else offer(p, av - v, -1, aid, 'r');
                }
            }
            // 3. Big-divisor quotient-remainder (D0 U 1200 D1)
            for (int fid : d.big_divs) {
                u64 fv = d.e[fid].v;
                if (fv > v) continue;
                u64 q0 = v / fv;
                for (u64 qv : {q0, q0 + 1}) {
                    if (qv == 0 || (u128)qv * fv > (u128)d.L) continue;
                    u64 prod = qv * fv;
                    u64 r = (v >= prod) ? (v - prod) : (prod - v);
                    char op = (v >= prod) ? '+' : '-';
                    if (r == 0) offer(p, qv, fid, -1, '+');
                    else { int rid = d.idx.get(r); if (rid >= 0) offer(p, qv, fid, rid, op); }
                    if (r > 0 && r < v) {
                        int pid = d.idx.get(prod);
                        if (pid >= 0) offer(p, r, -1, pid, op == '+' ? '+' : 'r');
                    }
                }
            }
            // 4. Quotient approximation (v = b * f ± err) & Exact Division (v = (v*f)/f) for small D0 factors
            for (int fid : d.small_divs) {
                u64 fv = d.e[fid].v;
                // 4a. Quotient approx: find b in D0/D1 near v/f
                if (v >= fv) {
                    u64 q = v / fv;
                    for (int c = 0; c < 2; c++) {
                        const auto& arr = d.sorted[c];
                        auto it = lower_bound(arr.begin(), arr.end(), make_pair(q, -1));
                        int base = (int)(it - arr.begin());
                        for (int k = -1; k <= 1; k++) {
                            int pos = base + k;
                            if (pos < 0 || pos >= (int)arr.size()) continue;
                            u64 bv = arr[pos].first; int bid = arr[pos].second;
                            if ((u128)bv * fv > (u128)d.L) continue;
                            u64 prod = bv * fv;
                            if (prod == v) {
                                int tot = res.hist[p].cost + 1 + d.e[bid].cost;
                                if (tot < res.best_cost) {
                                    // Direct hit via factor * b!
                                    offer(p, bv, fid, -1, '+');
                                }
                            } else {
                                u64 err = (v > prod) ? (v - prod) : (prod - v);
                                if (err < v / 2) {
                                    int pid = d.idx.get(prod);
                                    if (pid >= 0) offer(p, err, -1, pid, (v > prod) ? '+' : 'r');
                                }
                            }
                        }
                    }
                }
                // 4b. Exact division: v = (v * fv) / fv if v * fv is close to D0/D1!
                if ((u128)v * fv <= (u128)d.L && depth <= 2) {
                    u64 vf = v * fv;
                    int hit = d.idx.get(vf);
                    if (hit >= 0) {
                        offer(p, vf, fid, -1, '/');
                    } else if (depth == 0) {
                        // Check if vf is within 1 op of D0!
                        const auto& arr = d.sorted[0];
                        auto it = lower_bound(arr.begin(), arr.end(), make_pair(vf, -1));
                        int base = (int)(it - arr.begin());
                        for (int k = -1; k <= 0; k++) {
                            int pos = base + k;
                            if (pos < 0 || pos >= (int)arr.size()) continue;
                            u64 av = arr[pos].first;
                            u64 diff = (vf > av) ? (vf - av) : (av - vf);
                            if (diff > 0 && diff < v / 4) offer(p, vf, fid, -1, '/');
                        }
                    }
                }
            }
            // 5. Exact Pollard-Rho Factor-Offset on depth==0
            if (depth == 0 && v >= (1ULL << 22)) {
                vector<pair<u64, int>> pf; vector<u64> divs;
                int nchk = min(d.n0, 24);
                for (int ci = -1; ci < nchk; ci++) {
                    int aid = ci; u64 av = (ci < 0) ? 0 : d.e[ci].v;
                    pair<u64, char> cs[2]; int nc = 0;
                    if (aid < 0) cs[nc++] = {v, '+'};
                    else {
                        if (v > av) cs[nc++] = {v - av, '+'};
                        if (v <= d.L - av) cs[nc++] = {v + av, '-'};
                    }
                    for (int k = 0; k < nc; k++) {
                        u64 N = cs[k].first; char op = cs[k].second;
                        factor_fast(N, rng, pf);
                        divs.clear(); divs.push_back(1);
                        for (auto& [pr, ex] : pf) {
                            size_t sz = divs.size(); u64 m = 1;
                            for (int e = 1; e <= ex && divs.size() < 256; e++) {
                                m *= pr;
                                for (size_t j = 0; j < sz && divs.size() < 256; j++) divs.push_back(divs[j] * m);
                            }
                        }
                        for (u64 A : divs) {
                            if (A < 4 || A >= N) continue;
                            int fid = d.idx.get(A);
                            if (fid >= 0) offer(p, N / A, fid, aid, op);
                        }
                    }
                }
            }
        }
        front.clear();
        for (auto& st : next) {
            int id = (int)res.hist.size();
            res.hist.push_back(st);
            front.push_back(id);
            if (depth == 0) res.d1_sub.push_back(st.v);
        }
    }
    return res;
}

struct DagNode { u64 v; char op; int a, b; };

// Exact closure check + dead-node pruner on a candidate value set (ordered non-seed values)
static bool verify_and_prune_set(const Puzzle& p, const vector<u64>& raw_vals, vector<u64>& clean_out) {
    unordered_set<u64> sset(p.starts.begin(), p.starts.end());
    vector<u64> nodes;
    unordered_map<u64, int> idx;
    for (u64 s : p.starts) if (!idx.count(s)) { idx[s] = (int)nodes.size(); nodes.push_back(s); }
    int nseeds = (int)nodes.size();

    // Iteratively build closed DAG (in case order isn't strictly topological)
    vector<pair<int, int>> par(nseeds, {-1, -1});
    vector<u64> pool;
    for (u64 v : raw_vals) if (v > 0 && v <= p.L && !idx.count(v)) pool.push_back(v);
    // Deduplicate pool preserving order
    {
        unordered_set<u64> seen;
        vector<u64> uq;
        for (u64 v : pool) if (seen.insert(v).second) uq.push_back(v);
        pool = std::move(uq);
    }

    auto find_der = [&](u64 v, int& pa, int& pb) -> bool {
        int m = (int)nodes.size();
        for (int i = 0; i < m; i++) {
            u64 a = nodes[i];
            // v = a + b => b = v - a
            if (v > a) { auto it = idx.find(v - a); if (it != idx.end()) { pa = i; pb = it->second; return true; } }
            // v = a - b => b = a - v
            if (a > v) { auto it = idx.find(a - v); if (it != idx.end()) { pa = i; pb = it->second; return true; } }
            // v = b - a => b = v + a
            if (v <= p.L - a) { auto it = idx.find(v + a); if (it != idx.end()) { pa = it->second; pb = i; return true; } }
            // v = a * b => b = v / a
            if (a > 1 && v % a == 0) { auto it = idx.find(v / a); if (it != idx.end()) { pa = i; pb = it->second; return true; } }
            // v = a / b => b = a / v
            if (a > v && a % v == 0) { auto it = idx.find(a / v); if (it != idx.end()) { pa = i; pb = it->second; return true; } }
            // v = b / a => b = v * a
            if (a > 1 && (u128)v * a <= (u128)p.L) { auto it = idx.find(v * a); if (it != idx.end()) { pa = it->second; pb = i; return true; } }
        }
        return false;
    };

    vector<char> used(pool.size(), 0);
    for (int pass = 0; pass < 8; pass++) {
        bool prog = false;
        for (size_t i = 0; i < pool.size(); i++) {
            if (used[i]) continue;
            int pa = -1, pb = -1;
            if (find_der(pool[i], pa, pb)) {
                idx[pool[i]] = (int)nodes.size();
                nodes.push_back(pool[i]);
                par.push_back({pa, pb});
                used[i] = 1;
                prog = true;
            }
        }
        if (!prog) break;
    }

    for (u64 t : p.targets) if (!idx.count(t)) return false;

    // Back-trace strictly needed nodes from targets
    int M = (int)nodes.size();
    vector<char> need(M, 0);
    vector<int> st;
    for (u64 t : p.targets) {
        int id = idx[t];
        if (!need[id]) { need[id] = 1; st.push_back(id); }
    }
    while (!st.empty()) {
        int u = st.back(); st.pop_back();
        if (u < nseeds) continue;
        int a = par[u].first, b = par[u].second;
        if (a >= 0 && !need[a]) { need[a] = 1; st.push_back(a); }
        if (b >= 0 && !need[b]) { need[b] = 1; st.push_back(b); }
    }
    clean_out.clear();
    for (int u = nseeds; u < M; u++) if (need[u]) clean_out.push_back(nodes[u]);
    return true;
}

int main(int argc, char** argv) {
    int trials = (argc > 1) ? atoi(argv[1]) : 24;
    int width = (argc > 2) ? atoi(argv[2]) : 16;
    int maxEmitDelta = (argc > 3) ? atoi(argv[3]) : 2;
    int maxEmitCount = (argc > 4) ? atoi(argv[4]) : 5;
    u64 seed = (argc > 5) ? strtoull(argv[5], nullptr, 10) : 20261126ULL;

    ios::sync_with_stdio(false);
    Puzzle p;
    mt19937_64 rng(seed);
    while (readPuzzle(cin, p)) {
        auto t0 = chrono::steady_clock::now();
        vector<DagNode> orig;
        unordered_map<u64, int> v2id;
        vector<int> reg_nid(p.regs, -1);
        for (size_t i = 0; i < p.starts.size(); i++) {
            u64 s = p.starts[i];
            if (!v2id.count(s)) { v2id[s] = (int)orig.size(); orig.push_back({s, 0, -1, -1}); }
            reg_nid[i] = v2id[s];
        }
        int nseeds = (int)orig.size();
        for (auto& ins : p.prog) {
            char op = (char)ins[0]; int i = ins[1], j = ins[2], d = ins[3];
            int na = reg_nid[i], nb = reg_nid[j];
            u64 v = apply_op(op, orig[na].v, orig[nb].v, p.L);
            if (!v2id.count(v)) { v2id[v] = (int)orig.size(); orig.push_back({v, op, na, nb}); }
            reg_nid[d] = v2id[v];
        }
        int N = (int)orig.size();
        int orig_ops = (int)p.prog.size();
        int nt = (int)p.targets.size();
        vector<int> t_nid(nt);
        for (int ti = 0; ti < nt; ti++) t_nid[ti] = v2id.at(p.targets[ti]);

        unordered_set<u64> orig_nonseed;
        for (int u = nseeds; u < N; u++) orig_nonseed.insert(orig[u].v);

        vector<u64> rmask(N, 0);
        for (int ti = 0; ti < nt; ti++) rmask[t_nid[ti]] |= (1ULL << ti);
        for (int u = N - 1; u >= 0; u--) {
            if (orig[u].op) {
                rmask[orig[u].a] |= rmask[u];
                rmask[orig[u].b] |= rmask[u];
            }
        }

        // Collect hub masks (non-seed nodes supporting 2..10 targets)
        vector<u64> hub_masks;
        {
            unordered_set<u64> seen_m;
            for (int u = nseeds; u < N; u++) {
                int pc = __builtin_popcountll(rmask[u]);
                if (pc >= 2 && pc <= min(10, nt - 1) && seen_m.insert(rmask[u]).second)
                    hub_masks.push_back(rmask[u]);
            }
            sort(hub_masks.begin(), hub_masks.end(), [&](u64 a, u64 b) {
                return __builtin_popcountll(a) < __builtin_popcountll(b);
            });
        }

        int best_delta = 999999, best_f = 0, best_new = 0, best_chg = 0;
        struct Cand { int delta; int chg; vector<u64> vals; u64 sig; };
        vector<Cand> cands;
        unordered_set<u64> seen_sig;

        static const int KS[] = {2, 3, 4, 5, 6, 8};

        for (int tr = 0; tr < trials; tr++) {
            u64 rip_mask = 0;
            // Alternate between HUB-KNOCKOUT and diverse K-cluster rips!
            if ((tr % 3 == 1) && !hub_masks.empty()) {
                rip_mask = hub_masks[rng() % hub_masks.size()];
            } else {
                int ripK = min(nt - 1, KS[tr % 6]);
                if (ripK < 1) ripK = 1;
                if (tr == 0) {
                    int first_t = 0, max_e = -1;
                    for (int ti = 0; ti < nt; ti++) {
                        int e = 0; u64 bit = 1ULL << ti;
                        for (int u = nseeds; u < N; u++) if (rmask[u] == bit) e++;
                        if (e > max_e) { max_e = e; first_t = ti; }
                    }
                    rip_mask |= (1ULL << first_t);
                } else {
                    rip_mask |= (1ULL << (rng() % nt));
                }
                while (__builtin_popcountll(rip_mask) < ripK) {
                    int best_t = -1, best_gain = -1;
                    for (int ti = 0; ti < nt; ti++) {
                        if ((rip_mask >> ti) & 1ULL) continue;
                        u64 nm = rip_mask | (1ULL << ti);
                        int g = 0;
                        for (int u = nseeds; u < N; u++)
                            if (rmask[u] && (rmask[u] & ~nm) == 0 && (rmask[u] & ~rip_mask) != 0) g++;
                        if (tr > 0) g += (int)(rng() % 4);
                        if (g > best_gain) { best_gain = g; best_t = ti; }
                    }
                    if (best_t < 0) break;
                    rip_mask |= (1ULL << best_t);
                }
            }

            vector<u64> kept_vals;
            unordered_set<u64> cur_set;
            int freed = 0;
            for (int u = 0; u < N; u++) {
                if (u < nseeds || (rmask[u] & ~rip_mask) != 0) {
                    kept_vals.push_back(orig[u].v);
                    cur_set.insert(orig[u].v);
                } else if (rmask[u] != 0) {
                    freed++;
                }
            }
            if (freed < 3) continue;

            vector<u64> ripped_targets;
            for (int ti = 0; ti < nt; ti++) if ((rip_mask >> ti) & 1ULL) ripped_targets.push_back(p.targets[ti]);

            double alpha = 0.13 + 0.08 * ((double)(rng() % 100) / 100.0);
            vector<char> rdone(ripped_targets.size(), 0);
            int rrem = (int)ripped_targets.size();
            int added_ops = 0;
            MegaDict dict(p.L);
            unordered_map<u64, int> shared_sub;

            auto mat_dict = [&](auto&& self, int id) -> void {
                if (id < 0) return;
                u64 v = dict.e[id].v;
                if (cur_set.count(v)) return;
                self(self, dict.e[id].a);
                self(self, dict.e[id].b);
                if (cur_set.insert(v).second) { kept_vals.push_back(v); added_ops++; }
            };
            auto mat_beam = [&](const BeamResult& br) {
                if (br.end_idx < 0) {
                    if (br.terminal_id >= 0) mat_dict(mat_dict, br.terminal_id);
                    return;
                }
                int cur = br.end_idx;
                mat_dict(mat_dict, br.terminal_id);
                if (br.terminal_c >= 0) {
                    mat_dict(mat_dict, br.terminal_c);
                    u64 ev = br.hist[cur].v;
                    if (cur_set.insert(ev).second) { kept_vals.push_back(ev); added_ops++; }
                }
                while (br.hist[cur].parent >= 0) {
                    int par = br.hist[cur].parent;
                    u64 cv = br.hist[cur].v, pv = br.hist[par].v;
                    const Link& lk = br.hist[cur].link;
                    if (lk.op == '/' && lk.factor >= 0) {
                        mat_dict(mat_dict, lk.factor);
                        if (cur_set.insert(pv).second) { kept_vals.push_back(pv); added_ops++; }
                    } else {
                        u64 work = cv;
                        if (lk.factor >= 0) {
                            mat_dict(mat_dict, lk.factor);
                            u64 prod = work * dict.e[lk.factor].v;
                            if (cur_set.insert(prod).second) { kept_vals.push_back(prod); added_ops++; }
                            work = prod;
                        }
                        if (lk.atom >= 0) {
                            mat_dict(mat_dict, lk.atom);
                            if (cur_set.insert(pv).second) { kept_vals.push_back(pv); added_ops++; }
                        }
                    }
                    cur = par;
                }
            };

            bool ok = true;
            while (rrem > 0) {
                dict.build(kept_vals);
                int best_i = -1, best_c = 9999;
                BeamResult best_br;
                unordered_map<u64, int> next_sh;
                for (size_t i = 0; i < ripped_targets.size(); i++) {
                    if (rdone[i]) continue;
                    if (cur_set.count(ripped_targets[i])) { rdone[i] = 1; rrem--; continue; }
                    BeamResult br = run_beam(dict, ripped_targets[i], width, alpha, shared_sub, rng);
                    for (u64 sg : br.d1_sub) next_sh[sg]++;
                    if (br.best_cost < best_c || (br.best_cost == best_c && (rng() & 1))) {
                        best_c = br.best_cost; best_i = (int)i; best_br = std::move(br);
                    }
                }
                shared_sub = std::move(next_sh);
                if (best_i < 0 || best_c >= 9999) { ok = false; break; }
                mat_beam(best_br);
                rdone[best_i] = 1; rrem--;
                // Early abort if already way worse than best allowed emit
                if (added_ops - freed > maxEmitDelta + 5) { ok = false; break; }
            }
            if (!ok) continue;

            // Exact closure verification + dead-node pruning!
            vector<u64> clean;
            if (!verify_and_prune_set(p, kept_vals, clean)) continue;
            int new_ops = (int)clean.size();
            int delta = new_ops - orig_ops;
            int chg = 0;
            u64 sig = 0;
            for (u64 v : clean) {
                if (!orig_nonseed.count(v)) chg++;
                sig ^= hsh(v);
            }
            if (delta < best_delta || (delta == best_delta && chg > best_chg)) {
                best_delta = delta; best_f = freed; best_new = added_ops; best_chg = chg;
            }
            if (delta <= maxEmitDelta && (delta < 0 || chg >= 4) && seen_sig.insert(sig).second) {
                cands.push_back({delta, chg, std::move(clean), sig});
            }
        }

        sort(cands.begin(), cands.end(), [](const Cand& a, const Cand& b) {
            if (a.delta != b.delta) return a.delta < b.delta;
            return a.chg > b.chg;
        });
        if ((int)cands.size() > maxEmitCount) cands.resize(maxEmitCount);

        double dt = chrono::duration<double>(chrono::steady_clock::now() - t0).count();
        fprintf(stderr, "%s (L=%d, tr=%d, w=%d): best_delta=%+d (freed=%d, resynth=%d, chg=%d) emit=%zu | %.2fs\n",
                p.id.c_str(), orig_ops, trials, width, best_delta, best_f, best_new, best_chg, cands.size(), dt);
        fflush(stderr);

        for (const auto& c : cands) {
            cout << "V " << p.id << " " << orig_ops << " " << c.vals.size() << " " << c.delta << " " << c.chg;
            for (u64 v : c.vals) cout << " " << v;
            cout << "\n";
        }
        cout.flush();
    }
    return 0;
}
