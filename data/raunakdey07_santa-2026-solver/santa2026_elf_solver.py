"""Santa 2026 Elf Calculator solver (utility script).

A from-scratch solver for the Kaggle competition "Santa 2026 - The Elf Calculator".
It bundles a C++ backward beam-search solver (compiled at runtime with g++), an exact
referee that replays programs with the official rules, an exact search for tiny
puzzles, and helpers that merge several solver configurations into submission.csv.

Typical use::

    import santa2026_elf_solver as elf
    puzzles = elf.load_puzzles("/kaggle/input/santa-2026/puzzles.csv")
    best = elf.solve(puzzles, workdir="/kaggle/working")
    elf.write_submission(best, puzzles, "/kaggle/working/submission.csv")
"""
import csv
import json
import math
import os
import subprocess
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

__version__ = "1.0.0"

csv.field_size_limit(1 << 30)

CPP_SOURCE = r"""#include <bits/stdc++.h>
using namespace std;
typedef unsigned long long u64;
typedef __int128 i128;

struct Ins { char op; int a, b, d; };

struct HMap {
    vector<u64> keys; vector<int> vals; u64 mask = 0; size_t cnt = 0;
    void init(size_t cap) { size_t n = 16; while (n < cap * 2) n <<= 1; keys.assign(n, 0); vals.assign(n, -1); mask = n - 1; cnt = 0; }
    static inline u64 h(u64 x) { x ^= x >> 33; x *= 0xff51afd7ed558ccdULL; x ^= x >> 33; x *= 0xc4ceb9fe1a85ec53ULL; x ^= x >> 33; return x; }
    inline int get(u64 k) const { u64 i = h(k) & mask; while (keys[i]) { if (keys[i] == k) return vals[i]; i = (i + 1) & mask; } return -1; }

    inline bool put(u64 k, int v) { u64 i = h(k) & mask; while (keys[i]) { if (keys[i] == k) return false; i = (i + 1) & mask; } keys[i] = k; vals[i] = v; cnt++; return true; }
};

static size_t CAP = 0;
struct SeenMap {
    vector<u64> keys; vector<int> vals; vector<unsigned> st; unsigned gen = 1; u64 mask; size_t cnt = 0;
    SeenMap() { size_t n = 1 << 23; keys.resize(n); vals.resize(n); st.assign(n, 0); mask = n - 1; }
    void clear() { gen++; cnt = 0; }

    inline int *slot(u64 k) { u64 i = HMap::h(k) & mask; while (st[i] == gen) { if (keys[i] == k) return &vals[i]; i = (i + 1) & mask; }
        if (cnt * 2 > keys.size() || (CAP && cnt > CAP)) return nullptr; st[i] = gen; keys[i] = k; vals[i] = INT_MAX; cnt++; return &vals[i]; }
};
static SeenMap SEEN;

struct Params {
    int beam = 200;
    int K = 20;
    int mode = 0;
    bool keep = true;
    int maxLevels = 300;
    int keepMax = 48;
    int t3 = 1;
    int order = 0;
    int vmoves = 1;
    int vmin = 30;
    int useSc2 = 1;
    int evict = 0;
    int uvwK = 0;
    int ddK = 4;
    int retain = 1;
    int reserveFree = 0;
    int lru = 0;
    int seed = 0;
    int rebuildD2 = 1;
    int obeam = 20;
};

struct Puzzle { string id; u64 limit; vector<u64> starts, targets; };

struct D1Rec { char op; int a, b; };
struct D2Rec { D1Rec d1; char op; int c; int side; };

struct Solver {
    Puzzle P; Params prm;
    u64 regv[48]; bool used[48]; long long lastUse[48] = {0}; long long tick = 0;
    vector<Ins> prog;

    vector<pair<u64,int>> S; HMap Sset;
    vector<u64> d1vals; vector<D1Rec> d1rec; HMap D1;
    vector<u64> d2vals; vector<D2Rec> d2rec; HMap D2;
    set<u64> produced;

    static inline bool apply(char op, u64 a, u64 b, u64 lim, u64 &r) {
        switch (op) {
            case '+': r = a + b; return r <= lim;
            case '-': if (a <= b) return false; r = a - b; return r <= lim;
            case '*': { i128 p = (i128)a * b; if (p > (i128)lim) return false; r = (u64)p; return true; }
            case '/': if (a % b) return false; r = a / b; return r >= 1 && r <= lim;
        }
        return false;
    }
    void emit(char op, int a, int b, int d) {
        u64 r; bool ok = apply(op, regv[a], regv[b], P.limit, r);
        if (!ok || !used[a] || !used[b]) { fprintf(stderr, "BUG emit %s %c %llu %llu\n", P.id.c_str(), op, regv[a], regv[b]); exit(1); }
        prog.push_back({op, a, b, d}); regv[d] = r; used[d] = true; produced.insert(r); tick++; lastUse[a] = lastUse[b] = tick; lastUse[d] = tick;
    }
    void rebuildS() {
        Sset.init(128);
        for (size_t i = 0; i < S.size(); i++) Sset.put(S[i].first, (int)i);
    }
    void buildD1() {
        d1vals.clear(); d1rec.clear(); D1.init(S.size() * S.size() * 4 + 64);
        const char ops[4] = {'+', '-', '*', '/'};
        for (size_t i = 0; i < S.size(); i++) for (size_t j = 0; j < S.size(); j++) for (char op : ops) {
            if ((op == '+' || op == '*') && j < i) continue;
            u64 r; if (!apply(op, S[i].first, S[j].first, P.limit, r)) continue;
            if (Sset.get(r) >= 0) continue;
            if (D1.put(r, (int)d1vals.size())) { d1vals.push_back(r); d1rec.push_back({op, S[i].second, S[j].second}); }
        }
        d1sorted.clear(); for (size_t k = 0; k < d1vals.size(); k++) if (d1vals[k] >= (u64)prm.vmin) d1sorted.push_back(k);
        sort(d1sorted.begin(), d1sorted.end(), [&](int a, int b) { return d1vals[a] < d1vals[b]; });
    }
    void buildD2() {
        size_t est = d1vals.size() * S.size() * 5 + 64;
        if (est > 6000000) est = 6000000;
        D2.init(est); d2vals.clear(); d2rec.clear();
        const char ops[4] = {'+', '-', '*', '/'};
        for (size_t k = 0; k < d1vals.size(); k++) {
            u64 x = d1vals[k];
            for (auto &c : S) for (char op : ops) for (int side = 0; side < 2; side++) {
                if (side == 1 && (op == '+' || op == '*')) continue;
                u64 r; bool ok = side == 0 ? apply(op, x, c.first, P.limit, r) : apply(op, c.first, x, P.limit, r);
                if (!ok) continue;
                if (Sset.get(r) >= 0 || D1.get(r) >= 0) continue;
                if (D2.cnt * 2 + 2 > D2.keys.size()) return;
                if (D2.put(r, (int)d2vals.size())) { d2vals.push_back(r); d2rec.push_back({d1rec[k], op, c.second, side}); }
            }
        }
    }
    vector<pair<u64,int>> allVals;
    void buildAll() {
        allVals.clear();
        for (size_t i = 0; i < S.size(); i++) allVals.push_back({S[i].first, (int)i});
        for (size_t i = 0; i < d1vals.size(); i++) allVals.push_back({d1vals[i], (1 << 28) | (int)i});
        for (size_t i = 0; i < d2vals.size(); i++) allVals.push_back({d2vals[i], (2 << 28) | (int)i});
        sort(allVals.begin(), allVals.end());
    }
    struct UVW { int u, v, w; char sign; };
    inline int lk(u64 y, int &code) {
        int v = Sset.get(y); if (v >= 0) { code = v; return 0; }
        v = D1.get(y); if (v >= 0) { code = (1 << 28) | v; return 1; }
        v = D2.get(y); if (v >= 0) { code = (2 << 28) | v; return 2; }
        return -1;
    }

    int uvwCheck(u64 y, int budget, UVW &res) {
        int best = -1;
        for (auto &pu : allVals) {
            u64 U = pu.first; if (U < 2) continue;
            if ((i128)U * U > (i128)y + (i128)U) break;
            int codeU; int cu = lk(U, codeU); if (cu < 0 || cu + 2 > budget) continue;
            u64 V = y / U, W = y - U * V; int cv, codeV;
            cv = lk(V, codeV);
            if (cv >= 0) {
                if (W == 0) { int c = cu + cv + 1; if (c <= budget) { budget = c - 1; best = c; res = {codeU, codeV, -1, 0}; } }
                else { int codeW; int cw = lk(W, codeW); if (cw >= 0) { int c = cu + cv + cw + 2; if (c <= budget) { budget = c - 1; best = c; res = {codeU, codeV, codeW, '+'}; } } }
            }
            if (W && (i128)U * (V + 1) <= (i128)P.limit) {
                cv = lk(V + 1, codeV);
                if (cv >= 0) { u64 W2 = U * (V + 1) - y; int codeW; int cw = lk(W2, codeW);
                    if (cw >= 0) { int c = cu + cv + cw + 2; if (c <= budget) { budget = c - 1; best = c; res = {codeU, codeV, codeW, '-'}; } } }
            }
        }
        return best;
    }
    struct DD { int x, y; char op; int side; };
    inline int invc(u64 T, u64 c, u64 *X, char *op, char *side) {
        int n = 0; u64 L = P.limit;
        if (T > c) { X[n] = T - c; op[n] = '+'; side[n++] = 0; }
        if (T + c <= L) { X[n] = T + c; op[n] = '-'; side[n++] = 0; }
        if (c > T) { X[n] = c - T; op[n] = '-'; side[n++] = 1; }
        if (c >= 2 && T % c == 0) { X[n] = T / c; op[n] = '*'; side[n++] = 0; }
        if (c >= 2 && (i128)T * c <= (i128)L) { X[n] = T * c; op[n] = '/'; side[n++] = 0; }
        if (T >= 2 && c % T == 0 && c != T) { X[n] = c / T; op[n] = '/'; side[n++] = 1; }
        return n;
    }

    bool ddCheck(u64 T, DD &r) {
        u64 X[6]; char op[6], sd[6];
        for (size_t k = 0; k < d1vals.size(); k++) { int n = invc(T, d1vals[k], X, op, sd);
            for (int q = 0; q < n; q++) { int j = D1.get(X[q]); if (j >= 0) { r = {(int)k, j, op[q], sd[q]}; return true; } } }
        return false;
    }
    int emitVal(int code, int reg, vector<Ins> &out) {
        int kind = code >> 28, idx = code & ((1 << 28) - 1);
        if (kind == 0) return S[idx].second;
        if (kind == 1) { auto &d = d1rec[idx]; out.push_back({d.op, d.a, d.b, reg}); return reg; }
        auto &e = d2rec[idx]; auto &d = e.d1; out.push_back({d.op, d.a, d.b, reg});
        if (e.side == 0) out.push_back({e.op, reg, e.c, reg}); else out.push_back({e.op, e.c, reg, reg});
        return reg;
    }
    int freeRegCount() { int n = 0; for (int i = 0; i < 48; i++) n += !used[i]; return n; }
    int freeReg() { for (int i = 0; i < 48; i++) if (!used[i]) return i; return -1; }

    struct Node { u64 y; int parent; char type; int s1, s2; int f = 0; };
    int sc2 = -1; vector<int> d1sorted; deque<int> keptQ;

    vector<Node> nodes;

    int solveTarget(u64 T, int sc, vector<Ins> &out, int beam) {
        out.clear();
        if (Sset.get(T) >= 0) return 0;
        nodes.clear();
        int best = INT_MAX, bestNode = -1, bestTerm = -1, bestTermIdx = -1; UVW bestU{}; DD bestD{};
        auto termCost = [&](u64 y, int &kind, int &idx) -> int {
            int v = Sset.get(y); if (v >= 0) { kind = 0; idx = v; return 0; }
            v = D1.get(y); if (v >= 0) { kind = 1; idx = v; return 1; }
            v = D2.get(y); if (v >= 0) { kind = 2; idx = v; return 2; }
            return -1;
        };
        vector<vector<int>> levels(prm.maxLevels + 3);
        nodes.push_back({T, -1, 0, -1, -1, 0});
        { int kd, ix; int t = termCost(T, kd, ix); if (t >= 0) { best = t; bestNode = 0; bestTerm = kd; bestTermIdx = ix; } }
        levels[0].push_back(0);
        if (sc2 >= 0 && prm.ddK > 0 && best > 3) { DD d; if (ddCheck(T, d)) { best = 3; bestNode = 0; bestTerm = 4; bestD = d; } }
        if (sc2 >= 0 && prm.uvwK > 0 && best > 2) { UVW u; int cc = uvwCheck(T, best - 1, u); if (cc >= 0 && cc < best) { best = cc; bestNode = 0; bestTerm = 3; bestU = u; } }
        SEEN.clear(); *SEEN.slot(T) = 0;
        int nS = S.size();
        auto addChild = [&](u64 y, int par, char type, int s1, int s2, int cost, int f = 0) {
            if (cost >= best || cost > prm.maxLevels) return;
            { int *sl = SEEN.slot(y); if (!sl) return; if (*sl <= cost) return; *sl = cost; }
            int id = nodes.size(); nodes.push_back({y, par, type, s1, s2, f});
            int kd, ix; int t = termCost(y, kd, ix);
            if (t >= 0 && cost + t < best) { best = cost + t; bestNode = id; bestTerm = kd; bestTermIdx = ix; }
            levels[cost].push_back(id);
        };
        for (int c = 0; c <= prm.maxLevels; c++) {
            if (c >= best) break;
            auto &L = levels[c];
            if (L.empty()) continue;

            sort(L.begin(), L.end(), [&](int a, int b) { return nodes[a].y < nodes[b].y; });
            { size_t w = 0; for (size_t q = 0; q < L.size() && (int)w < beam; q++) if (w == 0 || nodes[L[q]].y != nodes[L[w-1]].y) L[w++] = L[q]; L.resize(w); }
            int rank = 0;
            for (int id : L) {
                u64 y = nodes[id].y;
                if (c > 0 && sc2 >= 0 && rank < prm.ddK && c + 3 < best) { DD d; if (ddCheck(y, d)) { best = c + 3; bestNode = id; bestTerm = 4; bestD = d; } }
                if (c > 0 && sc2 >= 0 && rank++ < prm.uvwK && c + 3 < best) { UVW u; int cc = uvwCheck(y, best - 1 - c, u); if (cc >= 0 && c + cc < best) { best = c + cc; bestNode = id; bestTerm = 3; bestU = u; } }
                if (prm.t3 && c + 2 < best) {

                    for (int i = 0; i < nS; i++) {
                        u64 v = S[i].first; u64 cand[6]; char ty[6]; int nc = 0;
                        if (y > v) { cand[nc] = y - v; ty[nc++] = 'S'; }
                        if (y + v <= P.limit) { cand[nc] = y + v; ty[nc++] = 'A'; }
                        if (v > y) { cand[nc] = v - y; ty[nc++] = 'R'; }
                        if (v >= 2 && y % v == 0) { cand[nc] = y / v; ty[nc++] = 'D'; }
                        if (v >= 2 && (i128)y * v <= (i128)P.limit) { cand[nc] = y * v; ty[nc++] = 'M'; }
                        if (y >= 2 && v % y == 0 && v / y >= 1 && v != y) { cand[nc] = v / y; ty[nc++] = 'V'; }
                        for (int q = 0; q < nc; q++) {
                            int kd, ix; int t = termCost(cand[q], kd, ix);
                            if (t >= 0 && c + 1 + t < best) {
                                int nid = nodes.size(); nodes.push_back({cand[q], id, ty[q], i, -1, 0});
                                best = c + 1 + t; bestNode = nid; bestTerm = kd; bestTermIdx = ix;
                            }
                        }
                    }
                }
                for (int i = 0; i < nS; i++) {
                    u64 v = S[i].first;
                    if (v >= 2 && v <= y) {
                        u64 r = y % v;
                        if (r == 0) addChild(y / v, id, 'D', i, -1, c + 1);
                        else {
                            int j = Sset.get(r);
                            if (j >= 0) addChild((y - r) / v, id, 'P', i, j, c + 2);
                            u64 q = v - r;
                            int k = Sset.get(q);
                            if (k >= 0 && y + q <= P.limit) addChild((y + q) / v, id, 'Q', i, k, c + 2);
                        }
                    }
                    if (sc2 >= 0 && v >= 2 && v <= y) {
                        u64 r = y % v;
                        if (r) {
                            int j = D1.get(r); if (j >= 0) addChild((y - r) / v, id, 'X', i, j, c + 3, 2);
                            u64 q = v - r; int k = D1.get(q);
                            if (k >= 0 && y + q <= P.limit) addChild((y + q) / v, id, 'Y', i, k, c + 3, 2);
                        }
                    }

                    if (v < y && v >= (y >> 20)) addChild(y - v, id, 'S', i, -1, c + 1);
                    if (v > y && v - y < y) addChild(v - y, id, 'R', i, -1, c + 1);
                }
                if (sc2 >= 0 && prm.vmoves && c + 2 < best) {
                    for (int k : d1sorted) {
                        u64 V = d1vals[k]; if (V > y) break;
                        u64 r = y % V;
                        if (r == 0) { addChild(y / V, id, 'Z', k, -1, c + 2, 1); continue; }
                        int j = Sset.get(r); if (j >= 0) addChild((y - r) / V, id, 'X', k, j, c + 3, 1);
                        u64 q = V - r; int j2 = Sset.get(q);
                        if (j2 >= 0 && y + q <= P.limit) addChild((y + q) / V, id, 'Y', k, j2, c + 3, 1);
                        if (prm.vmoves >= 2 && c + 4 < best) {
                            int j3 = D1.get(r); if (j3 >= 0) addChild((y - r) / V, id, 'X', k, j3, c + 4, 3);
                            int j4 = D1.get(q); if (j4 >= 0 && y + q <= P.limit) addChild((y + q) / V, id, 'Y', k, j4, c + 4, 3);
                        }
                    }
                }
            }
        }
        if (bestNode < 0) return -1;
        if (getenv("DBG")) { for (int x = bestNode; x != -1; x = nodes[x].parent) fprintf(stderr, "node %llu type %c s1 %d s2 %d\n", nodes[x].y, nodes[x].type, nodes[x].s1, nodes[x].s2); fprintf(stderr,"term %d best %d\n", bestTerm, best);}

        vector<int> path; for (int x = bestNode; x != -1; x = nodes[x].parent) path.push_back(x);

        int cur;
        if (bestTerm == 0) cur = S[bestTermIdx].second;
        else if (bestTerm == 1) { auto &d = d1rec[bestTermIdx]; out.push_back({d.op, d.a, d.b, sc}); cur = sc; }
        else if (bestTerm == 4) {
            auto &dx = d1rec[bestD.x]; auto &dy = d1rec[bestD.y];
            out.push_back({dy.op, dy.a, dy.b, sc}); out.push_back({dx.op, dx.a, dx.b, sc2});
            if (bestD.side == 0) out.push_back({bestD.op, sc, sc2, sc}); else out.push_back({bestD.op, sc2, sc, sc});
            cur = sc;
        }
        else if (bestTerm == 3) {
            int ru = emitVal(bestU.u, sc, out); int rv = emitVal(bestU.v, sc2, out);
            out.push_back({'*', ru, rv, sc});
            if (bestU.w >= 0) { int rw = emitVal(bestU.w, sc2, out); out.push_back({bestU.sign, sc, rw, sc}); }
            cur = sc;
        }
        else if (bestTerm == 2) { auto &e = d2rec[bestTermIdx]; auto &d = e.d1; out.push_back({d.op, d.a, d.b, sc});
               if (e.side == 0) out.push_back({e.op, sc, e.c, sc}); else out.push_back({e.op, e.c, sc, sc}); cur = sc; }
        for (size_t k = 0; k + 1 < path.size(); k++) {
            Node &n = nodes[path[k]];
            switch (n.type) {
                case 'D': out.push_back({'*', cur, S[n.s1].second, sc}); break;
                case 'P': out.push_back({'*', cur, S[n.s1].second, sc}); out.push_back({'+', sc, S[n.s2].second, sc}); break;
                case 'Q': out.push_back({'*', cur, S[n.s1].second, sc}); out.push_back({'-', sc, S[n.s2].second, sc}); break;
                case 'S': out.push_back({'+', cur, S[n.s1].second, sc}); break;
                case 'R': out.push_back({'-', S[n.s1].second, cur, sc}); break;
                case 'A': out.push_back({'-', cur, S[n.s1].second, sc}); break;
                case 'M': out.push_back({'/', cur, S[n.s1].second, sc}); break;
                case 'V': out.push_back({'/', S[n.s1].second, cur, sc}); break;
                case 'X': case 'Y': case 'Z': {
                    int vreg;
                    if (n.f & 1) { auto &d = d1rec[n.s1]; out.push_back({d.op, d.a, d.b, sc2}); vreg = sc2; } else vreg = S[n.s1].second;
                    out.push_back({'*', cur, vreg, sc});
                    if (n.type != 'Z') {
                        int rreg;
                        if (n.f & 2) { auto &d = d1rec[n.s2]; out.push_back({d.op, d.a, d.b, sc2}); rreg = sc2; } else rreg = S[n.s2].second;
                        out.push_back({n.type == 'X' ? '+' : '-', sc, rreg, sc});
                    }
                    break; }
            }
            cur = sc;
        }
        if (cur != sc) {
            fprintf(stderr, "weird\n");
        }
        return (int)out.size();
    }

    bool addToolkit(u64 v, int beam) {
        if (Sset.get(v) >= 0) return true;
        int sc = freeReg(); if (sc < 0) return false;
        vector<Ins> ins; int c = solveTarget(v, sc, ins, beam); if (c < 0) return false;
        for (auto &x : ins) emit(x.op, x.a, x.b, x.d);
        S.push_back({v, sc}); Sset.put(v, (int)S.size() - 1);
        return true;
    }

    vector<u64> toolkitValues() {
        vector<u64> tk;
        int K = prm.K;
        if (prm.mode == 0) { for (int i = 1; i <= K; i++) tk.push_back(i); }
        else if (prm.mode == 1) {
            int ks = K * 2 / 3; for (int i = 1; i <= ks; i++) tk.push_back(i);
            double m = ks * 2 + 1; for (int i = ks; i < K; i++) { m *= 1.6; tk.push_back((u64)m); }
        } else if (prm.mode == 2) {
            for (int i = 1; (int)tk.size() < K; i++) tk.push_back(i * 2 - 1);
        }
        else if (prm.mode == 3) {
            double KS = getenv("KS") ? atof(getenv("KS")) : 20, KM = getenv("KM") ? atof(getenv("KM")) : 10;
            double M0 = getenv("M0") ? atof(getenv("M0")) : 41, MR = getenv("MR") ? atof(getenv("MR")) : 1.6;
            for (int i = 1; i <= KS; i++) tk.push_back(i);
            double m = M0; for (int i = 0; i < KM; i++) { tk.push_back((u64)m); m *= MR; }
        }
        vector<u64> res; for (u64 x : tk) if (x <= P.limit) res.push_back(x);
        return res;
    }

    int run(const Puzzle &pz, const Params &pr) {
        P = pz; prm = pr; prog.clear(); produced.clear(); S.clear();
        memset(used, 0, sizeof used);
        for (size_t i = 0; i < P.starts.size(); i++) { regv[i] = P.starts[i]; used[i] = true; produced.insert(P.starts[i]);
            bool dup = false; for (auto &p : S) if (p.first == P.starts[i]) dup = true; if (!dup) S.push_back({P.starts[i], (int)i}); }
        rebuildS(); buildD1(); D2.init(16);
        vector<u64> T; for (u64 t : P.targets) if (!produced.count(t)) T.push_back(t);
        sort(T.begin(), T.end()); T.erase(unique(T.begin(), T.end()), T.end());

        int maxTk = 48 - (int)P.starts.size() - 1;
        vector<u64> tk = toolkitValues();
        int added = 0;
        for (u64 v : tk) { if (added >= maxTk) break; if (Sset.get(v) >= 0) continue; if (!addToolkit(v, 50)) break; added++; buildD1(); }

        {
            int NB = getenv("NB") ? atoi(getenv("NB")) : 0;
            vector<double> bb; { string bs = getenv("BIGB") ? getenv("BIGB") : "18,28"; stringstream ss(bs); string tok; while (getline(ss, tok, ',')) bb.push_back(atof(tok.c_str())); }
            mt19937_64 rg(prm.seed * 1000003ULL + std::hash<string>()(P.id));
            for (int q = 0; q < NB && freeRegCount() > 3 && (int)S.size() < 46; q++) {
                double want = bb[q % bb.size()];
                vector<pair<double,u64>> cand;
                for (auto &x : S) for (auto &y : S) { if (x.first < 3 || y.first < 3 || x.first > y.first) continue; i128 p = (i128)x.first * y.first; if (p > (i128)P.limit) continue;
                    double d = fabs(log2((double)p) - want); if (d < 2.5 && Sset.get((u64)p) < 0) cand.push_back({d + (rg() % 1000) / 400.0, (u64)p}); }
                if (cand.empty()) continue;
                sort(cand.begin(), cand.end());
                if (!addToolkit(cand[0].second, 20)) break; buildD1();
            }
        }
        buildD1(); buildD2(); buildAll();

        vector<Ins> ins;
        vector<char> fixedReg(48, 0); for (auto &p : S) fixedReg[p.second] = 1;
        deque<int> fifo;
        auto nFree = [&]() { int n = 0; for (int i = 0; i < 48; i++) n += !used[i]; return n; };
        auto evictOne = [&]() -> bool {
            if (prm.lru) {
                int br = -1; for (int r : fifo) if (used[r] && !fixedReg[r] && (br < 0 || lastUse[r] < lastUse[br])) br = r;
                if (br >= 0) { fifo.erase(find(fifo.begin(), fifo.end(), br)); fifo.push_front(br); }
            }
            while (!fifo.empty()) { int r = fifo.front(); fifo.pop_front(); if (!used[r] || fixedReg[r]) continue;
                for (size_t q = 0; q < S.size(); q++) if (S[q].second == r) { S.erase(S.begin() + q); break; }
                used[r] = false; return true; }
            return false; };
        vector<u64> rem = T;
        if (prm.order == 2) reverse(rem.begin(), rem.end());
        if (prm.order == 3) { mt19937_64 rg(prm.seed + 7); shuffle(rem.begin(), rem.end(), rg); }
        while (!rem.empty()) {
            u64 t = rem.front(); rem.erase(rem.begin());
            if (produced.count(t)) continue;
            bool changed = false;
            while (nFree() < 2 + prm.reserveFree) { if (!evictOne()) break; changed = true; }
            if (changed) { rebuildS(); buildD1(); if (prm.rebuildD2) buildD2(); }
            int sc = freeReg(); if (sc < 0) { fprintf(stderr, "no scratch\n"); exit(1); }
            used[sc] = true; sc2 = freeReg(); used[sc] = false;
            if (!prm.useSc2) sc2 = -1;
            int c = solveTarget(t, sc, ins, prm.beam);
            if (c < 0) { fprintf(stderr, "FAIL %s %llu\n", P.id.c_str(), t); return -1; }

            int phys[2] = {sc, sc2}; vector<int> written;
            used[sc] = true; if (sc2 >= 0) used[sc2] = true;
            for (auto &x : ins) {
                auto mp = [&](int r) { if (r == sc) return phys[0]; if (r == sc2 && sc2 >= 0) return phys[1]; return r; };
                int a2 = mp(x.a), b2 = mp(x.b); int L = (x.d == sc) ? 0 : 1;
                int dst = phys[L];
                if (prm.retain) {
                    bool curWritten = find(written.begin(), written.end(), phys[L]) != written.end();
                    if (curWritten) { int f = freeReg(); if (f >= 0) dst = f; }
                }
                emit(x.op, a2, b2, dst); phys[L] = dst;
                if (find(written.begin(), written.end(), dst) == written.end()) written.push_back(dst);
            }
            if (!prm.retain) {
                for (int r : written) if (regv[r] != t) used[r] = false;
            }

            if (find(written.begin(), written.end(), sc) == written.end()) used[sc] = false;
            if (sc2 >= 0 && find(written.begin(), written.end(), sc2) == written.end()) used[sc2] = false;

            for (int r : written) {
                if (!used[r]) continue;
                bool dup = Sset.get(regv[r]) >= 0;
                if (dup) { used[r] = false; continue; }
                S.push_back({regv[r], r}); Sset.put(regv[r], (int)S.size() - 1); fifo.push_back(r);
            }
            rebuildS(); buildD1(); if (prm.rebuildD2) buildD2();
        }
        return prog.size();
    }
};

static string progJson(const vector<Ins> &p) {
    string s = "["; char buf[64];
    for (size_t i = 0; i < p.size(); i++) { snprintf(buf, sizeof buf, "%s[\"%c\",%d,%d,%d]", i ? "," : "", p[i].op, p[i].a, p[i].b, p[i].d); s += buf; }
    return s + "]";
}

int main(int argc, char **argv) {

    if (argc < 3) return 1;
    if (getenv("CAP")) CAP = atol(getenv("CAP"));
    Params pr; if (argc > 3) pr.beam = atoi(argv[3]); if (argc > 4) pr.K = atoi(argv[4]); if (argc > 5) pr.mode = atoi(argv[5]); if (argc > 6) pr.keep = atoi(argv[6]); if (getenv("T3")) pr.t3 = atoi(getenv("T3")); if (getenv("EVICT")) pr.evict = atoi(getenv("EVICT")); if (getenv("SEED")) pr.seed = atoi(getenv("SEED")); if (getenv("LRU")) pr.lru = atoi(getenv("LRU")); if (getenv("RES")) pr.reserveFree = atoi(getenv("RES")); if (getenv("DDK")) pr.ddK = atoi(getenv("DDK")); if (getenv("RETAIN")) pr.retain = atoi(getenv("RETAIN")); if (getenv("RD2")) pr.rebuildD2 = atoi(getenv("RD2")); if (getenv("UVW")) pr.uvwK = atoi(getenv("UVW")); if (getenv("VM")) pr.vmoves = atoi(getenv("VM")); if (getenv("VMIN")) pr.vmin = atoi(getenv("VMIN")); if (getenv("SC2")) pr.useSc2 = atoi(getenv("SC2")); if (getenv("ORDER")) pr.order = atoi(getenv("ORDER")); if (getenv("OBEAM")) pr.obeam = atoi(getenv("OBEAM"));
    int from = argc > 7 ? atoi(argv[7]) : 0, to = argc > 8 ? atoi(argv[8]) : 1 << 30;
    ifstream in(argv[1]); string line; vector<Puzzle> pzs;
    while (getline(in, line)) { istringstream ss(line); Puzzle p; int n, m; ss >> p.id >> p.limit >> n; p.starts.resize(n); for (auto &x : p.starts) ss >> x; ss >> m; p.targets.resize(m); for (auto &x : p.targets) ss >> x; pzs.push_back(p); }
    FILE *out = fopen(argv[2], "w"); long long tot = 0;
    for (int i = max(0, from); i < (int)pzs.size() && i < to; i++) {
        Solver sv; int c = sv.run(pzs[i], pr);
        tot += c; fprintf(out, "%s %d %s\n", pzs[i].id.c_str(), c, progJson(sv.prog).c_str()); fflush(out);
    }
    fprintf(stderr, "total %lld\n", tot);
}
"""

