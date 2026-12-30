# the REAL program (momentum_book, evening by evening) against the test program (own_strength.book) for the same year, with and without the two funds
import sys,os,time,pickle,json; os.environ["TRADELAB_OFFLINE"]="1"; S=__import__("os").environ["LAB_TESTS"]+""; sys.path.insert(0,"/home/user/nse-paper-trading-lab")
import numpy as np,pandas as pd
from tradelab import simulator as sim, own_strength as o
lab,start,n=sys.argv[1],sys.argv[2],int(sys.argv[3]); src=f"{S}/{lab}/data/tradelab.sqlite"; a=time.time(); out={}
if lab=="labroot": sim.date  # both databases have their own years
for k,x in(("stocks only",{"gold":"","idle":""}),("with funds",{})):
    r=sim.replay(src,start,"clean",sessions=n,settings=x|{"calm_capital":0}); out[k]=(r["books"]["main"],r["n_problems"],r["problems"][:2])
W=pickle.load(open(S+"/swhy/wide_names.pkl","rb")); t=o.Tables(*W,pd.read_pickle(S+"/swhy/nifty_long.pkl")); d=t.dates; i=int(np.searchsorted(d,r["start"])); G=pd.read_pickle(S+"/swhy/gold.pkl").reindex(d)["ret"].fillna(0).to_numpy()
L=np.full(len(d),.0516/250 if start>="2024-02" else 0.0)
for k,x in(("stocks only",{}),("with funds",dict(gold=G,part=.25,idle=L))):
    m=(o.book(t,i-o.FIRST,True,**x)+o.book(t,i-o.FIRST+10,True,**x))/2; w=m[i+1:i+n]; v=np.cumprod(1+w); out["test: "+k]=(round((v[-1]-1)*100,2),round((v/np.maximum.accumulate(np.r_[1,v])[1:]-1).min()*100,1))
print(r["start"],json.dumps(out),"nifty",r["nifty"],round(time.time()-a),"s",flush=True)
