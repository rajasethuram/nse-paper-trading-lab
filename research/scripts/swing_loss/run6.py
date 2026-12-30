# one owner, one bet: with the filings that were public at that time (2018-2026)
import os,sys; S=__import__("os").environ["LAB_TESTS"]+""; os.environ["TRADELAB_ROOT"]=S+"/twin/root"
import run2,run3; from run3 import *
sys.path.insert(0,S+"/online"); import importlib.util,json,bisect,itertools
sp=importlib.util.spec_from_file_location("tradelab.data.nse_owners",S+"/online/tradelab/data/nse_owners.py"); w=importlib.util.module_from_spec(sp); sp.loader.exec_module(w)
C=__import__("os").environ["LAB_TESTS"]+"/twin/root/data/cache/owners/"; import re,glob
NAME={}
try:
    import csv; NAME={r[0].strip():r[1].strip() for r in csv.reader(open(S+"/twin/equity_l.csv"))}
except Exception as e: print("no company names",e)
HIST={}
def hist(s):
    if s in HIST: return HIST[s]
    f=C+f"{s.replace('&','_')}_list.json"; out=[]
    for when,url in sorted(json.load(open(f)) if os.path.exists(f) else []):
        g=C+re.sub(r"[^A-Za-z0-9_.]","_",url.rsplit("/",1)[-1])+".json"
        if not os.path.exists(g): continue
        o_={}
        for name,group in [*json.load(open(g)),[NAME.get(s,""),"itself"]]:
            if any(x in group for x in w.OWNS_IT) and (n:=w.owner(name)): o_[n]=o_.get(n,False) or any(x in group for x in w.RUNS_IT)
        out.append((when[:10],o_))
    HIST[s]=out; return out
def who(s,d):
    h=hist(s); i=bisect.bisect_right([x[0] for x in h],d)-1; return h[i][1] if i>=0 else {}
def common(a,b,loose=False):
    both=[n for n in a if n in b]; return both if len(both)>1 or (both and loose) or any(a[n] or b[n] for n in both) else []
class T6(T3):
    mode=None; log=None
    def own(self,k,top=20):
        if not self.mode: return o.Tables.own(self,k,top)
        u=self.largest(k); s=np.nan_to_num(o.score(self.r[k-o.YEAR+1:k+1][:,u])[0],nan=-9); got=[]; ow=[]; d=str(self.dates[k])
        for j in u[np.argsort(-s,kind="stable")]:
            x=who(self.names[j],d)
            if any(common(x,y,self.mode=="a") for y in ow):
                if self.log is not None: self.log.append((k,j))
                continue
            got.append(j); ow.append(x)
            if len(got)==top: break
        return np.array(got)
t.__class__=T6
def one(a):
    n,s=a; t.calm=False; t.rule=None; t.mode={"one owner (b)":"b","one owner (a)":"a"}.get(n)
    return np.mean([o.book4(t,q,True,gold=G,part=.25,idle=I) for q in (s,(s+10)%21)],0)
def show6(names,R,jobs,starts):
    dd=np.array(D); per={"07.2018-2022":(dd>="2018-07-15")&(dd<"2023"),"2023-2026":dd>="2023","all since 07.2018":dd>="2018-07-15"}; base=np.array([R[jobs.index(("as now",s))] for s in starts])
    for n in names:
        x=np.array([R[jobs.index((n,s))] for s in starts]); line=[]
        for p,g in per.items():
            q=o.numbers(x[:,g]); qb=o.numbers(base[:,g]); al,tt=o.beyond(x[:,g].mean(0),base[:,g].mean(0)) if n!="as now" else (0,0)
            line.append(f"{p}: {q['a_year_pct']:.1f} ({q['a_year_pct']-qb['a_year_pct']:+.1f}) fall {q['worst_fall_pct']:.1f} ({q['worst_fall_pct']-qb['worst_fall_pct']:+.1f}) sh {q['sharpe']:.2f} 1%day {np.median(np.percentile(x[:,g],1,axis=1))*100:.2f} worst {np.median(x[:,g].min(1))*100:.1f} t{tt:+.1f}")
        print(f"{n:15}"+" | ".join(line),"| year by year against now:",{y:round((np.prod(1+x.mean(0)[(dd>="2018-07-15")&(np.array([z[:4] for z in dd])==y)])-np.prod(1+base.mean(0)[(dd>="2018-07-15")&(np.array([z[:4] for z in dd])==y)]))*100,1) for y in map(str,range(2018,2027))},flush=True)
