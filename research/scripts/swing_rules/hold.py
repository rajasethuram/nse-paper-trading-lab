import sys; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/swhy"); from swinglab import *; from multiprocessing import Pool
db=sys.argv[1]; L=load(db); P={}
def pick(k):
    if k not in P: u=universe(L,k); P[k]=u[np.argsort(-mom(L,k,u))][:20]
    return P[k]
def one(a): cyc,st,stop=a; t=[]; x=book(L,pick,st,cyc,stop,trades=t); return x,t
if __name__=="__main__":
    f=FIRST+64; print("=====",db); ref=None; jobs=[(21,None),(5,None),(10,None),(15,None),(42,None),(63,None),(21,.10),(21,.15),(21,.25)]
    with Pool(3) as q:
        for cyc,stop in jobs:
            step=max(1,cyc//10); R=q.map(one,[(cyc,s,stop) for s in range(0,cyc,step)]); X=np.array([a for a,_ in R]); t=np.array([z[3] for _,b in R for z in b]); dd=np.array([z[1]-z[0] for _,b in R for z in b]); w=t[t>0]; l=t[t<=0]
            m=show(f"decide every {cyc:2} days"+(f", stop {stop*100:.0f}%" if stop else ""),L,X,f,ref); ref=m if ref is None else ref; print(f"      trades: won {len(w)/len(t)*100:.0f}%, average win {w.mean()*100:+.1f}%, average loss {l.mean()*100:+.1f}%, win/loss {-w.mean()/l.mean():.2f}, profit factor {w.sum()/-l.sum():.2f}, held {np.median(dd):.0f} days, a trade {t.mean()*100:+.2f}%",flush=True)
