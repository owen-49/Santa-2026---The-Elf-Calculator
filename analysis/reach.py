import csv, json, sys
from fractions import Fraction

def reach_set(starts, depth, cap):
    # exact DFS enumerate values reachable with <= depth ops from starts
    vals = set(starts)
    frontier = {s:{s} for s in starts}  # value -> set of depths? simple iterative
    # iterative closure by depth
    cur = set(starts)
    allv = dict()  # value -> min depth
    for s in starts: allv[s]=0
    for d in range(1, depth+1):
        new = set()
        curlist = list(allv.keys())
        for i,a in enumerate(curlist):
            for b in curlist:
                for v in (a+b, a-b, a*b):
                    if 0 < v <= cap:
                        new.add(v)
                if b!=0 and a % b == 0 and a//b > 0:
                    new.add(a//b)
        for v in new:
            if v not in allv:
                allv[v]=d
        cur = new
        print('depth',d,'new',len(new),'total',len(allv), file=sys.stderr)
    return allv

if __name__ == '__main__':
    import time
    rows=list(csv.DictReader(open(sys.argv[1])))
    pid=sys.argv[2]; depth=int(sys.argv[3])
    r=[x for x in rows if x['id']==pid][0]
    starts=json.loads(r['starting_values']); tg=json.loads(r['targets']); cap=int(r['value_limit'])
    t0=time.time()
    # limit: cap huge; but reachable from starts depth<=3 stays manageable? multiplication explodes. cap at 1e6 for factors
    factorcap = 10**6
    allv = reach_set(starts, depth, factorcap)
    print('reachable',len(allv),'time',time.time()-t0)
    # check target factoring into two reachable values
    vals=sorted(allv)
    vset=allv
    hits=[]
    for t in tg[:40]:
        found=[]
        for a in vals:
            if a>t: break
            if t % a == 0:
                b=t//a
                if b in vset: found.append(('*',a,b,vset[a]+vset[b]+1))
            b=t-a
            if b in vset: found.append(('+',a,b,vset[a]+vset[b]+1))
        hits.append((t,found[:5]))
    for t,f in hits[:15]:
        print(t, f)
