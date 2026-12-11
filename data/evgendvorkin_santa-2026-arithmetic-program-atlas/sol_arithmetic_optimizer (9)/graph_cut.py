"""Independent fixed-order SSA joint cut with register reallocation.
Delete a nonessential value, jointly rewire its consumers to earlier values,
prune dead subgraphs, and allocate physical registers by exact last use.
Bounded search: no global optimality claims.
"""
import itertools, random, time
from replay import atlas_replay
import json

def decode(p, program):
    starts=json.loads(p['starting_values']); s=len(starts)
    regs=list(range(s))+[None]*(int(p['registers'])-s)
    nodes=[(v,None,None,None) for v in starts]
    for op,a,b,d in program:
        i,j=regs[a],regs[b]; x,y=nodes[i][0],nodes[j][0]
        v={'+':lambda:x+y,'-':lambda:x-y,'*':lambda:x*y,'/':lambda:x//y}[op]()
        regs[d]=len(nodes);nodes.append((v,op,i,j))
    return s,nodes

def recipes(nodes, at, banned, cap):
    z=nodes[at][0]; pos={}
    for i,(v,*_) in enumerate(nodes[:at]):
        if i!=banned:pos.setdefault(v,[]).append(i)
    out=set()
    for x,ii in pos.items():
        options=[('+',z-x,False),('-',x-z,False),('-',x+z,True),('/',x*z,True)]
        if z%x==0:options.append(('*',z//x,False))
        if x%z==0:options.append(('/',x//z,False))
        for op,y,rev in options:
            if not 1<=y<=cap:continue
            for i in ii:
                for j in pos.get(y,()):
                    a,b=(j,i) if rev else (i,j)
                    if op in '+*' and a>b:a,b=b,a
                    out.add((op,a,b))
    return sorted(out)

def compile_fixed(p, s, nodes, deleted, rewires):
    targets=set(json.loads(p['targets'])); seen={n[0] for n in nodes[:s]}; roots=[]
    for i in range(s,len(nodes)):
        if i not in deleted and nodes[i][0] in targets-seen:
            roots.append(i);seen.add(nodes[i][0])
    if not targets<=seen:return None
    def recipe(i):return rewires.get(i,nodes[i][1:])
    keep=set(); stack=roots[:]
    while stack:
        i=stack.pop()
        if i in deleted:return None
        if i<s or i in keep:continue
        keep.add(i); _,a,b=recipe(i);stack.extend((a,b))
    order=sorted(keep); last={}
    for i in order:
        _,a,b=recipe(i);last[a]=last[b]=i
    regs={i:i for i in range(s) if i in last};free=set(range(int(p['registers'])))-set(regs.values());out=[]
    for i in order:
        op,a,b=recipe(i)
        if a not in regs or b not in regs:return None
        ra,rb=regs[a],regs[b]
        for j in {a,b}:
            if last[j]==i:free.add(regs.pop(j))
        if not free:return None
        d=min(free);out.append([op,ra,rb,d])
        if i in last:free.remove(d);regs[i]=d
    return out

def search(p, program, seconds=1.0, seed=1, max_combinations=2048):
    atlas_replay(p,program); s,nodes=decode(p,program);cap=int(p['value_limit']);targets=set(json.loads(p['targets']));rng=random.Random(seed)
    uses=[[] for _ in nodes];occ={}
    for i,(v,op,a,b) in enumerate(nodes):
        occ[v]=occ.get(v,0)+1
        if op:
            uses[a].append(i)
            if b!=a:uses[b].append(i)
    cuts=[i for i in range(s,len(nodes)) if nodes[i][0] not in targets or occ[nodes[i][0]]>1]
    # Most likely first: low fanout, then earlier cut positions; randomized ties.
    rng.shuffle(cuts);cuts.sort(key=lambda i:len(uses[i]))
    end=time.monotonic()+seconds;stats=dict(cuts=0,feasible_cuts=0,assignments=0,register_rejects=0,valid_reductions=0);best=program
    for cut in cuts:
        if time.monotonic()>=end:break
        stats['cuts']+=1;children=uses[cut];options=[]
        for j in children:
            rs=recipes(nodes,j,cut,cap)
            if not rs:break
            # Prefer short operand lifetimes, then already-used values.
            rs.sort(key=lambda r:(sum(max(0,j-(uses[v][-1] if uses[v] else v)) for v in set(r[1:])),sum(j-v for v in r[1:])))
            options.append(rs)
        if len(options)!=len(children):continue
        stats['feasible_cuts']+=1
        total=1
        for r in options:total*=len(r)
        if total<=max_combinations:assignments=itertools.product(*options)
        else:
            def sample():
                yield tuple(r[0] for r in options)
                for _ in range(max_combinations-1):yield tuple(r[rng.randrange(len(r))] for r in options)
            assignments=sample()
        for combo in assignments:
            if time.monotonic()>=end:break
            stats['assignments']+=1
            new=compile_fixed(p,s,nodes,{cut},dict(zip(children,combo)))
            if new is None:stats['register_rejects']+=1;continue
            if len(new)<len(best):
                atlas_replay(p,new);best=new;stats['valid_reductions']+=1
    return best,stats

def selftest():
    # Shared helper 5 -> 10 and 8; alternative recipes 4+6 and 4+4.
    p={'id':'graph_control','starting_values':'[2,3,4,6]','targets':'[10,8]','registers':'48','value_limit':'100'}
    pr=[['+',0,1,4],['+',4,4,5],['+',4,1,6]]
    new,stats=search(p,pr,1,1);assert len(new)==2,(new,stats)
    return 'joint cut 3 -> 2 PASS'
