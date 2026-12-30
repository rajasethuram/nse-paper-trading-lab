import sys,pickle,json,os,numpy as np,pandas as pd; S=__import__("os").environ["LAB_TESTS"]+""; sys.path.insert(0,"/home/user/nse-paper-trading-lab"); from tradelab import own_strength as o
W=pickle.load(open(S+"/swhy/wide_fixed.pkl","rb")); nif=pd.read_pickle(S+"/swhy/nifty_long.pkl"); t=o.Tables(*W,nif); d=t.dates; P=(("2007-02-15","2016-06-30"),("2016-07-01","2026-12-28"),("2007-02-15","2026-12-28"))
sh=o.share; big=o.Tables.largest; own=o.Tables.own
def run(name,share=None,n=200,skip=0,**k):
    if share: o.share=lambda y,w: sh(y,w,*share)
    if n!=200: o.Tables.largest=lambda self,kk,_=200: big(self,kk,n)
    if skip:
        def f(self,kk,top=20):
            u=self.largest(kk); s,_=o.score(self.r[kk-o.YEAR+1:kk+1-skip][:,u]); return u[np.argsort(-np.nan_to_num(s,nan=-9),kind="stable")][:top]
        o.Tables.own=f
    x=np.array([(o.book(t,s,True,**k)+o.book(t,s+10,True,**k))/2 for s in(0,5)]); o.share=sh; o.Tables.largest=big; o.Tables.own=own; r=[o.numbers(x[:,(d>=a)&(d<=b)]) for a,b in P]; out[name]=[(q["a_year_pct"],q["worst_fall_pct"],q["sharpe"]) for q in r]; print(name.ljust(34),out[name],flush=True)
out={}
run("as chosen"); run("no stop",stop=None); run("stop 15%",stop=.15); run("stop 20%",stop=.2); run("10 stocks",top=10); run("15 stocks",top=15); run("30 stocks",top=30); run("of the 150 most traded",n=150); run("of the 300 most traded",n=300); run("last month left out",skip=21)
run("target 20%",(.2,.5)); run("target 30%",(.3,.5)); run("weak: no stocks",(.25,0)); run("weak: no change",(.25,1)); run("only the weak brake",(9,.5)); run("no brakes",(9,1)); run("brakes looked at daily",check=1); run("brakes only at new lists",check=21); run("list every 10 sessions",cycle=10); run("list every 42 sessions",cycle=42); run("move from 10 points",step=.1); run("move from 30 points",step=.3); run("kept stocks always evened out",band=0); run("double costs",cost=o.COST_PER_SIDE*2)
json.dump(out,open(S+"/swhy/neigh.json","w"))
n=nif.reindex(d).ffill(); print({y:round(float(n[(n.index<=f"{y}-12-31")].iloc[-1]/n[n.index<(f"{y}-01-01" if y>2007 else "2007-02-15")].iloc[-1]-1)*100) for y in range(2007,2027)}); m=n[n.index>="2007-02-14"]; print("nifty a year",round(((m.iloc[-1]/m.iloc[0])**(250/(len(m)-1))-1)*100,1),"fall",round(float((m/m.cummax()-1).min())*100,1),"cost per side",o.COST_PER_SIDE)
