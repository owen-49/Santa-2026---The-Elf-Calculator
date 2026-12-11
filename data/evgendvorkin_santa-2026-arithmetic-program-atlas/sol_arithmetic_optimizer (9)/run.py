"""SOL Arithmetic Optimizer: independent, bounded register-aware search."""
import argparse, csv, json, hashlib, subprocess, tempfile, time
from pathlib import Path
from replay import atlas_replay
from lineage_pool import collect
import graph_cut
import reorder_cut
import shared_helper
import cone_resynth

ROOT = Path(__file__).resolve().parent
ENGINES = ('sol_tape', 'window_exact')

def load(puzzles, submission):
    csv.field_size_limit(1 << 24)
    with Path(puzzles).open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    ps = {r['id']: r for r in rows}
    if len(ps) != len(rows): raise ValueError('Duplicate puzzle ID')
    with Path(submission).open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != ['id', 'program']: raise ValueError('Expected id,program')
        rows = list(reader)
    bank = {r['id']: json.loads(r['program']) for r in rows}
    if len(bank) != len(rows) or bank.keys() != ps.keys(): raise ValueError('ID mismatch')
    audit(ps, bank)
    return ps, bank

def audit(ps, bank):
    if bank.keys() != ps.keys(): raise ValueError('ID mismatch')
    for pid, pr in bank.items():
        if len(json.dumps(pr, separators=(',', ':')).encode()) > 131072: raise ValueError('Field too large')
        atlas_replay(ps[pid], pr)
    return sum(map(len, bank.values()))

def encode(p, pr):
    starts, targets = json.loads(p['starting_values']), json.loads(p['targets'])
    head = ['P', p['id'], str(len(starts)), *map(str, starts), str(len(targets)), *map(str, targets), p['value_limit'], p['registers'], str(len(pr))]
    return ' '.join(head)+'\n'+'\n'.join('%s %d %d %d'%tuple(i) for i in pr)+'\n'

def compile_engines(directory):
    result = {}
    for engine in ENGINES:
        dest = directory/engine
        subprocess.run(['g++','-O3','-DNDEBUG','-std=c++20',str(ROOT/(engine+'.cpp')),'-o',str(dest)],check=True,timeout=180)
        result[engine] = dest
    return result

def search(binary, engine, p, pr, secs, seed):
    args = [str(binary), '--time', str(secs)]
    if engine == 'sol_tape': args += ['--seed', str(seed)]
    else: args += ['--max-window','5']
    result = subprocess.run(args,input=encode(p,pr),capture_output=True,text=True,timeout=max(15,3*secs+10),check=True)
    lines = result.stdout.splitlines()
    if not lines: return pr, result.stderr.strip()
    tag,pid,old,n = lines[0].split(); old,n = int(old),int(n)
    if tag != 'R' or pid != p['id'] or old != len(pr) or not 0 <= n < old or len(lines)!=n+1: raise ValueError('Invalid engine output')
    new=[]
    for line in lines[1:]:
        op,a,b,d=line.split();new.append([op,int(a),int(b),int(d)])
    atlas_replay(p,new)
    return new, result.stderr.strip()

