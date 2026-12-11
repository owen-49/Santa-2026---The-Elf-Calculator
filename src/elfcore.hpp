// elfcore.hpp - core types, CSV/JSON parsing, simulation, scheduling for
// Santa 2026 - The Elf Calculator.  Original implementation.
#pragma once
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <cstdlib>
#include <string>
#include <vector>
#include <unordered_map>
#include <unordered_set>
#include <optional>
#include <algorithm>
#include <random>
#include <chrono>

using u64 = uint64_t;
using u128 = __uint128_t;
using i128 = __int128_t;

struct Ins { char op; uint8_t a, b, d; };

struct Puzzle {
    std::string id;
    std::vector<u64> starts, targets;
    u64 limit = 0;
    std::unordered_set<u64> tset;
};

static inline bool opApply(char op, u64 a, u64 b, u64 lim, u64& r) {
    switch (op) {
        case '+': { u64 s = a + b; if (s < a || s > lim) return false; r = s; return true; }
        case '-': { if (a <= b) return false; r = a - b; return true; }
        case '*': { u128 p = (u128)a * b; if (p > (u128)lim) return false; r = (u64)p; return true; }
        case '/': { if (b == 0 || a % b) return false; r = a / b; return r >= 1 && r <= lim; }
    }
    return false;
}

// ---------- parsing helpers ----------
static inline std::vector<u64> parseU64Array(const std::string& s) {
    std::vector<u64> v;
    size_t i = 0;
    while (i < s.size() && s[i] != '[') i++;
    if (i == s.size()) return v;
    i++;
    while (i < s.size()) {
        while (i < s.size() && !(s[i] >= '0' && s[i] <= '9')) {
            if (s[i] == ']') return v;
            i++;
        }
        u64 x = 0; bool any = false;
        while (i < s.size() && s[i] >= '0' && s[i] <= '9') { x = x * 10 + (u64)(s[i] - '0'); i++; any = true; }
        if (any) v.push_back(x);
    }
    return v;
}

// Split one CSV line respecting double quotes (quotes are escaped by doubling).
static inline std::vector<std::string> splitCSV(const std::string& line) {
    std::vector<std::string> cells;
    std::string cur;
    bool q = false;
    for (size_t i = 0; i < line.size(); i++) {
        char c = line[i];
        if (q) {
            if (c == '"') {
                if (i + 1 < line.size() && line[i + 1] == '"') { cur += '"'; i++; }
                else q = false;
            } else cur += c;
        } else {
            if (c == '"') q = true;
            else if (c == ',') { cells.push_back(cur); cur.clear(); }
            else if (c != '\r') cur += c;
        }
    }
    cells.push_back(cur);
    return cells;
}

// Parse a program cell: [["+",0,1,2],["-",...]]  (spaces allowed)
static inline bool parseProgram(const std::string& s, std::vector<Ins>& out) {
    out.clear();
    size_t i = 0;
    auto skip = [&](char c) { while (i < s.size() && (s[i] == ' ' || s[i] == '\t' || s[i] == '\n')) i++; };
    skip(0);
    if (i >= s.size() || s[i] != '[') return false;
    i++;
    while (true) {
        skip(0);
        if (i < s.size() && s[i] == ']') { i++; break; }
        if (i >= s.size() || s[i] != '[') return false;
        i++;
        skip(0);
        if (i >= s.size() || s[i] != '"') return false;
        i++;
        char op = s[i];
        if (op != '+' && op != '-' && op != '*' && op != '/') return false;
        i++;
        skip(0);
        if (i >= s.size() || s[i] != '"') return false;
        i++;
        int vals[3] = {0,0,0};
        for (int k = 0; k < 3; k++) {
            skip(0);
            if (i >= s.size() || s[i] != ',') return false;
            i++;
            skip(0);
            bool any = false;
            while (i < s.size() && s[i] >= '0' && s[i] <= '9') { vals[k] = vals[k]*10 + (s[i]-'0'); i++; any = true; }
            if (!any) return false;
        }
        skip(0);
        if (i >= s.size() || s[i] != ']') return false;
        i++;
        if (vals[0] > 47 || vals[1] > 47 || vals[2] > 47) return false;
        out.push_back({op, (uint8_t)vals[0], (uint8_t)vals[1], (uint8_t)vals[2]});
        skip(0);
        if (i < s.size() && s[i] == ',') { i++; continue; }
        skip(0);
        if (i < s.size() && s[i] == ']') { i++; break; }
        return false;
    }
    return true;
}

