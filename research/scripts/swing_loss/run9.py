import sys; import run2,run3; from run3 import *
NIGHT=np.where(np.isfinite(t.night),t.night-1,0.); DAY=np.where(np.isfinite(t.day),t.day-1,0.); rank=lambda v:np.argsort(np.argsort(v,kind="stable"),kind="stable")/len(v)
class T9(T3):
    mode9=None
    def own(self,k,top=20):
        m=self.mode9
        if not m: return o.Tables.own(self,k,top)
        u=self.largest(k); w=slice(k-o.YEAR+1,k+1); live=np.nan_to_num(o.score(self.r[w][:,u])[0],nan=-9)
        if m=="day only": s=np.nan_to_num(o.score(DAY[w][:,u])[0],nan=-9)
        elif m=="night only": s=np.nan_to_num(o.score(NIGHT[w][:,u])[0],nan=-9)
        elif m=="live and day": s=rank(live)+rank(np.nan_to_num(o.score(DAY[w][:,u])[0],nan=-9))
        elif m=="live and night": s=rank(live)+rank(np.nan_to_num(o.score(NIGHT[w][:,u])[0],nan=-9))
        else:
            q=np.argsort(-live,kind="stable"); n=int(m.split()[-1]); best=q[:n]; day=np.log1p(np.clip(DAY[w][:,u[best]],-.9,None)).sum(0); hype=np.log1p(np.clip(NIGHT[w][:,u[best]],-.9,None)).sum(0)-day; bad=set(best[np.argsort(-hype,kind="stable")[:n//4]]); return u[np.array([j for j in q if j not in bad][:top])]
        return u[np.argsort(-s,kind="stable")][:top]
t.__class__=T9; V9=["day only","night only","live and day","live and night","no hype of 40","no hype of 30"]
def one(a):
    n,s=a; t.calm=False; t.rule=None; t.mode9=None if n=="as now" else n
    return np.mean([o.book4(t,q,True,gold=G,part=.25,idle=I) for q in (s,(s+10)%21)],0)
if __name__=="__main__":
    a=time.time(); step=int(sys.argv[1]); names=["as now"]+V9; starts=list(range(0,21,step)); jobs=[(n,s) for n in names for s in starts]
    with Pool(4) as p: R=p.map(one,jobs,chunksize=1)
    run2.show(names,R,jobs,starts); print(round(time.time()-a),"s")