def selftest(bins):
    p={'id':'test','starting_values':'[2,3]','targets':'[10]','registers':'48','value_limit':'100'}
    pr=[['+',0,1,2],['+',2,0,2],['+',2,1,2]]
    atlas_replay(p,pr)
    new,_=search(bins['window_exact'],'window_exact',p,pr,1,1)
    if len(new)!=2: raise RuntimeError('Window synthetic positive control failed')
    p2=dict(p,targets='[4]'); pr2=[['*',0,1,2],['-',2,0,2]]
    new,_=search(bins['sol_tape'],'sol_tape',p2,pr2,1,1)
    if len(new)!=1: raise RuntimeError('Tape synthetic positive control failed')
    print('Self-test: window 3 -> 2, tape 2 -> 1; PASS')

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--puzzles',type=Path,required=True);parser.add_argument('--submission',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True);parser.add_argument('--ids',nargs='+');parser.add_argument('--all',action='store_true')
    parser.add_argument('--seconds',type=float,default=1);parser.add_argument('--seed',type=int,default=2811)
    parser.add_argument('--donors',nargs='*',type=Path,default=[])
    parser.add_argument('--variants',type=int,default=4);parser.add_argument('--max-extra',type=int,default=5)
    a=parser.parse_args()
    if a.seconds<=0:parser.error('--seconds must be positive')
    if a.ids and a.all:parser.error('Choose --ids or --all')
    ps,bank=load(a.puzzles,a.submission); before=audit(ps,bank)
    ids=sorted(ps) if a.all else (a.ids or json.loads((ROOT/'focus.json').read_text())['ids'])
    if len(ids)!=len(set(ids)) or not set(ids)<=ps.keys():raise ValueError('Invalid focus IDs')
    a.out.mkdir(parents=True,exist_ok=True)
    dest=a.out/'submission.csv'
    if dest.resolve()==a.submission.resolve():raise ValueError('Cannot overwrite input')
    if dest.exists() or (a.out/'optimization_report.json').exists():raise FileExistsError('Use an empty output directory')
    changes=[]; runs=[];t=time.monotonic()
    pool,diversity,donor_counts=collect(ps,bank,a.donors,a.max_extra,a.variants,ids)
    with tempfile.TemporaryDirectory(prefix='sol_build_') as tmp:
        bins=compile_engines(Path(tmp));selftest(bins);print(graph_cut.selftest()); print(reorder_cut.selftest()); print(shared_helper.selftest()); print(cone_resynth.selftest())
        for i,pid in enumerate(ids):
            seeds=[bank[pid],*pool[pid]]
            for si,seed_program in enumerate(seeds):
                pr=seed_program
                for ei,engine in enumerate((*ENGINES,'graph_cut','reorder_cut','shared_helper','cone_resynth')):
                    start=time.monotonic()
                    if engine in ('graph_cut','reorder_cut','shared_helper','cone_resynth'):
                        new,stats={'graph_cut':graph_cut,'reorder_cut':reorder_cut,'shared_helper':shared_helper,'cone_resynth':cone_resynth}[engine].search(ps[pid],pr,a.seconds,a.seed+i*101+si*7+ei);log=json.dumps(stats)
                    else:
                        new,log=search(bins[engine],engine,ps[pid],pr,a.seconds,a.seed+i*101+si*7+ei)
                    runs.append(dict(id=pid,engine=engine,lineage=si,before=len(pr),after=len(new),seconds=round(time.monotonic()-start,4),diagnostic=log))
                    pr=new
                    if len(new)<len(bank[pid]):
                        old_len=len(bank[pid]);bank[pid]=new
                        changes.append(dict(id=pid,engine=engine,lineage=si,before=old_len,after=len(new),saving=old_len-len(new)))
                        print('IMPROVED',changes[-1],flush=True)
    score=audit(ps,bank);assert before-score==sum(x['saving'] for x in changes)
    tmp=dest.with_suffix('.tmp')
    with tmp.open('w',encoding='utf-8',newline='') as f:
        w=csv.writer(f);w.writerow(['id','program']);w.writerows((pid,json.dumps(pr,separators=(',',':'))) for pid,pr in bank.items())
    tmp.replace(dest); ps2,bank2=load(a.puzzles,dest);assert audit(ps2,bank2)==score
    report=dict(baseline_score=before,score=score,own_saved_operations=before-score,validated_programs=len(bank),ids=ids,changes=changes,runs=runs,elapsed_seconds=round(time.monotonic()-t,3),submission_sha256=hashlib.sha256(dest.read_bytes()).hexdigest(),input_sha256=hashlib.sha256(a.submission.read_bytes()).hexdigest(),seconds_per_engine=a.seconds,seed=a.seed,donor_counts=donor_counts,diversity=diversity)
    (a.out/'optimization_report.json').write_text(json.dumps(report,indent=2)+'\n')
    print('VALIDATED',score,'saved',before-score,'runs',len(runs))

if __name__=='__main__':main()
