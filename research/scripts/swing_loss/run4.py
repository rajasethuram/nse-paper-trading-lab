# fourth round: the choice itself, and a brake on the rule's own results
import run2,run3; from run3 import *
TURN=W[1].fillna(0).to_numpy(); PX=t.growth; sma=lambda n:pd.DataFrame(PX).rolling(n,min_periods=n//2).mean().to_numpy(); S50,S100,S200=sma(50),sma(100),sma(200); T21=pd.DataFrame(TURN).rolling(21,min_periods=10).mean().to_numpy(); T252=pd.DataFrame(TURN).rolling(252,min_periods=100).mean().to_numpy()
def sc(k,u,n): return np.nan_to_num(o.score(r[max(0,k-n+1):k+1][:,u])[0],nan=-9)
rank=lambda x:np.argsort(np.argsort(x))
class T4(T3):
    pick=None
    def own(self,k,top=20):
        if not self.pick: return super().own(k,top)
        u=self.largest(k); return u[np.argsort(-self.pick(k,u),kind="stable")][:top]
t.__class__=T4
def ens(*w): return lambda k,u:sum(rank(sc(k,u,n)) for n in w)
ok=lambda f:(lambda k,u:np.where(f(k,u),sc(k,u,252),-99))
V4={**{f"window {n//21} months":dict(pick=(lambda n:lambda k,u:sc(k,u,n))(n)) for n in (126,189,378,504)},"windows 6+12 together":dict(pick=ens(126,252)),"windows 9+12+18 together":dict(pick=ens(189,252,378)),"windows 6+9+12+18+24 together":dict(pick=ens(126,189,252,378,504)),
 "volume at most 2x":dict(pick=ok(lambda k,u:T21[k,u]<=2*T252[k,u])),"volume at most 3x":dict(pick=ok(lambda k,u:T21[k,u]<=3*T252[k,u])),"volume at most 1.5x":dict(pick=ok(lambda k,u:T21[k,u]<=1.5*T252[k,u])),
 "not over 30% above 50 days":dict(pick=ok(lambda k,u:PX[k,u]<=1.3*S50[k,u])),"not over 20% above 50 days":dict(pick=ok(lambda k,u:PX[k,u]<=1.2*S50[k,u])),
 "above its 50 days":dict(pick=ok(lambda k,u:PX[k,u]>S50[k,u])),"above its 100 days":dict(pick=ok(lambda k,u:PX[k,u]>S100[k,u])),"above its 200 days":dict(pick=ok(lambda k,u:PX[k,u]>S200[k,u])),
 "brake on itself 6 months":dict(self=126),"brake on itself 12 months":dict(self=252)}
def paper():
    """the 20 picks against the average of the 200, day by day (new list every 21 sessions, always invested)"""
    x=np.zeros(len(D))
    for s in range(0,21,7):
        for k in range(o.FIRST+s,len(D)-1,21): p=t.own(k); u=t.largest(k); x[k+1:k+22]+=(r[k+1:k+22][:,p].mean(1)-r[k+1:k+22][:,u].mean(1))/3
    return x
P=None
def one(a):
    n,s=a; v=V4.get(n,{}); t.calm=False; t.rule=None; t.pick=v.get("pick"); t.weak=NW0
    if v.get("self"):
        q=pd.Series(P).rolling(v["self"],min_periods=60).sum().to_numpy()<0; w=NW0; z=np.zeros(len(D)); t.weak=w|q
    return np.mean([o.book4(t,q,True,gold=G,part=.25,idle=I) for q in (s,(s+10)%21)],0)
NW0=t.weak.copy()
if __name__=="__main__":
    a=time.time(); step=int(sys.argv[1]); want=sys.argv[2].split(","); names=["as now"]+[n for n in V4 if any(z in n for z in want)]; starts=list(range(0,21,step)); jobs=[(n,s) for n in names for s in starts]
    P=paper() if "brake" in sys.argv[2] else None
    with Pool(4) as p: R=p.map(one,jobs,chunksize=1)
    np.savez_compressed(S+f"/twin/{sys.argv[3]}.npz",**{f"{n}|{s}":x for (n,s),x in zip(jobs,R)}); run2.show(names,R,jobs,starts); print(round(time.time()-a),"s")
