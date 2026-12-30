# Every stay of a stock in the list, old and new rule: how often it wins, how big wins and losses are, how long it is held.
import sys,pickle,numpy as np,pandas as pd; S=__import__("os").environ["LAB_TESTS"]+""; sys.path.insert(0,"/home/user/nse-paper-trading-lab"); from tradelab import own_strength as o
W=pickle.load(open(S+"/swhy/wide_fixed.pkl","rb")); nif=pd.read_pickle(S+"/swhy/nifty_long.pkl"); t=o.Tables(*W,nif); d=t.dates; C=2*o.COST_PER_SIDE; T=len(d)
def stays(new,start):
    held={}; out=[]
    for k in range(o.FIRST+start,T-22,21):
        want=set((t.own if new else t.plain)(k))
        for j in list(held):
            if j not in want:
                a=held.pop(j); g=t.growth[k,j]*t.night[k+1,j]/t.growth[a,j]-1; out.append((d[a],g-C,k+1-a,0))      # sold at the next open
        for j in want:
            if j not in held: held[j]=k+1
        for j,a in list(held.items()):                                                        # the stop until the next list
            path=t.growth[max(k+1,a):k+22,j]/t.growth[k+1,j]-1; hit=np.flatnonzero(path<=-.25)
            if len(hit): z=max(k+1,a)+hit[0]; out.append((d[a],t.growth[z,j]*t.night[min(z+1,T-1),j]/t.growth[a,j]-1-C,z+1-a,1)); held.pop(j)
    return out
for a,b in(("2007-02-15","2016-06-30"),("2016-07-01","2026-12-28"),("2007-02-15","2026-12-28")):
    for new in(False,True):
        x=np.array([(q[1],q[2],q[3]) for s in(0,5,10,15) for q in ALL[(new,s)] if a<=q[0]<=b]) if "ALL" in globals() else None
        if x is None: ALL={(n,s):stays(n,s) for n in(False,True) for s in(0,5,10,15)}; x=np.array([(q[1],q[2],q[3]) for s in(0,5,10,15) for q in ALL[(new,s)] if a<=q[0]<=b])
        w,l=x[x[:,0]>0,0],x[x[:,0]<=0,0]; print(a[:4],b[:4],"new" if new else "old","stays",len(x)//4,"won",round((x[:,0]>0).mean()*100),"% average win",round(w.mean()*100,1),"loss",round(l.mean()*100,1),"risk/reward",round(w.mean()/-l.mean(),2),"profit factor",round(w.sum()/-l.sum(),2),"average",round(x[:,0].mean()*100,2),"held sessions",round(x[:,1].mean()),"middle",int(np.median(x[:,1])),"stopped",round(x[:,2].mean()*100),"%")
