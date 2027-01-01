import os,sys,json,sqlite3,numpy as np,pandas as pd; S=os.environ["LAB_TESTS"]
p=pd.read_pickle(S+"/all/pan.pkl"); cl,op=p["close"],p["open"]; ix=[str(x)[:10] for x in cl.index]; mv=cl/cl.shift()-1; dy=cl/op-1; big=p["rank"]<=200
mk=mv.where(big).mean(axis=1); md=dy.where(big).mean(axis=1); ab=mv.sub(mk,axis=0); ad=dy.sub(md,axis=0)
for a,b in(("JSWSTEEL","TATASTEEL"),("TATASTEEL","JSWSTEEL"),("JSWSTEEL","SAIL"),("JSWSTEEL","JINDALSTEL")):
    if a not in ab or b not in ab: print(a,b,"missing"); continue
    for lab,e in(("rose 3%+",ab[a]>=.03),("fell 3%+",ab[a]<=-.03)):
        d=np.flatnonzero(e.to_numpy()); d=d[d<len(ab)-1]; x=ab[b].to_numpy()[d]; y=ad[b].to_numpy()[d+1]; print(f"{a} {lab} against the market: {len(d)} days | {b} same day {np.nanmean(x)*100:+.2f}%, rose more than the market on {np.nanmean(x>0)*100:.0f}% | next day open to close {np.nanmean(y)*100:+.2f}% (up {np.nanmean(y>0)*100:.0f}%)")
