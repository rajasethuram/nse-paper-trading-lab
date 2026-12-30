# The stop-loss trades make most of the losses. Does it help to give wild stocks less money, or a stop that fits their normal move? Known before the open: moves until yesterday.
import sys; S=__import__("os").environ["LAB_TESTS"]+""; sys.path.insert(0,S+"/oldt")
from tlib import *; import see,final,sqlite3; from see import O,D,c,T
exec(open(S+"/oldt/stops.py").read().split("for per in(")[0].split("import see,final,sqlite3; from see import O,D,c,T")[1])
def outcome2(p,stop):
    """research_brain.outcome with a stop of its own for every stock. A stock locked at its upper limit cannot be bought back, stop or not."""
    o,h,l,c_=(p[k].to_numpy() for k in("open","high","low","close")); pc=p["close"].ffill().shift(1).to_numpy(); gap,up=o/pc-1,c_/pc-1; x=np.clip(1-c_/o,-.25,.25); x=np.where(h/o-1>=stop,-stop-.001,x); band=((up>.0485)&(up<.0502))|((up>.098)&(up<.1002))|(up>.195); locked=(np.abs(c_/h-1)<1e-4)&band|((h==l)&(gap>.045)); nxt=np.vstack([o[1:],o[-1:]])/o-1
    return np.where(locked,np.minimum(np.minimum(1-c_/o,0),-np.nan_to_num(nxt))-.01,x)
def say(nm,d,b,y):
    x=d-b; cu=np.cumsum(d); print(f"  {nm:44} Rs {d.mean():4.0f} a day, won {(d>0).mean()*100:.0f}%, sharpe {d.mean()/d.std()*250**.5:.2f}, worst day {d.min():.0f}, fall {(cu-np.maximum.accumulate(cu)).min():.0f} | {x.mean():+.0f} t {T(x) if x.std()>0 else 0:.1f} years {[int(round(x[y==j].mean())) for j in np.unique(y)]}")
for per in("old","new"):
    q,fo,yr,f0=(D,see.fo_n,see.yn,2022) if per=="new" else (O,see.fo_o,see.yo,2016); p,dn=panel(per); s=final.scores(per,see); u=yr>=f0; m=r.trades(s,q["out"],q["rk"],200,fo=fo); cl=p["close"].ffill(); rt=(cl/cl.shift(1)-1).clip(-.2,.2); up=(p["high"]/p["open"]-1).clip(0,.2); sig=rt.rolling(20,min_periods=10).std().shift(1).to_numpy(); jump=up.rolling(20,min_periods=10).mean().shift(1).to_numpy(); ret=q["out"]["ret"]; y=yr[u]; print("=====","2016-2019" if per=="old" else "2022-2026")
    base=np.nan_to_num(np.where(m,ret-c,0)).sum(1)[u]*25000; say("now: 25,000 each, 3% stop",base,base,y)
    for nm,v in(("20-day swing",sig),("usual jump above the open",jump)):
        a=np.where(m,1/np.clip(np.nan_to_num(v,nan=np.nanmedian(v[m])),.004,None),0.0); w=a/np.maximum(a.sum(1,keepdims=True),1e-9)*m.sum(1,keepdims=True); w=np.clip(w,.5,1.6); w=np.where(m,w,0); w*=(m.sum(1,keepdims=True)/np.maximum(w.sum(1,keepdims=True),1e-9)); say("less money for wild stocks, by "+nm,np.nan_to_num(np.where(m,(ret-c)*w,0)).sum(1)[u]*25000,base,y)
        b=np.where(m,np.clip(np.nan_to_num(v,nan=.02)/.02,.5,2),0); w=b/np.maximum(b.sum(1,keepdims=True),1e-9)*m.sum(1,keepdims=True); say("the opposite, by "+nm,np.nan_to_num(np.where(m,(ret-c)*w,0)).sum(1)[u]*25000,base,y)
    o,h,l,cc=(p[k].to_numpy() for k in("open","high","low","close")); t0=outcome2(p,.03); print("  same as the published table at 3%:",round(float(np.nansum(np.abs(np.where(m,t0-ret,0)))),4))
    for nm,v,ks in(("20-day swing",sig,(.8,1.0,1.25,1.5,2.0)),("usual jump",jump,(1.5,2.0,2.5,3.0))):
        for k in ks:
            st=np.clip(np.nan_to_num(k*v,nan=.03),.015,.08); x=outcome2(p,st); say(f"stop {k} x {nm} (middle {np.median(st[m])*100:.1f}%)",np.nan_to_num(np.where(m,x-c,0)).sum(1)[u]*25000,base,y)
            w=np.where(m,np.clip(.03/st,.5,1.6),0); w*=(m.sum(1,keepdims=True)/np.maximum(w.sum(1,keepdims=True),1e-9)); say(f"   and equal risk for each trade",np.nan_to_num(np.where(m,(x-c)*w,0)).sum(1)[u]*25000,base,y)
