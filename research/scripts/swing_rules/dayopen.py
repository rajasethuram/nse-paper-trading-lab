# Upper limit of the idea "look at the opening price before choosing": the brain's score plus the stock's own gap (all relative to the other candidates that morning).
import sys; S=__import__("os").environ["LAB_TESTS"]+""; sys.path.insert(0,S+"/oldt")
from tlib import *; import see,final; from see import O,D,c,T
from tradelab import day_brain as b
def say(nm,d,base,y):
    x=d-base; cu=np.cumsum(d); print(f"  {nm:52} Rs {d.mean():4.0f} a day, won {(d>0).mean()*100:.1f}%, sharpe {d.mean()/d.std()*250**.5:.2f}, worst {d.min():.0f}, fall {(cu-np.maximum.accumulate(cu)).min():.0f} | {x.mean():+.0f} t {T(x) if x.std()>0 else 0:.1f} years {[int(round(x[y==j].mean())) for j in np.unique(y)]}",flush=True)
for per in("old","new"):
    q,fo,yr,f0=(D,see.fo_n,see.yn,2022) if per=="new" else (O,see.fo_o,see.yo,2016); s=final.scores(per,see); u=yr>=f0; y=yr[u]; ret=q["out"]["ret"]; rk=np.asarray(q["rk"]); gap=np.where(np.abs(q["out"]["gap"])<.18,q["out"]["gap"],np.nan); g=lambda m:np.nan_to_num(np.where(m,ret-c,0)).sum(1)[u]*25000
    live=(rk<=200)&np.isfinite(s)&np.isfinite(gap); sz=np.where(live,s,np.nan); sz=(sz-np.nanmean(sz,1,keepdims=True))/np.nanstd(sz,1,keepdims=True); gz=np.where(live,gap,np.nan); gz=(gz-np.nanmedian(gz,1,keepdims=True)); own=gz; gz=gz/np.nanstd(gz,1,keepdims=True); gz=np.clip(gz,-3,3); print("=====",per)
    m0=r.trades(s,q["out"],q["rk"],200,fo=fo); base=g(m0); say("now",base,base,y)
    for lo,hi in((-1,-.02),(-.02,-.01),(-.01,-.003),(-.003,.003),(.003,.01),(.01,.02),(.02,.05),(.05,1)): z=m0&(gap>=lo)&(gap<hi)&u[:,None]; print(f"    opened {lo*100:+.1f} to {hi*100:+.1f}%: {z.sum()/m0[u].sum()*100:3.0f}% of trades, {np.nanmean((ret-c)[z])*100 if z.any() else 0:+.2f}% a trade, stopped {np.mean(ret[z]<=-.03)*100 if z.any() else 0:.0f}%")
    for w in(.1,.2,.35,.5,.75,1): say(f"score + {w} x gap against the others",g(r.trades(np.where(live,sz+w*gz,np.nan),q["out"],q["rk"],200,fo=fo)),base,y)
    say("score - 0.35 x gap",g(r.trades(np.where(live,sz-.35*gz,np.nan),q["out"],q["rk"],200,fo=fo)),base,y)
    say("only the gap (no brain)",g(r.trades(np.where(live,gz,np.nan),q["out"],q["rk"],200,fo=fo)),base,y)
    M=np.nanmedian(np.where(live,gap,np.nan),1)[u]; print("    whole market opened:",[(f"{a:+.1f} to {e:+.1f}%",round(float(base[(M*100>=a)&(M*100<e)].mean())),int(((M*100>=a)&(M*100<e)).sum())) for a,e in((-9,-.8),(-.8,-.3),(-.3,0),(0,.3),(.3,.8),(.8,9)) if ((M*100>=a)&(M*100<e)).any()])