DEFAULT_CONFIGS = {
    "A": (dict(LRU=1, RETAIN=1, VM=1, KS=6, KM=0), 100),
    "B": (dict(LRU=1, RETAIN=1, VM=1, KS=8, KM=4, M0=64, MR=1.6), 150),
    "C": (dict(LRU=1, RETAIN=1, VM=2, KS=5, KM=0), 200),
}

FAST_CONFIGS = {
    "A": (dict(LRU=1, RETAIN=1, VM=1, KS=6, KM=0), 100),
}


def load_puzzles(path):
    """Read puzzles.csv into {id: {starts, targets, limit, registers}}."""
    puzzles = {}
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            puzzles[r["id"]] = {
                "starts": json.loads(r["starting_values"]),
                "targets": json.loads(r["targets"]),
                "limit": int(r["value_limit"]),
                "registers": int(r["registers"]),
            }
    return puzzles


def check_program(program, puzzle):
    """Replay a program with the official rules. Returns None if valid, else an error string."""
    if not isinstance(program, list) or len(program) > 4096:
        return "bad length"
    nreg = puzzle["registers"]
    regs = [None] * nreg
    for i, v in enumerate(puzzle["starts"]):
        regs[i] = v
    need = set(puzzle["targets"]) - set(puzzle["starts"])
    limit = puzzle["limit"]
    for k, ins in enumerate(program):
        if not (isinstance(ins, list) and len(ins) == 4):
            return f"bad instruction {k}"
        op, a, b, d = ins
        if op not in ("+", "-", "*", "/"):
            return f"bad op {k}"
        if any(type(x) is not int or not 0 <= x < nreg for x in (a, b, d)):
            return f"bad register {k}"
        va, vb = regs[a], regs[b]
        if va is None or vb is None:
            return f"undefined source {k}"
        if op == "+":
            r = va + vb
        elif op == "-":
            r = va - vb
        elif op == "*":
            r = va * vb
        else:
            if va % vb:
                return f"inexact division {k}"
            r = va // vb
        if r < 1 or r > limit:
            return f"value out of range {k}"
        regs[d] = r
        need.discard(r)
    return None if not need else f"{len(need)} targets missing"


