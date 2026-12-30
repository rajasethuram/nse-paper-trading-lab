# Day trades: never two shorts of the same industry, never short a stock that is strong on its own, never two that move together. Same scores, stop, charges as the published test.
import sys; S=__import__("os").environ["LAB_TESTS"]+""; sys.path.insert(0,S+"/oldt")
from tlib import *; import see,final,sqlite3; from see import O,D,c,T
from tradelab import day_brain as b, own_strength as os_, day_facts
exec(open(S+"/oldt/stops.py").read().split("for per in(")[0].split("import see,final,sqlite3; from see import O,D,c,T")[1])
IND=day_facts.industry()
def choose(s,out,rk,fo,allow,k=4):
    """Like research_brain.trades, but a candidate must also be allowed beside those already chosen: allow(day, candidate, chosen)."""
    ok=np.isfinite(s)&(rk<=200)&np.isfinite(out["open"])&(np.abs(out["gap"])<b.MAX_GAP/100); m=np.zeros(s.shape,bool); x=np.where(ok,s,-np.inf); top=np.argsort(-x,1,kind="stable")[:,:60]
    for i in range(len(s)):
        got,other=[],0
        for j in top[i]:
            if not np.isfinite(x[i,j]): break
            if not fo[i,j]:
                if other>=b.LOCKABLE: continue
            if not allow(i,j,got): continue
            other+=not fo[i,j]; got.append(j)
            if len(got)==k: break
        m[i,got]=True
    return m
def say(nm,d,base,y):
    x=d-base; cu=np.cumsum(d); print(f"  {nm:46} Rs {d.mean():4.0f} a day, won {(d>0).mean()*100:.1f}%, sharpe {d.mean()/d.std()*250**.5:.2f}, worst {d.min():.0f}, fall {(cu-np.maximum.accumulate(cu)).min():.0f} | {x.mean():+.0f} t {T(x) if x.std()>0 else 0:.1f} years {[int(round(x[y==j].mean())) for j in np.unique(y)]}",flush=True)
for per in("old","new"):
    q,fo,yr,f0=(D,see.fo_n,see.yn,2022) if per=="new" else (O,see.fo_o,see.yo,2016); p,dn=panel(per); s=final.scores(per,see); u=yr>=f0; y=yr[u]; ret=q["out"]["ret"]; rk=np.asarray(q["rk"]); cols=list(p["close"].columns); cl=p["close"].ffill(); rt=(cl/cl.shift(1)-1); rt=rt.where(rt.abs()<.21,0).fillna(0).to_numpy()
    ind=np.array([IND.get(z,"") for z in cols]); print("=====",per,s.shape,"industry known for",round((ind!="").mean()*100),"% of stocks"); g=lambda m:np.nan_to_num(np.where(m,ret-c,0)).sum(1)[u]*25000
    m0=r.trades(s,q["out"],q["rk"],200,fo=fo); base=g(m0); m1=choose(s,q["out"],rk,fo,lambda i,j,a:True); print("  same trades as the published test:",round(float((m0==m1)[u].mean()*100),3),"%"); say("now",base,base,y)
    n=np.array([max(np.unique(ind[np.flatnonzero(m0[i])],return_counts=True)[1],default=0) for i in np.flatnonzero(u)]); two=n>=2; print(f"  days with two or more of one industry: {two.mean()*100:.0f}%, Rs {base[two].mean():.0f} a day, other days Rs {base[~two].mean():.0f}; spread {base[two].std():.0f} against {base[~two].std():.0f}")
    say("at most 1 of an industry",g(choose(s,q["out"],rk,fo,lambda i,j,a:not ind[j] or all(ind[k]!=ind[j] for k in a))),base,y)
    say("at most 2 of an industry",g(choose(s,q["out"],rk,fo,lambda i,j,a:not ind[j] or sum(ind[k]==ind[j] for k in a)<2)),base,y)
    def corr(i,j,k): a,e=rt[max(0,i-60):i,j],rt[max(0,i-60):i,k]; return 0 if len(a)<20 or a.std()==0 or e.std()==0 else np.corrcoef(a,e)[0,1]
    for lim in(.6,.4): say(f"never two that move together (over {lim})",g(choose(s,q["out"],rk,fo,lambda i,j,a:all(corr(i,j,k)<=lim for k in a))),base,y)
    place=np.full(s.shape,999)                                           # place in the own-strength list of the evening before
    for i in range(253,len(s)):
        uu=np.flatnonzero(rk[i]<=200); v,_=os_.score(rt[i-252:i][:,uu]); place[i,uu[np.argsort(-v)]]=np.arange(len(uu))
    for n_ in(20,50): say(f"never one of the {n_} strongest of their own",g(choose(s,q["out"],rk,fo,lambda i,j,a:place[i,j]>=n_)),base,y)
    say("never one of the 50 weakest",g(choose(s,q["out"],rk,fo,lambda i,j,a:not 150<=place[i,j]<999)),base,y)
    for lo,hi in((0,20),(20,50),(50,100),(100,150),(150,200)): z=m0&(place>=lo)&(place<hi)&u[:,None]; print(f"    place {lo}-{hi}: {z.sum()/m0[u].sum()*100:.0f}% of trades, {np.nanmean((ret-c)[z])*100:.2f}% a trade")
