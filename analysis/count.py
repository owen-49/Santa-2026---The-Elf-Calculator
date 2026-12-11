import csv, json, sys, time
rows=list(csv.DictReader(open('practice_puzzles.csv')))
r=[x for x in rows if x['id']=='practice_0005'][0]
starts=json.loads(r['starting_values']); cap=int(r['value_limit'])
allv=dict()
for s in starts: allv[s]=0
cur=set(starts)
for d in range(1,5):
    t0=time.time()
    new=set(); cl=list(allv.keys())
    # limit combos? 
    for i,a in enumerate(cl):
        for b in cl:
            v=a+b
            if v<=cap: new.add(v)
            v=a-b
            if v>0: new.add(v)
            v=a*b
            if v<=cap: new.add(v)
            if b and a%b==0:
                new.add(a//b)
    for v in new:
        if v not in allv: allv[v]=d
    cur=new
    print('depth',d,'new',len(new),'total',len(allv),'time',round(time.time()-t0,2))
    if len(allv)>5_000_000: break
