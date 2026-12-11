"""Bounded two-helper resynthesis with a new shared numerical value."""
import json, random, time, itertools
from graph_cut import decode, compile_fixed
from replay import atlas_replay

def inverse(z, pool, cap):
    out={}
    for x,i in pool.items():
        options=[(z-x,'+',False),(x-z,'-',True),(x+z,'-',False),(x*z,'/',False)]
        if z%x==0: options.append((z//x,'*',False))
        if x%z==0: options.append((x//z,'/',True))
        for h,op,rev in options:
            if 1<=h<=cap:out.setdefault(h,(op,i,rev))
    return out

def search(p, program, seconds=1., seed=1):
    atlas_replay(p,program);s,nodes=decode(p,program);cap=int(p['value_limit']);targets=set(json.loads(p['targets']));rng=random.Random(seed)
    uses=[set() for _ in nodes]; vals={n[0] for n in nodes}
    for i,(v,op,a,b) in enumerate(nodes):
        if op:uses[a].add(i);uses[b].add(i)
    helpers=[i for i in range(s,len(nodes)) if nodes[i][0] not in targets and len(uses[i])==1]
    pairs=list(itertools.combinations(helpers,2));rng.shuffle(pairs)
    end=time.monotonic()+seconds;stats=dict(pairs=0,shared_candidates=0,constructible=0,register_reject=0,valid=0,novel_helpers=0);best=program
    for a,b in pairs:
        if time.monotonic()>=end:break
        c,d=next(iter(uses[a])),next(iter(uses[b]));k=min(c,d)
        if c==d or c in (a,b) or d in (a,b):continue
        stats['pairs']+=1
        pool={v:i for i,(v,*_) in enumerate(nodes[:k]) if i not in (a,b)}
        inv1=inverse(nodes[c][0],pool,cap);inv2=inverse(nodes[d][0],pool,cap)
        hs=sorted((inv1.keys()&inv2.keys())-vals);stats['shared_candidates']+=len(hs)
        rng.shuffle(hs)
        for h in hs:
            if time.monotonic()>=end:break
            rh=inverse(h,pool,cap)
            options=sorted(rh.keys()&pool.keys())
            if not options:continue
            stats['constructible']+=1
            for y in options[:4]:
                op,i,rev=rh[y];j=pool[y]
                x1,x2=(i,j) if rev else (j,i)
                def shift(i):return i+(i>=k)
                nn=[]
                for ix,(v,o,u,w) in enumerate(nodes):
                    if ix==k:nn.append((h,op,shift(x1),shift(x2)))
                    nn.append((v,o,shift(u) if u is not None else None,shift(w) if w is not None else None))
                rew={}
                for target,inv in [(c,inv1),(d,inv2)]:
                    oo,i,rev=inv[h];rew[shift(target)]=(oo,shift(i),k) if rev else (oo,k,shift(i))
                out=compile_fixed(p,s,nn,{shift(a),shift(b)},rew)
                if out is None:stats['register_reject']+=1;continue
                if len(out)>=len(best):continue
                atlas_replay(p,out);stats['valid']+=1;stats['novel_helpers']+=1
                return out,stats
    return best,stats

def selftest():
    p={'id':'shared_test','starting_values':'[2,3]','targets':'[7,8]','registers':'48','value_limit':'100'}
    pr=[['+',0,0,2],['+',2,1,3],['+',1,1,4],['+',4,0,5]]
    out,stats=search(p,pr,1.,1)
    assert len(out)==3 and stats['novel_helpers']==1,(out,stats)
    return 'Self-test: new shared helper 4 -> 3; PASS'
