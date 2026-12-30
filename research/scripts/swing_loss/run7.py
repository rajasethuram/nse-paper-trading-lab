# (d) more stocks: 20 years, all start days
import sys; import run2,run3; from run3 import *
N7={"as now":20,"15 stocks":15,"25 stocks":25,"30 stocks":30,"40 stocks":40,"50 stocks":50}
def one(a):
    n,s=a; t.calm=False; t.rule=None
    return np.mean([o.book4(t,q,True,top=N7[n],gold=G,part=.25,idle=I) for q in (s,(s+10)%21)],0)
if __name__=="__main__":
    a=time.time(); step=int(sys.argv[1]); names=list(N7) if len(sys.argv)<3 else ["as now"]+sys.argv[2].split(","); starts=list(range(0,21,step)); jobs=[(n,s) for n in names for s in starts]
    with Pool(4) as p: R=p.map(one,jobs,chunksize=1)
    np.savez_compressed(S+f"/twin/seventh{step}.npz",**{f"{n}|{s}":x for (n,s),x in zip(jobs,R)}); run2.show(names,R,jobs,starts); print(round(time.time()-a),"s")
