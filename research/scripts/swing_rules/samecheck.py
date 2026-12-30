# The module in the repository must give exactly what the scratch test gave (20 years, crashes counted).
import sys,pickle,json,numpy as np,pandas as pd; sys.path.insert(0,"/home/user/nse-paper-trading-lab"); from tradelab import own_strength as o; from multiprocessing import Pool; S=__import__("os").environ["LAB_TESTS"]+""
W=pickle.load(open(S+"/swhy/wide_crash.pkl","rb")); nif=pd.read_pickle(S+"/swhy/nifty_long.pkl"); t=o.Tables(*W,nif)
def go(a): return o.book(t,*a)
if __name__=="__main__":
    J=[(s,new) for new in(False,True) for s in(0,5,10,15)]
    with Pool(4) as q: z=q.map(go,J,chunksize=1)
    R={"old":np.array([(z[0]+z[2])/2,(z[1]+z[3])/2]),"new":np.array([(z[4]+z[6])/2,(z[5]+z[7])/2])}; R0,d=pickle.load(open(S+"/swhy/final2_live.pkl","rb")); g=d>="2007-02-15"
    for a,b in(("old","plain"),("new","LIVE")): x=R[a][:,g]; y=R0[b][:,g]; print(a,"biggest difference in a day",float(np.abs(x-y).max()),"| a year",round(float((np.prod(1+x,1)**(250/x.shape[1])-1).mean()*100),2),round(float((np.prod(1+y,1)**(250/y.shape[1])-1).mean()*100),2))
    for p in(("2007-02-15","2016-06-30"),("2016-07-01","2026-12-28"),("2007-02-15","2026-12-28")): h=(d>=p[0])&(d<=p[1]); print(p,o.numbers(R["old"][:,h]),o.numbers(R["new"][:,h]),o.beyond(R["new"][:,h].mean(0),R["old"][:,h].mean(0)))
