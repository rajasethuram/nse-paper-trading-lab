# final: less in wild stocks and twins, all 21 start days
import run2,run3; from run3 import *
class T5(T3):
    twins=0
    def own(self,k,top=20):
        if not self.twins: return o.Tables.own(self,k,top)
        u=self.largest(k); x=self.r[k-o.YEAR+1:k+1][:,u]; s=np.nan_to_num(o.score(x)[0],nan=-9); m=x.mean(1); mm=m-m.mean(); b=(x*mm[:,None]).sum(0)/(mm**2).sum(); e=x-x.mean(0)-np.outer(mm,b); e=e/(e.std(0)+1e-12); got=[]
        for j in np.argsort(-s,kind="stable"):
            if not got or (e[:,got].T@e[:,j]/len(e)).max()<=self.twins: got.append(j)
            if len(got)==top: break
        return u[np.array(got)]
t.__class__=T5; half=lambda d:(lambda k,p:(inv(k,p,d)+1/len(p))/2); full=lambda d,c=2.0:(lambda k,p:inv(k,p,d,c))
V5={"half-way 60":dict(w=half(60)),"half-way 120":dict(w=half(120)),"half-way 250":dict(w=half(252)),"full 60":dict(w=full(60)),"full 120":dict(w=full(120)),"full 250":dict(w=full(252)),"twins 0.5":dict(twins=.5),"twins 0.4":dict(twins=.4),"twins 0.45":dict(twins=.45),"twins 0.35":dict(twins=.35),
 "half-way 60 + twins 0.4":dict(w=half(60),twins=.4),"full 60 + twins 0.4":dict(w=full(60),twins=.4),"half-way 60 + twins 0.5":dict(w=half(60),twins=.5)}
def one(a):
    n,s=a; v=V5.get(n,{}); t.calm=False; t.rule=None; t.twins=v.get("twins",0); kw=dict(weigh=v["w"]) if v.get("w") else {}
    return np.mean([o.book4(t,q,True,gold=G,part=.25,idle=I,**kw) for q in (s,(s+10)%21)],0)
if __name__=="__main__":
    a=time.time(); step=int(sys.argv[1]); want=sys.argv[2].split(","); names=["as now"]+[n for n in V5 if n in want or sys.argv[2]=="all"]; starts=list(range(0,21,step)); jobs=[(n,s) for n in names for s in starts]
    with Pool(4) as p: R=p.map(one,jobs,chunksize=1)
    np.savez_compressed(S+f"/twin/{sys.argv[3]}.npz",**{f"{n}|{s}":x for (n,s),x in zip(jobs,R)}); run2.show(names,R,jobs,starts); print(round(time.time()-a),"s")
