import pandas as pd,numpy as np; S=__import__("os").environ["LAB_TESTS"]+""; C=.0033                       # charges and slippage of a whole delivery trade
def line(nm,t):
    if len(t)<30: print(f"  {nm:38} only {len(t)} trades"); return
    r=(t.ret-C)*100; w=r[r>0]; l=r[r<=0]; d=r.groupby(t.bought).mean(); print(f"  {nm:38} {len(t):6} trades won {len(w)/len(r)*100:3.0f}% | avg {r.mean():+.2f}% (market {t.market.mean()*100:+.2f}%, own {(t.ret-t.market).mean()*100:+.2f}%) | win {w.mean():+.1f}% loss {l.mean():+.1f}% ratio {-w.mean()/l.mean():.2f} | profit factor {w.sum()/-l.sum():.2f} | day-average t {d.mean()/d.std()*len(d)**.5:+.1f}")
for db in("labold","labroot"):
    t=pd.read_pickle(f"{S}/swhy/{db}.pkl"); t["y"]=t.bought.str[:4]; f=t[t.four]; print("=====",db,t.bought.min(),t.bought.max()); line("all signals",t); line("four-rule filter (as traded live)",f)
    for k,g in f.groupby("rule"): line("  "+k,g)
    for lo,hi in((0,100),(100,200),(200,400),(400,700),(700,3000)): line(f"  size rank {lo}-{hi}",f[(f["rank"]>lo)&(f["rank"]<=hi)])
    for y,g in f.groupby("y"): line("  "+y,g)
    line("  market fell in the holding time",f[f.market<0]); line("  market rose in the holding time",f[f.market>=0])
    # the live choice: best 10 signals of each rule by score, then at most 5 buys a day
    x=t.sort_values("score",ascending=False).groupby(["signal","rule"]).head(10); x=x[x.four].copy(); x["k"]=x.groupby(["signal","rule"]).cumcount(); x=x.sort_values(["signal","k"]).groupby("signal").head(5); line("chosen as live (best score, 5 a day)",x)
    for k in(200,): line(f"  the same, only the {k} most traded",x[x["rank"]<=k])
    for nm,g in(("size rank up to 200",f[f["rank"]<=200]),("rank 400 and more",f[f["rank"]>400])): print(f"  {nm}: a one-day fall of 15% or more in {(g.worst_day<=-.15).mean()*100:.2f}% of trades, of 10% or more in {(g.worst_day<=-.10).mean()*100:.1f}%")
    h=f[np.isfinite(f.open12)&(f.days>=12)]; rest=h.price/h.open12-1; print(f"  still open after 11 days: {len(h)} trades; from the next open to the rule's sale {rest.mean()*100:+.2f}% (market {h.mk12.mean()*100:+.2f}%), won {(rest>0).mean()*100:.0f}%"); z=h[(h.at11<0)&(h.at11>-.03)]; rest=z.price/z.open12-1; print(f"     of these 0 to 3% in the red: {len(z)}, rest {rest.mean()*100:+.2f}% (market {z.mk12.mean()*100:+.2f}%), won {(rest>0).mean()*100:.0f}%")
    print("  how they end:",{k:f"{len(g)/len(f)*100:.0f}% avg {((g.ret-C).mean())*100:+.1f}%" for k,g in f.groupby("why")})
