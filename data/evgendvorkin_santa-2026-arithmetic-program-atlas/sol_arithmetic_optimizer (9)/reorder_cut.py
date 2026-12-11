"""Bounded graph cut with forward recipes and pressure-aware topological scheduling."""
import json, random, time, itertools, heapq
from collections import defaultdict
from graph_cut import decode
from replay import atlas_replay

def compile_graph(p,s,nodes,cut,rewire,rng,attempts=12,deadline=float('inf')):
    targets=set(json.loads(p['targets'])); seen={n[0] for n in nodes[:s]}; roots=[]
    for i in range(s,len(nodes)):
        if i!=cut and nodes[i][0] in targets-seen: roots.append(i);seen.add(nodes[i][0])
    if not targets<=seen:return None,'missing'
    def recipe(i):return rewire.get(i,nodes[i][1:])
    keep=set();stack=roots[:]
    while stack:
        i=stack.pop()
        if i==cut:return None,'cut'
        if i<s or i in keep:continue
        keep.add(i);stack.extend(recipe(i)[1:])
    deps={i:set(recipe(i)[1:]) for i in keep}; consumers=defaultdict(list)
    for i,ds in deps.items():
        for j in ds:consumers[j].append(i)
    indeg={i:sum(j>=s for j in ds) for i,ds in deps.items()}
    ready0=[i for i in keep if indeg[i]==0]
    # Detect cycles before any register scheduling.
    q=ready0[:];deg=indeg.copy();count=0
    while q:
        i=q.pop();count+=1
        for j in consumers[i]:
            deg[j]-=1
            if deg[j]==0:q.append(j)
    if count!=len(keep):return None,'cycle'
    nr=int(p['registers']);
    for trial in range(attempts):
        if time.monotonic()>=deadline:break
        regs={i:i for i in range(s) if consumers[i]};free=set(range(nr))-set(regs.values());remaining={i:len(v) for i,v in consumers.items()};deg=indeg.copy();ready=ready0[:];out=[]
        while ready:
            def key(i):
                killed=sum(remaining[j]==1 for j in deps[i]);needed=bool(consumers[i]);net=int(needed)-killed
                if not free and killed==0:return (100,0,0)
                if trial==0:return (net, i,0)
                if trial==1:return (int(not free and killed==0), i,0)
                return (net+rng.random()*(1+trial%4),-killed,i)
            i=min(ready,key=key);ready.remove(i)
            op,a,b=recipe(i);ra,rb=regs[a],regs[b]
            for j in deps[i]:
                remaining[j]-=1
                if remaining[j]==0:free.add(regs.pop(j))
            if not free:break
            d=min(free);out.append([op,ra,rb,d])
            if consumers[i]:regs[i]=d;free.remove(d)
            for j in consumers[i]:
                deg[j]-=1
                if deg[j]==0:ready.append(j)
        if len(out)==len(keep):return out,'ok'
    return None,'register'

def search(p,program,seconds=1,seed=1,max_combos=120):
    atlas_replay(p,program);s,nodes=decode(p,program);cap=int(p['value_limit']);targets=set(json.loads(p['targets']));rng=random.Random(seed);end=time.monotonic()+seconds
    pos=defaultdict(list);uses=defaultdict(list)
    for i,(v,op,a,b) in enumerate(nodes):
        pos[v].append(i)
        if op:
            for j in {a,b}:uses[j].append(i)
    # All candidate arithmetic pairs, including later nodes; cycles are checked after rewiring.
    cache={}
    def recipes(i):
        if i in cache:return cache[i]
        z=nodes[i][0];rs=set()
        for x,xx in pos.items():
            opt=[('+',z-x,False),('-',x-z,False),('-',x+z,True),('/',x*z,True)]
            if z%x==0:opt.append(('*',z//x,False))
            if x%z==0:opt.append(('/',x//z,False))
            for op,y,rev in opt:
                if not 1<=y<=cap:continue
                for a in xx:
                    for b in pos.get(y,()):
                        if i in (a,b):continue
                        aa,bb=(b,a) if rev else (a,b)
                        if op in '+*' and aa>bb:aa,bb=bb,aa
                        rs.add((op,aa,bb))
        cache[i]=sorted(rs);return cache[i]
    cuts=[i for i in range(s,len(nodes)) if nodes[i][0] not in targets or len(pos[nodes[i][0]])>1];rng.shuffle(cuts);cuts.sort(key=lambda i:len(uses[i]));best=program;stats=dict(cuts=0,feasible=0,assignments=0,cycle=0,register=0,valid=0,other=0)
    for cut in cuts:
        if time.monotonic()>=end:break
        stats['cuts']+=1;children=uses[cut];opts=[]
        for j in children:
            rs=[r for r in recipes(j) if cut not in r[1:]]
            if not rs:break
            rs.sort(key=lambda r:(sum(v>=j for v in r[1:]),sum(abs(j-v) for v in r[1:])));opts.append(rs)
        if len(opts)!=len(children):continue
        stats['feasible']+=1;total=1
        for r in opts:total*=len(r)
        def sampled():
            yield tuple(r[0] for r in opts)
            for _ in range(max_combos-1):yield tuple(rng.choice(r) for r in opts)
        combos=itertools.product(*opts) if total<=max_combos else sampled()
        for combo in combos:
            if time.monotonic()>=end:break
            stats['assignments']+=1;new,status=compile_graph(p,s,nodes,cut,dict(zip(children,combo)),rng,deadline=end)
            if new is None:stats[status if status in ('cycle','register') else 'other']+=1;continue
            if len(new)<len(best):atlas_replay(p,new);best=new;stats['valid']+=1
    return best,stats

def selftest():
    # 5 is used by 10 before the later computation of 4; 10 can instead use 4+6.
    p={'id':'reorder_control','starting_values':'[2,3,6]','targets':'[10,4]','registers':'48','value_limit':'100'}
    pr=[['+',0,1,3],['+',3,3,4],['+',0,0,5]]
    new,stats=search(p,pr,1,17);assert len(new)==2,(new,stats);return 'forward recipe 3 -> 2 PASS'