// ---------- puzzle loading ----------
static inline bool loadPuzzles(const std::string& path, std::vector<Puzzle>& out) {
    FILE* f = fopen(path.c_str(), "rb");
    if (!f) return false;
    std::string data;
    char buf[1 << 16];
    size_t n;
    while ((n = fread(buf, 1, sizeof buf, f)) > 0) data.append(buf, n);
    fclose(f);
    out.clear();
    size_t pos = 0;
    bool header = true;
    while (pos <= data.size()) {
        size_t e = data.find('\n', pos);
        if (e == std::string::npos) e = data.size();
        std::string line = data.substr(pos, e - pos);
        pos = e + 1;
        if (header) { header = false; continue; }
        if (line.size() < 5) break;
        auto cells = splitCSV(line);
        if (cells.size() < 4) continue;
        Puzzle p;
        p.id = cells[0];
        p.starts = parseU64Array(cells[1]);
        p.targets = parseU64Array(cells[2]);
        p.limit = strtoull(cells[3].c_str(), nullptr, 10);
        for (u64 t : p.targets) p.tset.insert(t);
        out.push_back(std::move(p));
        if (pos >= data.size()) break;
    }
    return true;
}

// ---------- simulation / verification ----------
struct Node { u64 v; char op; int a, b; long long pos; };  // op 'S' = start value, a/b = node indices

struct SimResult {
    bool ok = false;
    std::string err;
    std::vector<Node> nodes;      // value DAG (starts first, then instructions)
    int nInstr = 0;
    int covered = 0;
};

static inline SimResult simulateProgram(const Puzzle& p, const std::vector<Ins>& prog) {
    SimResult res;
    u64 regs[48];
    bool def[48] = {false};
    int regNode[48];
    for (int i = 0; i < 48; i++) { regs[i] = 0; regNode[i] = -1; }
    std::unordered_map<u64, int> valNode;
    std::unordered_set<u64> covered;
    for (size_t i = 0; i < p.starts.size(); i++) {
        if (i >= 48) { res.err = "too many starts"; return res; }
        regs[i] = p.starts[i]; def[i] = true;
        auto it = valNode.find(p.starts[i]);
        if (it == valNode.end()) {
            int idx = (int)res.nodes.size();
            res.nodes.push_back({p.starts[i], 'S', -1, -1, (long long)i});
            valNode[p.starts[i]] = idx;
            regNode[i] = idx;
        } else regNode[i] = it->second;
        if (p.tset.count(p.starts[i])) covered.insert(p.starts[i]);
    }
    if (covered.size() == p.tset.size()) { res.ok = true; res.covered = (int)covered.size(); res.nInstr = 0; return res; }
    for (size_t k = 0; k < prog.size(); k++) {
        const Ins& in = prog[k];
        if (in.a >= 48 || in.b >= 48 || in.d >= 48) { res.err = "reg range"; return res; }
        if (!def[in.a] || !def[in.b]) { res.err = "undef src"; return res; }
        u64 r;
        if (!opApply(in.op, regs[in.a], regs[in.b], p.limit, r)) { res.err = "illegal op"; return res; }
        regs[in.d] = r; def[in.d] = true;
        auto it = valNode.find(r);
        if (it == valNode.end()) {
            int idx = (int)res.nodes.size();
            res.nodes.push_back({r, in.op, regNode[in.a], regNode[in.b], 100 + (long long)k});
            valNode[r] = idx;
            regNode[in.d] = idx;
        } else {
            regNode[in.d] = it->second;  // duplicate value; instruction wasted but legal
        }
        if (p.tset.count(r)) covered.insert(r);
    }
    if (covered.size() != p.tset.size()) { res.err = "missing targets"; return res; }
    res.ok = true;
    res.covered = (int)covered.size();
    res.nInstr = (int)prog.size();
    return res;
}

