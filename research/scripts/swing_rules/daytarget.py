# Risk and reward of a day trade: does a fixed profit target per trade help (take the money when the stock has fallen x%)? If stop and target were both touched, the stop counts (the cautious reading).
import sys; S=__import__("os").environ["LAB_TESTS"]+""; sys.path.insert(0,S+"/oldt")
from tlib import *; import see,final,sqlite3; from see import O,D,c,T
exec(open(S+"/oldt/stops.py").read().split("for per in(")[0].split("import see,final,sqlite3; from see import O,D,c,T")[1])
def say(nm,x,b,y,tr):
    d=np.nan_to_num(x).sum(1)*25000; z=d-b; cu=np.cumsum(d); t=tr[np.isfinite(tr)]; w=t[t>0]; l=t[t<=0]
    print(f"  {nm:34} Rs {d.mean():4.0f} a day, days won {(d>0).mean()*100:.0f}%, sharpe {d.mean()/d.std()*250**.5:.2f}, fall {(cu-np.maximum.accumulate(cu)).min():.0f} | trades won {len(w)/len(t)*100:.0f}%, win {w.mean()*25000:.0f}, loss {l.mean()*25000:.0f}, ratio {-w.mean()/l.mean():.2f} | {z.mean():+.0f} t {T(z) if z.std()>0 else 0:.1f} years {[int(round(z[y==j].mean())) for j in np.unique(y)]}")
for per in("old","new"):
    q,fo,yr,f0=(D,see.fo_n,see.yn,2022) if per=="new" else (O,see.fo_o,see.yo,2016); p,dn=panel(per); s=final.scores(per,see); u=yr>=f0; m=r.trades(s,q["out"],q["rk"],200,fo=fo); ret=q["out"]["ret"]; y=yr[u]; print("=====","2016-2019" if per=="old" else "2022-2026")
    cl=p["close"].ffill(); rt=(cl/cl.shift(1)-1).clip(-.2,.2); sig=rt.rolling(20,min_periods=10).std().shift(1).to_numpy(); o,h,l=(p[k].to_numpy() for k in("open","high","low"))
    X=np.where(m,ret-c,np.nan)[u]; base=np.nan_to_num(X).sum(1)*25000; say("now: no target",X,base,y,X[np.isfinite(X)])
    for g in(.01,.015,.02,.03,.04,.05,.06,.08):
        hit=(1-l/o>=g+.0005)&(h/o-1<.03); x=np.where(hit,g,ret); X=np.where(m,x-c,np.nan)[u]; say(f"target {g*100:.1f}%",X,base,y,X[np.isfinite(X)])
    for g in(1.0,1.5,2.0,2.5,3.0):
        gg=np.clip(np.nan_to_num(g*sig,nan=.05),.01,.15); hit=(1-l/o>=gg+.0005)&(h/o-1<.03); x=np.where(hit,gg,ret); X=np.where(m,x-c,np.nan)[u]; say(f"target {g} x its normal daily move",X,base,y,X[np.isfinite(X)])
