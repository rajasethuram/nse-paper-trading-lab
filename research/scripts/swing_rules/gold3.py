# gold and overnight fund inside the real test program (own_strength.book), many start days
import sys,pickle,time,numpy as np,pandas as pd; S=__import__("os").environ["LAB_TESTS"]+""; sys.path.insert(0,"/home/user/nse-paper-trading-lab"); from tradelab import own_strength as o
W=pickle.load(open(S+"/swhy/wide_names.pkl","rb")); t=o.Tables(*W,pd.read_pickle(S+"/swhy/nifty_long.pkl")); d=t.dates
G=pd.read_pickle(S+"/swhy/gold.pkl").reindex(d)["ret"].fillna(0).to_numpy(); L=np.full(len(d),.055/250)
V={"now":{},"idle":dict(idle=L),"gold25":dict(idle=L,gold=G,part=.25),"gold15":dict(idle=L,gold=G,part=.15),"gold35":dict(idle=L,gold=G,part=.35)}
s=int(sys.argv[1]); names=sys.argv[2].split(","); a=time.time()
for n in names: x=(o.book(t,s,True,**V[n])+o.book(t,s+10,True,**V[n]))/2; np.save(f"{S}/swhy/g3_{n}_{s}.npy",x); print(s,n,round(time.time()-a),flush=True)
