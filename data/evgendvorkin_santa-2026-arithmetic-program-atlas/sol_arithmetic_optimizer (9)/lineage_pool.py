"""Independent selection of diverse, independently verified arithmetic-program seeds.
Diversity = Jaccard distance on non-target intermediate values. This is a heuristic.
"""
import csv, json, hashlib
from pathlib import Path
from replay import atlas_replay

def fingerprint(p, tape):
    a=atlas_replay(p,tape,trace=True)
    goals=set(json.loads(p['targets']))
    return frozenset(s['value'] for s in a['trace'] if s['value'] not in goals)

def distance(a,b):
    return 1-len(a&b)/max(1,len(a|b)) if a or b else 0.0

def key(tape):
    return hashlib.sha256(json.dumps(tape,separators=(',',':')).encode()).hexdigest()

def collect(ps, bank, donor_paths, max_extra=5, variants=4, ids=None):
    ids=set(ps) if ids is None else set(ids)
    if not ids<=ps.keys() or max_extra<0 or variants<0: raise ValueError('Invalid selection parameters')
    roots={k:fingerprint(ps[k],bank[k]) for k in ids}
    cand={k:{} for k in ids}; counts={'valid_distinct_donors':0,'invalid':0,'too_long':0,'identical':0}
    for path in donor_paths:
        with Path(path).open(encoding='utf-8-sig',newline='') as f:
            rd=csv.DictReader(f)
            if rd.fieldnames!=['id','program']: raise ValueError(f'{path}: expected id,program')
            seen=set()
            for r in rd:
                k=r['id']
                if k in seen: raise ValueError(f'{path}: duplicate {k}')
                seen.add(k)
                if k not in ids: continue
                try:
                    if len(r['program'].encode())>131072: raise ValueError('field too large')
                    pr=json.loads(r['program'])
                    if not isinstance(pr,list): raise ValueError('program must be list')
                    if len(pr)>len(bank[k])+max_extra:counts['too_long']+=1;continue
                    h=key(pr)
                    if pr==bank[k] or h in cand[k]:counts['identical']+=1;continue
                    fp=fingerprint(ps[k],pr)
                except (ValueError,TypeError,KeyError,IndexError):counts['invalid']+=1;continue
                cand[k][h]=(pr,fp,Path(path).name)
                counts['valid_distinct_donors']+=1
    selected={}; summaries={}
    for k in sorted(ids):
        refs=[roots[k]]; pool=[]; remaining=dict(cand[k]); gaps=[]
        while remaining and len(pool)<variants:
            def priority(item):
                h,(pr,fp,src)=item
                d=min(distance(fp,r) for r in refs)
                # Farthest-first diversity with a soft cost penalty, deterministic tie breaking.
                return (d/(1+max(0,len(pr)-len(bank[k]))/3),d,-len(pr),h)
            h,(pr,fp,src)=max(remaining.items(),key=priority); del remaining[h]
            d=min(distance(fp,r) for r in refs)
            if d<=0: break
            refs.append(fp);gaps.append(d);pool.append(pr)
        selected[k]=pool
        summaries[k]={'variants':len(pool),'max_distance':round(max(gaps,default=0),5),'min_extra':min((len(x)-len(bank[k]) for x in pool),default=None)}
    return selected,summaries,counts
