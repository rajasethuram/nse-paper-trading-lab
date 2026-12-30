import pickle,numpy as np,pandas as pd,sys,json; S=__import__("os").environ["LAB_TESTS"]+""; sys.path.insert(0,"/home/user/nse-paper-trading-lab"); from tradelab import own_strength as o
W=pickle.load(open(S+"/swhy/wide_names.pkl","rb")); d=np.array(W[0].index).astype(str); yr=np.array([x[:4] for x in d]); N=pd.read_pickle(S+"/swhy/nifty_long.pkl").reindex(W[0].index).ffill().to_numpy(); G=pd.read_pickle(S+"/swhy/gold.pkl").reindex(W[0].index)["ret"].fillna(0).to_numpy()
X={n:np.array([np.load(f"{S}/swhy/g3_{n}_{s}.npy") for s in range(21)]) for n in("now","idle","gold15","gold25","gold35")}; nif=np.r_[0,N[1:]/N[:-1]-1]
h0=d>="2007-04-02"; rows=[]
for y in sorted(set(yr)):
    g=(yr==y)&h0
    if g.any(): rows.append([y]+[round((np.prod(1+v[g])-1)*100) for v in (X["now"].mean(0),X["idle"].mean(0),X["gold25"].mean(0),G,nif)])
print("year now idle gold25 gold nifty"); [print(*r) for r in rows]
fall=lambda v:(np.cumprod(1+v)/np.maximum.accumulate(np.r_[1,np.cumprod(1+v)])[1:]-1).min()*100
for n,a,b in(("Crash of 2008","2008-01-01","2009-03-31"),("Slow fall of 2011","2010-11-01","2012-01-31"),("Fall of 2015 and 2016","2015-03-01","2016-03-31"),("Covid, 2020","2020-01-01","2020-06-30"),("Fall of 2024 and 2025","2024-09-01","2025-04-30")):
    g=(d>=a)&(d<=b); print(n,[round(fall(v[g])) for v in (X["now"].mean(0),X["idle"].mean(0),X["gold25"].mean(0),G,nif)])
for n,v in X.items():
    m=v.mean(0); mo=pd.Series(m[h0],index=pd.to_datetime(d[h0])).groupby(lambda t:(t.year,t.month)).apply(lambda x:np.prod(1+x)-1); print(n,"months in profit",round((mo>0).mean()*100),"worst month",round(mo.min()*100,1),"worst day",round(m[h0].min()*100,1), "days in profit",round((m[h0]>0).mean()*100))
print("correlation of gold with the book, daily", round(np.corrcoef(X["now"].mean(0)[h0],G[h0])[0,1],2),"gold a year",round((np.prod(1+G[h0])**(250/h0.sum())-1)*100,1),"fall",round(fall(G[h0])))