def pairs(step=5):
    k0=int(np.searchsorted(D,"2018-07-15")); A={"same owner":[0,0,0,0.,0],"other pairs":[0,0,0,0.,0]}; ex=[]
    for k in range(k0,len(D)-22,step):
        u=t.largest(k); x=r[k-o.YEAR+1:k+1][:,u]; s=np.nan_to_num(o.score(x)[0],nan=-9); q=np.argsort(-s,kind="stable")[:35]; m=x.mean(1); mm=m-m.mean(); b=(x[:,q]*mm[:,None]).sum(0)/(mm**2).sum(); f=r[k+1:k+22][:,u]; e=f[:,q]-np.outer(f.mean(1),b); O=[who(t.names[u[j]],str(D[k])) for j in q]; c=np.corrcoef(e.T)
        for i in range(35):
            for j in range(i+1,35):
                z=A["same owner" if common(O[i],O[j]) else "other pairs"]; z[0]+=1; z[1]+=int(((e[:,i]<=-.05)&(e[:,j]<=-.05)).any()); z[2]+=int(((e[:,i]<=-.08)&(e[:,j]<=-.08)).any()); z[3]+=np.nan_to_num(c[i,j])
                if common(O[i],O[j]) and ((e[:,i]<=-.08)&(e[:,j]<=-.08)).any(): ex.append((D[k][:7],t.names[u[q[i]]],t.names[u[q[j]]]))
    for n,z in A.items(): print(f"{n}: {z[0]} pairs; both fall 5% on one day within 21 sessions: {z[1]/z[0]*100:.2f}%; both 8%: {z[2]/z[0]*100:.3f}%; own moves together {z[3]/z[0]:.2f}")
    import collections; print("crashed together, same owner:",collections.Counter((y,a,b) for y,a,b in ex).most_common(25))
if __name__=="__main__":
    a=time.time()
    if sys.argv[1]=="pairs": pairs(int(sys.argv[2]))
    else:
        step=int(sys.argv[1]); names=["as now","one owner (b)","one owner (a)"]; starts=list(range(0,21,step)); jobs=[(n,s) for n in names for s in starts]
        with Pool(4) as p: R=p.map(one,jobs,chunksize=1)
        np.savez_compressed(S+"/twin/owner.npz",**{f"{n}|{s}":x for (n,s),x in zip(jobs,R)}); show6(names,R,jobs,starts)
        for m in "ba":
            t.mode,t.log=m,[]; ks=range(int(np.searchsorted(D,"2018-07-15")),len(D)-22,21); mine=[t.own(k) for k in ks]; L=t.log; t.log=None; t.mode=None; base=[t.own(k) for k in ks]
            out=[]; 
            for k,a_,b_ in zip(ks,mine,base):
                f=np.prod(1+r[k+1:k+22],0)-1; gone=[j for j in b_ if j not in set(a_)]; new=[j for j in a_ if j not in set(b_)]
                if gone: out.append((D[k],[t.names[j] for j in gone],f[gone].mean()-f[new].mean(),len(gone)))
            print(f"({m}) lists with a stock left out: {len(out)} of {len(ks)}, stocks a list {np.mean([x[3] for x in out]) if out else 0:.1f}; what was left out did {np.mean([x[2] for x in out])*100 if out else 0:+.2f}% a month against its substitutes",[(x[0][:7],x[1],round(x[2]*100)) for x in out if x[2]<-.08 or x[2]>.12][:14])
    print(round(time.time()-a),"s")
