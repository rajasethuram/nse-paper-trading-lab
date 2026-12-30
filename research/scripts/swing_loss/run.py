# the live swing rule on 20 years and all 21 start days, with one thing changed at a time
from base import *
import inspect,json
from multiprocessing import Pool
src=inspect.getsource(o.book).replace("def book(","def book2(").replace("idle: np.ndarray | None = None)","idle: np.ndarray | None = None, crash: float = 0.0, trail: float = 0.0)")
old="        return set(j[t.growth[k, j] / t.growth[ref, j] - 1 <= -(stop or 1)])"
assert old in src
src=src.replace(old,"""        bad = t.growth[k, j] / t.growth[ref, j] - 1 <= -(stop or 1)
        if crash and len(j): bad |= t.r[k, j] <= -crash
        if trail and len(j): bad |= t.growth[k, j] / t.growth[ref:k + 1][:, j].max(0) - 1 <= -trail
        return set(j[bad])""")
exec(compile(src,"book2","exec"),o.__dict__)
class T(o.Tables):
    twins=0; fresh=None
    def own(self,k,top=20):
        u=self.largest(k); x=self.r[k-o.YEAR+1:k+1][:,u]; s,_=o.score(x); s=np.nan_to_num(s,nan=-9)
        if self.fresh:
            w,f=self.fresh; s=np.where(self.r[k-w+1:k+1][:,u].min(0)<=-f,-99,s)
        order=np.argsort(-s,kind="stable")
        if not self.twins: return u[order][:top]
        m=x.mean(1); mm=m-m.mean(); b=(x*mm[:,None]).sum(0)/(mm**2).sum(); e=x-x.mean(0)-np.outer(mm,b); e=e/(e.std(0)+1e-12); got=[]
        for j in order:
            if not got or (e[:,got].T@e[:,j]/len(e)).max()<=self.twins: got.append(j)
            if len(got)==top: break
        return u[np.array(got)]
W,N=load(); t=T(*W,N); D=t.dates; r=t.r
G=pd.read_pickle(S+"/swhy/gold.pkl").reindex(D)["ret"].fillna(0).to_numpy()
I=pd.read_pickle(S+"/swhy/idle.pkl").reindex(D).fillna(0).to_numpy() if __import__("os").path.exists(S+"/swhy/idle.pkl") else np.full(len(D),.0516/250)
NW=t.weak.copy(); V={"as now":{}}
V.update({"crash exit 10%":dict(crash=.10),"crash exit 15%":dict(crash=.15),"no fall of 15% in 21 days":dict(fresh=(21,.15)),"no fall of 19% in 21 days":dict(fresh=(21,.19)),"no fall of 10% in 21 days":dict(fresh=(21,.10)),
  "no fall of 19% in 63 days":dict(fresh=(63,.19)),"no fall of 15% in 252 days":dict(fresh=(252,.15)),"twins 0.5":dict(twins=.5),"twins 0.4":dict(twins=.4),"twins 0.3":dict(twins=.3),"twins 0.2":dict(twins=.2),"stop from the top 20%":dict(trail=.20),"stop from the top 25%":dict(trail=.25),"brake: average stock":dict(avg=1)})
def one(a):
    n,s=a; v=V[n]; t.twins=v.get("twins",0); t.fresh=v.get("fresh"); t.weak=AW if v.get("avg") else NW; kw={x:v[x] for x in ("crash","trail") if x in v}
    return (o.book2(t,s,True,gold=G,part=.25,idle=I,**kw)+o.book2(t,(s+10)%21,True,gold=G,part=.25,idle=I,**kw))/2
def avgweak():
    x=np.zeros(len(D))
    for k in range(o.FIRST-9,len(D)-1,21):
        u=t.largest(k) if k>=o.YEAR else t.largest(o.YEAR); x[k+1:k+22]=r[k+1:k+22][:,u].mean(1)
    n=pd.Series(np.cumprod(1+x)); return (n<n.rolling(200,min_periods=150).mean()).to_numpy()
AW=avgweak()
def show(names,R,jobs):
    h=np.arange(len(D))>=o.FIRST+21; dd=D[h]; per={"2007-06.2016":dd<"2016-07","07.2016-2026":dd>="2016-07","all":dd>""}; base=np.array([R[jobs.index(("as now",s))] for s in range(0,21,STEP)])[:,h]
    for n in names:
        x=np.array([R[jobs.index((n,s))] for s in range(0,21,STEP)])[:,h]; line=[]
        for p,g in per.items():
            q=o.numbers(x[:,g]); qb=o.numbers(base[:,g]); al,tt=o.beyond(x[:,g].mean(0),base[:,g].mean(0)) if n!="as now" else (0,0); wd=np.median(np.percentile(x[:,g],1,axis=1))*100; md=np.median(x[:,g].min(1))*100
            line.append(f"{p}: {q['a_year_pct']:5.1f} ({q['a_year_pct']-qb['a_year_pct']:+.1f}) fall {q['worst_fall_pct']:.1f} sh {q['sharpe']:.2f} 1%day {wd:.2f} worst {md:.1f} t{tt:+.1f}")
        ys=[y for y in ("2022","2023","2024","2025","2026") if np.prod(1+x.mean(0)[[d[:4]==y for d in dd]])>np.prod(1+base.mean(0)[[d[:4]==y for d in dd]])]
        print(f"{n:27}"+" | ".join(line)+f" | better in {len(ys)} of the last 5",flush=True)
if __name__=="__main__":
    a=time.time(); STEP=int(sys.argv[1]); pick=[n for n in V if n=="as now" or any(z in n for z in sys.argv[2].split(","))]; jobs=[(n,s) for n in pick for s in range(0,21,STEP)]
    with Pool(4) as p: R=p.map(one,jobs,chunksize=1)
    np.savez_compressed(S+f"/twin/{sys.argv[3]}.npz",**{f"{n}|{s}":x for (n,s),x in zip(jobs,R)}); show(pick,R,jobs); print(round(time.time()-a),"s")