// ---------- register scheduling from a value DAG ----------
// Produces a legal register program for the DAG, or nullopt if it cannot be
// scheduled into 48 registers within the attempt budget.
static inline std::optional<std::vector<Ins>> scheduleDag(const Puzzle& p, const std::vector<Node>& nodesIn,
                                                         std::mt19937_64& rng, int tries) {
    int n = (int)nodesIn.size();
    int s = (int)p.starts.size();
    int totalNonStart = 0;
    std::vector<int> targetNodes;
    for (int i = 0; i < n; i++) {
        if (nodesIn[i].op != 'S') totalNonStart++;
        if (p.tset.count(nodesIn[i].v)) targetNodes.push_back(i);
    }
    // hard invariant: every node must be algebraically consistent, otherwise
    // the DAG was corrupted by the search and must never be scheduled
    for (int i = 0; i < n; i++) {
        if (nodesIn[i].op == 'S') continue;
        if (nodesIn[i].a < 0 || nodesIn[i].b < 0 || nodesIn[i].a >= n || nodesIn[i].b >= n) return std::nullopt;
        u64 chk;
        if (!opApply(nodesIn[i].op, nodesIn[nodesIn[i].a].v, nodesIn[nodesIn[i].b].v, p.limit, chk) || chk != nodesIn[i].v)
            return std::nullopt;
    }
    if (getenv("ELFSCHED_DBG")) {
        for (int i = 0; i < n; i++) {
            if (nodesIn[i].op == 'S') continue;
            u64 r;
            if (nodesIn[i].a < 0 || nodesIn[i].b < 0 || nodesIn[i].a >= n || nodesIn[i].b >= n) {
                fprintf(stderr, "  dag bad index node %d a=%d b=%d\n", i, nodesIn[i].a, nodesIn[i].b); continue;
            }
            if (!opApply(nodesIn[i].op, nodesIn[nodesIn[i].a].v, nodesIn[nodesIn[i].b].v, p.limit, r) || r != nodesIn[i].v) {
                fprintf(stderr, "  dag mismatch node %d op=%c a=%llu b=%llu claimed=%llu real_ok=%d\n", i, nodesIn[i].op,
                        (unsigned long long)nodesIn[nodesIn[i].a].v, (unsigned long long)nodesIn[nodesIn[i].b].v,
                        (unsigned long long)nodesIn[i].v,
                        (int)(opApply(nodesIn[i].op, nodesIn[nodesIn[i].a].v, nodesIn[nodesIn[i].b].v, p.limit, r) && r == nodesIn[i].v));
            }
        }
    }
    // consumer lists and in-degrees
    std::vector<std::vector<int>> cons(n);
    std::vector<int> indeg(n, 0);
    for (int i = 0; i < n; i++) {
        if (nodesIn[i].op == 'S') continue;
        int a = nodesIn[i].a, b = nodesIn[i].b;
        cons[a].push_back(i);
        indeg[i] = 1;
        if (b != a) { cons[b].push_back(i); indeg[i] = 2; }
    }
    for (int attempt = 0; attempt < tries; attempt++) {
        std::vector<int> order;
        order.reserve(n);
        {
            using QE = std::pair<long long,int>;
            std::priority_queue<QE, std::vector<QE>, std::greater<QE>> pq;
            long long jit = (attempt == 0 ? 0 : 1);
            for (int i = 0; i < n; i++) if (indeg[i] == 0) {
                long long key = nodesIn[i].pos * 4096;
                if (attempt > 0) key += (long long)(rng() % (jit * 4096 + 1));
                pq.push({key, i});
            }
            std::vector<int> deg = indeg;
            while (!pq.empty()) {
                int u = pq.top().second; pq.pop();
                order.push_back(u);
                for (int c : cons[u]) {
                    if (--deg[c] == 0) {
                        long long key = nodesIn[c].pos * 4096;
                        if (attempt > 0) key += (long long)(rng() % (jit * 4096 + 1));
                        pq.push({key, c});
                    }
                }
            }
        }
        if ((int)order.size() != n) { if (getenv("ELFSCHED_DBG")) fprintf(stderr, "  cycle/order-short %zu/%d\n", order.size(), n); continue; }
        int visitedNonStart = 0;
        for (int u : order) if (nodesIn[u].op != 'S') visitedNonStart++;
        if (visitedNonStart != totalNonStart) continue;  // should not happen after prune

        int m = (int)order.size();
        std::vector<int> posOf(n, -1);
        for (int k = 0; k < m; k++) posOf[order[k]] = k;
        std::vector<int> lastUse(n, -1);
        for (int k = 0; k < m; k++) {
            int u = order[k];
            const Node& nd = nodesIn[u];
            lastUse[u] = std::max(lastUse[u], k);
            if (nd.op != 'S') {
                lastUse[nd.a] = std::max(lastUse[nd.a], k);
                lastUse[nd.b] = std::max(lastUse[nd.b], k);
            }
        }
        // map values to node index
        std::unordered_map<u64,int> valIdx;
        valIdx.reserve(n * 2);
        for (int i = 0; i < n; i++) valIdx[nodesIn[i].v] = i;
        // initial registers: 0..s-1 hold the starting values
        std::vector<int> nodeReg(n, -1);
        std::vector<int> regHold(48, -1);
        std::vector<char> regOccupied(48, 0);
        for (int i = 0; i < s && i < 48; i++) regOccupied[i] = 1;
        // home register for each distinct start value = first register holding it
        for (int i = 0; i < s && i < 48; i++) {
            auto it = valIdx.find(p.starts[i]);
            if (it == valIdx.end()) continue;
            int nd = it->second;
            if (nodeReg[nd] < 0) { nodeReg[nd] = i; regHold[i] = nd; }
        }
        std::vector<int> freeRegs;
        for (int r = 0; r < 48; r++) {
            if (!regOccupied[r]) { freeRegs.push_back(r); continue; }
            if (regHold[r] < 0) freeRegs.push_back(r);  // duplicate start register
        }
        // nodes grouped by the position at which they die (last use)
        std::vector<std::vector<int>> dieAt(m);
        for (int i = 0; i < n; i++) if (lastUse[i] >= 0 && lastUse[i] < m) dieAt[lastUse[i]].push_back(i);
        // release start values that are never consumed
        for (int i = 0; i < n; i++) {
            if (nodesIn[i].op != 'S') continue;
            if (lastUse[i] == posOf[i]) {
                int r = nodeReg[i];
                if (r >= 0 && regHold[r] == i) {
                    regHold[r] = -1; nodeReg[i] = -1;
                    if (std::find(freeRegs.begin(), freeRegs.end(), r) == freeRegs.end()) freeRegs.push_back(r);
                }
            }
        }
        std::vector<Ins> code;
        code.reserve(totalNonStart);
        bool fail = false;
        for (int k = 0; k < m; k++) {
            int u = order[k];
            const Node& nd = nodesIn[u];
            if (nd.op == 'S') continue;
            int ra = nodeReg[nd.a], rb = nodeReg[nd.b];
            if (ra < 0 || rb < 0) { fail = true; break; }
            int dest = -1;
            if (!freeRegs.empty()) dest = freeRegs.back();
            if (dest < 0) {
                if (lastUse[nd.a] == k) dest = ra;
                else if (lastUse[nd.b] == k) dest = rb;
                else if (nd.a == nd.b && lastUse[nd.a] == k) dest = ra;
            }
            if (dest < 0) {
                if (getenv("ELFSCHED_DBG")) {
                    fprintf(stderr, "  fail at k=%d u=%d v=%llu op=%c ra=%d rb=%d free=%zu lastA=%d lastB=%d\n",
                            k, u, (unsigned long long)nd.v, nd.op, ra, rb, freeRegs.size(),
                            lastUse[nd.a], lastUse[nd.b]);
                }
                fail = true; break;
            }
            auto itf = std::find(freeRegs.begin(), freeRegs.end(), dest);
            if (itf != freeRegs.end()) freeRegs.erase(itf);
            if (regHold[dest] >= 0 && regHold[dest] != nd.a && regHold[dest] != nd.b) {
                if (lastUse[regHold[dest]] > k) { fail = true; break; }
            }
            code.push_back({nd.op, (uint8_t)ra, (uint8_t)rb, (uint8_t)dest});
            nodeReg[u] = dest;
            regHold[dest] = u;
            auto release = [&](int ndIdx, bool allowDest) {
                if (ndIdx < 0) return;
                int r = nodeReg[ndIdx];
                if (r >= 0 && (allowDest || r != dest) && regHold[r] == ndIdx) {
                    nodeReg[ndIdx] = -1;
                    regHold[r] = -1;
                    if (std::find(freeRegs.begin(), freeRegs.end(), r) == freeRegs.end()) freeRegs.push_back(r);
                }
            };
            for (int dn : dieAt[k]) release(dn, true);
        }
        if (fail) continue;
        if ((int)code.size() != totalNonStart) { if (getenv("ELFSCHED_DBG")) fprintf(stderr, "  size mismatch %zu vs %d\n", code.size(), totalNonStart); continue; }
        auto sim = simulateProgram(p, code);
        if (!sim.ok) {
            if (getenv("ELFSCHED_DBG")) {
                u64 rr[48]; bool dd[48] = {false};
                for (int i = 0; i < (int)p.starts.size() && i < 48; i++) { rr[i] = p.starts[i]; dd[i] = true; }
                for (size_t q = 0; q < code.size(); q++) {
                    const Ins& in = code[q];
                    u64 r;
                    if (!dd[in.a] || !dd[in.b] || !opApply(in.op, rr[in.a], rr[in.b], p.limit, r)) {
                        fprintf(stderr, "  sim fail %s at step %zu op=%c a=%llu b=%llu def=%d/%d limit=%llu\n",
                                sim.err.c_str(), q, in.op, (unsigned long long)(dd[in.a]?rr[in.a]:0), (unsigned long long)(dd[in.b]?rr[in.b]:0), (int)dd[in.a], (int)dd[in.b], (unsigned long long)p.limit);
                        break;
                    }
                    rr[in.d] = r; dd[in.d] = true;
                }
            }
            continue;
        }
        return code;
    }
    return std::nullopt;
}