def score_submission(path, puzzles):
    """Return (total_instructions, n_invalid, has_every_id) for a submission CSV."""
    total, bad, seen = 0, 0, set()
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            prog = json.loads(row["program"])
            seen.add(row["id"])
            if check_program(prog, puzzles[row["id"]]) is not None:
                bad += 1
            total += len(prog)
    return total, bad, seen == set(puzzles)


def build(workdir="."):
    """Write the C++ source to workdir and compile it. Returns the binary path."""
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    src = workdir / "elf_solver.cpp"
    exe = workdir / "elf_solver"
    src.write_text(CPP_SOURCE)
    res = subprocess.run(["g++", "-O2", "-march=native", "-std=c++17", "-o", str(exe), str(src)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(res.stderr[-4000:])
    return exe


def write_input(puzzles, path):
    """Write the solver's plain-text input: id limit n starts... m targets..."""
    with open(path, "w") as f:
        for pid in sorted(puzzles):
            p = puzzles[pid]
            f.write(" ".join(map(str, [pid, p["limit"], len(p["starts"]), *p["starts"], len(p["targets"]), *p["targets"]])) + "\n")
    return path


def run_config(exe, input_txt, n_puzzles, name, env_vars, beam, workdir=".", n_proc=None, verbose=True):
    """Run one solver configuration over all puzzles in parallel. Returns {id: program}."""
    t0 = time.time()
    workdir = Path(workdir)
    n_proc = n_proc or max(1, os.cpu_count() or 1)
    chunk = math.ceil(n_puzzles / n_proc)
    jobs = []
    for i in range(n_proc):
        lo, hi = i * chunk, min(n_puzzles, (i + 1) * chunk)
        if lo >= hi:
            continue
        out = workdir / f"{name}.part{i}.txt"
        env = dict(os.environ, **{k: str(v) for k, v in env_vars.items()})
        jobs.append(([str(exe), str(input_txt), str(out), str(beam), "0", "3", "1", str(lo), str(hi)], env, out))

    def work(job):
        cmd, env, out = job
        subprocess.run(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        return out

    with ThreadPoolExecutor(len(jobs)) as ex:
        outs = list(ex.map(work, jobs))
    progs = {}
    for out in outs:
        if not Path(out).exists():
            continue
        for line in open(out):
            pid, _, js = line.split(" ", 2)
            progs[pid] = json.loads(js)
    if verbose:
        print(f"{name}: {len(progs)} programs, {sum(map(len, progs.values())):,} instructions, {time.time() - t0:.0f}s")
    return progs


def exact_tiny(puzzle, max_depth=12):
    """Shortest program for a puzzle with value_limit <= 62, via iterative deepening over value bitmasks."""
    limit = puzzle["limit"]
    tmask = sum(1 << t for t in set(puzzle["targets"]))
    m0 = sum(1 << v for v in puzzle["starts"])

    def successors(m):
        vals = [v for v in range(1, limit + 1) if m >> v & 1]
        res = {}
        for a in vals:
            for b in vals:
                for op, c in (("+", a + b), ("-", a - b), ("*", a * b), ("/", a // b if a % b == 0 else 0)):
                    if 1 <= c <= limit and not (m >> c & 1) and c not in res:
                        res[c] = (op, a, b)
        return res

    def dfs(m, depth, path, seen):
        need = bin(tmask & ~m).count("1")
        if need == 0:
            return path
        if need > depth or seen.get(m, -1) >= depth:
            return None
        seen[m] = depth
        for c, (op, a, b) in successors(m).items():
            if need == depth and not (tmask >> c & 1):
                continue
            r = dfs(m | (1 << c), depth - 1, path + [(op, a, b, c)], seen)
            if r is not None:
                return r
        return None

    path = None
    for depth in range(max_depth + 1):
        path = dfs(m0, depth, [], {})
        if path is not None:
            break
    if path is None:
        return None
    reg = {}
    for i, v in enumerate(puzzle["starts"]):
        reg.setdefault(v, i)
    nxt, prog = len(puzzle["starts"]), []
    for op, a, b, c in path:
        reg[c] = nxt
        prog.append([op, reg[a], reg[b], nxt])
        nxt += 1
    return prog


def solve_tiny(puzzles, max_limit=62):
    """Exact programs for every puzzle whose value_limit is at most max_limit."""
    out = {}
    for pid, p in puzzles.items():
        if p["limit"] <= max_limit:
            prog = exact_tiny(p)
            if prog is not None:
                out[pid] = prog
    return out


def merge(puzzles, *sources):
    """Keep the shortest referee-valid program per puzzle. Returns ({id: program}, {id: source_name})."""
    best, origin = {}, {}
    for name, progs in sources:
        for pid, prog in progs.items():
            if pid in best and len(prog) >= len(best[pid]):
                continue
            if check_program(prog, puzzles[pid]) is None:
                best[pid], origin[pid] = prog, name
    return best, origin


def load_programs(path):
    """Read an existing submission CSV into {id: program}, e.g. to merge with earlier runs."""
    with open(path, newline="", encoding="utf-8") as f:
        return {r["id"]: json.loads(r["program"]) for r in csv.DictReader(f)}


def write_submission(best, puzzles, path):
    """Write submission.csv (id, program) with proper CSV escaping."""
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "program"])
        for pid in sorted(puzzles):
            w.writerow([pid, json.dumps(best[pid], separators=(",", ":"))])
    return path


def solve(puzzles, workdir=".", configs=None, extra_sources=(), n_proc=None, verbose=True):
    """Full pipeline: compile, run every configuration, add exact tiny solutions, merge. Returns {id: program}."""
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    configs = configs or DEFAULT_CONFIGS
    exe = build(workdir)
    input_txt = write_input(puzzles, workdir / "puzzles.txt")
    sources = []
    for name, (env_vars, beam) in configs.items():
        sources.append((name, run_config(exe, input_txt, len(puzzles), name, env_vars, beam, workdir, n_proc, verbose)))
    sources.append(("tiny", solve_tiny(puzzles)))
    sources.extend(extra_sources)
    best, origin = merge(puzzles, *sources)
    missing = [pid for pid in puzzles if pid not in best]
    if missing:
        raise RuntimeError(f"no valid program for {len(missing)} puzzles, e.g. {missing[:3]}")
    if verbose:
        print(f"merged: {sum(map(len, best.values())):,} instructions; winners {dict(Counter(origin.values()))}")
    return best


if __name__ == "__main__":
    import sys
    pz = load_puzzles(sys.argv[1] if len(sys.argv) > 1 else "puzzles.csv")
    out = sys.argv[2] if len(sys.argv) > 2 else "submission.csv"
    best = solve(pz, workdir=Path(out).parent if Path(out).parent != Path("") else ".")
    write_submission(best, pz, out)
    print(score_submission(out, pz))
