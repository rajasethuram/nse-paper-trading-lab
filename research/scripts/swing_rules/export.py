# The repository module on the corrected 20-year table: old rule, new rule. Writes the figures shown on the website.
import sys,pickle,json,os,numpy as np,pandas as pd; S=__import__("os").environ["LAB_TESTS"]+""; sys.path.insert(0,"/home/user/nse-paper-trading-lab"); from tradelab import own_strength as o
T=os.environ.get("TABLE","wide_fixed"); W=pickle.load(open(f"{S}/swhy/{T}.pkl","rb")); nif=pd.read_pickle(S+"/swhy/nifty_long.pkl"); t=o.Tables(*W,nif); d=t.dates; n=nif.reindex(d).ffill(); cost=o.COST_PER_SIDE*float(os.environ.get("COSTX","1"))
R={k:np.array([(o.book(t,s,k=="new",cost=cost)+o.book(t,s+10,k=="new",cost=cost))/2 for s in(0,5)]) for k in("old","new")}; pickle.dump((R,d),open(f"{S}/swhy/export_{T}.pkl","wb"))
out={"what":"Old swing rule (12-month rise) against the new one (own strength with two brakes), after charges, each the middle of two start days","periods":{},"years":[],"falls":[]}
for a,b,name in(("2007-02-15","2016-06-30","never looked at before the rule was fixed"),("2016-07-01","2026-12-28","the years the idea came from"),("2007-02-15","2026-12-28","all")):
    h=(d>=a)&(d<=b); m=n[n.index>=a]; m=m[m.index<=b]; q,p=o.beyond(R["new"][:,h].mean(0),R["old"][:,h].mean(0)); out["periods"][name]={"from":a,"to":b,"old":o.numbers(R["old"][:,h]),"new":o.numbers(R["new"][:,h]),"beyond_the_old_rule":{"points_a_year":q,"t":p},"nifty_a_year_pct":round(float(((m.iloc[-1]/m.iloc[0])**(250/(len(m)-1))-1)*100),1),"nifty_worst_fall_pct":round(float((m/m.cummax()-1).min()*100),1)}
def move(k,a,b): h=(d>a)&(d<=b); return round(float((np.prod(1+R[k][:,h],1)-1).mean()*100))
def nm(a,b): return round(float((n[n.index<=b].iloc[-1]/n[n.index<=a].iloc[-1]-1)*100))
for y in range(2007,2027):
    a=f"{y-1}-12-31" if y>2007 else "2007-02-14"; out["years"].append([str(y),move("old",a,f"{y}-12-31"),move("new",a,f"{y}-12-31"),nm(a,f"{y}-12-31")])
for name,a,b in(("Crash of 2008","2008-01-08","2008-10-27"),("Slow fall of 2011","2010-11-05","2011-12-20"),("Fall of 2015 and 2016","2015-03-03","2016-02-25"),("Covid, 2020","2020-01-14","2020-03-23"),("Fall of 2024 and 2025","2024-09-26","2025-03-04")): out["falls"].append([name,move("old",a,b),move("new",a,b),nm(a,b)])
if T=="wide_fixed" and cost==o.COST_PER_SIDE: json.dump(out,open(S+"/swhy/own_strength.json","w"),indent=1)
for k,v in out["periods"].items(): print(k,v)
print(out["years"]); print(out["falls"]); print("in profit",{k:sum(y[i]>0 for y in out["years"]) for i,k in((1,"old"),(2,"new"),(3,"nifty"))})
r=R["new"].mean(0)[d>="2007-02-15"]; m=np.add.reduceat(np.log1p(r),np.arange(0,len(r),21)); print("middle month",round(float(np.median(np.expm1(m))*100),2),"worst month",round(float(np.expm1(m).min()*100),1),"months up",round(float((m>0).mean()*100)))
