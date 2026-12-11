"""Independent bounded two-operation resynthesis of exclusive SSA cones.
The removed instructions need not occupy a contiguous tape window.
No external source code, no optimality claim. Fixed topological order.
"""
import json, random, time
from graph_cut import decode, compile_fixed
from replay import atlas_replay


def inverse(z, pool, cap):
    # Map a candidate new helper value to root recipes (op, anchor, helper_first).
    out={}
    for x,i in pool.items():
        opts=[(z-x,'+',True),(z+x,'-',True),(x-z,'-',False),(z*x,'/',True)]
        if z%x==0:opts.append((z//x,'*',True))
        if x%z==0:opts.append((x//z,'/',False))
        for h,op,first in opts:
            if 1<=h<=cap:out.setdefault(h,[]).append((op,i,first))
    return out


def search(p, program, seconds=1., seed=1, max_candidates=96):
    atlas_replay(p,program)
    s,nodes=decode(p,program);cap=int(p['value_limit']);targets=set(json.loads(p['targets']))
    deadline=time.monotonic()+seconds;rng=random.Random(seed)
    uses=[set() for _ in nodes];values={n[0] for n in nodes}
    for i,(_,op,a,b) in enumerate(nodes):
        if op:uses[a].add(i);uses[b].add(i)
    roots=[]
    for i in range(s,len(nodes)):
        cone={i};stack=[i]
        while stack:
            j=stack.pop()
            for k in nodes[j][2:]:
                if k>=s and k not in cone and nodes[k][0] not in targets and uses[k]<=cone:
                    cone.add(k);stack.append(k)
        # Iterate to closure for reconvergent branches.
        changed=True
        while changed:
            changed=False
            for j in list(cone):
                for k in nodes[j][2:]:
                    if k>=s and k not in cone and nodes[k][0] not in targets and uses[k]<=cone:
                        cone.add(k);changed=True
        if len(cone)>=3:roots.append((i,cone-{i}))
    rng.shuffle(roots);roots.sort(key=lambda t:-len(t[1]))
    stats=dict(eligible_roots=len(roots),roots_examined=0,pair_evaluations=0,matching_helpers=0,compile_attempts=0,register_rejects=0,valid_reductions=0,novel_helpers=0,noncontiguous_reductions=0,deadline_hit=False,candidate_limit_hits=0)
    best=program
    for root,cut in roots:
        if time.monotonic()>=deadline:stats['deadline_hit']=True;break
        stats['roots_examined']+=1
        pool={v:i for i,(v,*_) in enumerate(nodes[:root]) if i not in cut}
        want=inverse(nodes[root][0],pool,cap)
        items=list(pool.items());rng.shuffle(items)
        count=0;stop=False;tried=set()
        for ix,(x,a) in enumerate(items):
            if stop:break
            if time.monotonic()>=deadline:stats['deadline_hit']=True;break
            for y,b in items[ix:]:
                stats['pair_evaluations']+=1
                options=[(x+y,'+',a,b),(x*y,'*',a,b)]
                if x>y:options.append((x-y,'-',a,b))
                if y>x:options.append((y-x,'-',b,a))
                if x%y==0:options.append((x//y,'/',a,b))
                if y%x==0:options.append((y//x,'/',b,a))
                for h,op,u,v in options:
                    if h not in want:continue
                    stats['matching_helpers']+=1
                    for ro,anchor,first in want[h]:
                        key=(h,op,u,v,ro,anchor,first)
                        if key in tried:continue
                        tried.add(key);count+=1
                        if count>max_candidates:stats['candidate_limit_hits']+=1;stop=True;break
                        if time.monotonic()>=deadline:stats['deadline_hit']=True;stop=True;break
                        def shift(k):return k+(k>=root)
                        nn=[]
                        for k,(val,o,c,d) in enumerate(nodes):
                            if k==root:nn.append((h,op,u,v))
                            nn.append((val,o,shift(c) if c is not None else None,shift(d) if d is not None else None))
                        recipe=(ro,root,anchor) if first else (ro,anchor,root)
                        stats['compile_attempts']+=1
                        out=compile_fixed(p,s,nn,cut,{root+1:recipe})
                        if out is None:stats['register_rejects']+=1;continue
                        if len(out)>=len(best):continue
                        atlas_replay(p,out);best=out;stats['valid_reductions']+=1
                        stats['novel_helpers']+=int(h not in values)
                        stats['noncontiguous_reductions']+=int(max(cut|{root})-min(cut|{root})+1!=len(cut)+1)
                    if stop:break
                if stop:break
    return best,stats


def selftest():
    # 5 and 8 are exclusive ancestors of 11. The intervening target 6
    # must survive. A novel 9=3*3 enables 11=9+2.
    p={'id':'cone_control','starting_values':'[2,3]','targets':'[6,11]','registers':'48','value_limit':'100'}
    tape=[['+',0,1,2],['*',0,1,3],['+',2,1,4],['+',4,1,5]]
    out,stats=search(p,tape,1.,7)
    assert len(out)==3 and stats['noncontiguous_reductions']>0,(out,stats)
    return 'Self-test: noncontiguous exclusive cone 4 -> 3; PASS'
