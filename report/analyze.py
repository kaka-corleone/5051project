"""Paired, cluster-level analysis from the anonymous frozen table."""
from pathlib import Path
import csv, collections
import numpy as np
root=Path(__file__).resolve().parent
def read(name):
    with (root/name).open() as f:
        return list(csv.DictReader(f))
ledger=read('ledgers.csv')
arms=[x['arm'] for x in ledger]
assert arms==['ktv','ktv_asr','ktv_fr','ktv_asr_fr']
rows=read('scores.csv')
ids=sorted({r['id'] for r in rows})
bykey={(r['id'],r['arm']):r for r in rows}
assert len(ids)==300 and len(bykey)==len(rows)==1200
panel=[[bykey[i,a] for a in arms] for i in ids]
for group in panel:
    for k in ['reference','length','prior','video','budget']:
        assert len({r[k] for r in group})==1
def grid(fn):
    return np.array([[fn(r) for r in group] for group in panel])
correct=grid(lambda r:int(r['reference']==r['answer']))
old=grid(lambda r:int(r['reference']==r['old_answer']))
imgs=grid(lambda r:int(r['images']))
fallback=grid(lambda r:r['stop']=='budget_fallback')
conf=grid(lambda r:int(r['confidence']))
error=grid(lambda r:int(r['error']))
video=grid(lambda r:r['video'])[:,0]
fresh=grid(lambda r:r['prior']=='0')[:,0]
duration=grid(lambda r:r['length'])[:,0]
budgets=grid(lambda r:int(r['budget']))[:,0]
assert collections.Counter(budgets)=={4:104,8:144,16:52}
assert len(set(video))==100 and fresh.sum()==270
def describe(mask,x=correct):
    return x[mask].sum(0).tolist()
print('arms',arms)
print('images, revisits, errors, fallback, confident wrong, early stops')
for x in [imgs,imgs>0,error,fallback,conf*(1-correct),grid(lambda r:r['stop']=='story_confident')]:print(x.sum(0))
print('old',old.sum(0),grid(lambda r:int(r['old_images'])).sum(0))
print('API minutes',grid(lambda r:float(r['seconds'])).sum(0)/60)
print('all four wrong',sum(correct.sum(1)==0))
def fmt(values):return ' & '.join(map(str,values))+r' \\'
main=[]
for i,name in enumerate(['Visual','Visual + ASR','Visual + FR','Visual + ASR + FR']):
    n=correct[:,i].sum()
    main.append(fmt([name,n,f'{n/3:.2f}',correct[fresh,i].sum(),f'{correct[fresh,i].mean()*100:.2f}',error[:,i].sum(),fallback[:,i].sum()]))
(root/'main_rows.tex').write_text(r'\newcommand{\mainrows}{%'+'\n'+'\n'.join(main)+'%\n}\n')
print(*main,sep='\n')
rng=np.random.default_rng(5051)
stats=[]
for label,mask in [('All',np.ones(300,dtype=bool)),('New',fresh),('Prior',~fresh)]+[(s,duration==s) for s in ['short','medium','long']]:
    print(label,mask.sum(),describe(mask))
    vs=np.unique(video[mask])
    assert len(vs)*3==mask.sum()
    totals=np.array([correct[video==v].sum(0) for v in vs])
    draws=rng.integers(0,len(vs),size=(20000,len(vs)))
    boot=totals[draws].sum(1)
    for i,j in [(0,1),(1,3),(0,2),(2,3)]:
        diff=correct[mask,j]-correct[mask,i]
        lo,hi=np.percentile((boot[:,j]-boot[:,i])*100/mask.sum(),[2.5,97.5])
        d=diff.mean()*100
        print(i,j, sum(diff>0),sum(diff<0),round(d,2),np.round([lo,hi],2))
        stats.append((label,i,j,d,lo,hi))
for i,j in [(0,1),(1,3),(0,2)]:
    print('image contrast',i,j,'submitted more/same/less and absolute increases/decreases')
    di=imgs[:,j]-imgs[:,i]
    print(sum(di>0),sum(di==0),sum(di<0),di[di>0].sum(),di[di<0].sum())
    for p,q in [(0,1),(1,0),(1,1),(0,0)]:
        mask=((imgs[:,i]>0)==p)&((imgs[:,j]>0)==q)
        print('revisit',p,q,mask.sum(),describe(mask),describe(mask,imgs))
for budget in (4,8,16):
    mask=budgets==budget
    print('budget',budget,describe(mask),describe(mask,imgs))
for q in ['615-1','447-3','266-3','295-1','800-1','894-1']:
    z=ids.index(q)
    print(q,budgets[z],correct[z],imgs[z],fresh[z],[r['stop'] for r in panel[z]])

def command(name,rows):
    return '\\newcommand{\\'+name+'}{%\n'+'\n'.join(rows)+'%\n}\n'
transitions=[]
for name,p,q in [('Only without speech',1,0),('Only with speech',0,1),('Both',1,1),('Neither',0,0)]:
    mask=((imgs[:,0]>0)==p)&((imgs[:,1]>0)==q)
    d=correct[mask,1]-correct[mask,0]
    change=int(np.sum(imgs[mask,1]-imgs[mask,0]))
    transitions.append(fmt([name,mask.sum(),sum(d>0),sum(d<0),sum(d==0),('$'+f'{change:+,}'.replace(',', '{,}')+'$') if change else '0']))
cost=[]
for i,name in enumerate(['Visual','Visual + ASR','Visual + FR','Visual + ASR + FR']):
    u=int(ledger[i]['unique'])
    n=imgs[:,i].sum()
    v=[u,n-u,n,int(ledger[i]['api_calls'])]
    cost.append(fmt([name]+[f'{x:,}' for x in v]+[f"{int(ledger[i]['tokens'])/1e6:.2f}",f"{grid(lambda r:float(r['seconds']))[:,i].sum()/60:.2f}"]))
with (root/'main_rows.tex').open('a') as f:
    f.write(command('transitions',transitions)+command('costrows',cost))
print(*transitions,*cost,sep='\n')
assert np.array_equal(imgs[:,1]>0,imgs[:,3]>0)
assert correct.sum(0).tolist()==[193,208,191,208]
assert correct[fresh].sum(0).tolist()==[175,186,174,185]
assert imgs.sum(0).tolist()==[3450,1197,1844,956]
assert error.sum(0).tolist()==[1,2,1,2]
assert (correct[:,1]-correct[:,0]==1).sum()==27
assert (correct[:,1]-correct[:,0]==-1).sum()==12
if __name__=='__main__' and '--figures' in __import__('sys').argv:
    import figures
    figures.draw(stats,imgs,correct)
