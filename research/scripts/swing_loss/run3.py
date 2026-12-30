# third round: weights by risk with a brake that looks at the real weights; only futures stocks; no hype; no new listings; gold with a trend
import run2; from run2 import *
import inspect
src=inspect.getsource(o.book).replace("def book(","def book4(").replace("idle: np.ndarray | None = None)","idle: np.ndarray | None = None, weigh=None, real: bool = False)")
def sub(a,b):
    global src
    assert src.count(a)==1,(src.count(a),a); src=src.replace(a,b)
sub("            names, gone = (t.own if new else t.plain)(k, top), set()\n","            names, gone = (t.own if new else t.plain)(k, top), set()\n            part_of = weigh(k, names) if weigh else np.full(top, 1 / top)\n")
sub("            want[names] = f * (1 - part) / top\n","            want[names] = f * (1 - part) * part_of\n")
sub("share(swing(t.r[k - SWING_DAYS + 1:k + 1][:, names])","share(swing((t.r[k - SWING_DAYS + 1:k + 1][:, names] * part_of * top) if real else t.r[k - SWING_DAYS + 1:k + 1][:, names])")
sub("len([j for j in names if j not in gone]) / top / want.sum()","sum(p for j, p in zip(names, part_of) if j not in gone) / want.sum()")
exec(compile(src,"book4","exec"),o.__dict__)
F=pickle.load(open(S+"/twin/fo.pkl","rb")); ix={s:j for j,s in enumerate(t.names)}; FO=np.zeros(r.shape,bool); ks=sorted(F); 
for a,b in zip(ks,ks[1:]+["9999"]): i0,i1=np.searchsorted(D,a),np.searchsorted(D,b); FO[i0:i1,[ix[s] for s in F[a] if s in ix]]=True
C=np.isfinite(t.close); FIRSTDAY=np.where(C.any(0),C.argmax(0),10**9); FIRSTDAY=np.where(FIRSTDAY<=5,-10**6,FIRSTDAY)
class T3(T):
    rule=None
    def own(self,k,top=20):
        if not self.rule: return o.Tables.own(self,k,top)
        u=self.largest(k); s,_=o.score(self.r[k-o.YEAR+1:k+1][:,u]); return u[np.argsort(-np.where(self.rule(k,u),np.nan_to_num(s,nan=-9),-99),kind="stable")][:top]
t.__class__=T3
gi=np.cumprod(1+G); up=(pd.Series(gi)>pd.Series(gi).rolling(200,min_periods=100).mean()).to_numpy(); up=np.r_[True,up[:-1]]; GT=np.where(up,G,I)-np.r_[0,np.abs(np.diff(up.astype(float)))]*.0013
V3={"wild: year, real brake":dict(w=lambda k,p:inv(k,p),real=True),"wild: 60 days, real brake":dict(w=lambda k,p:inv(k,p,60),real=True),"wild: 120 days, real brake":dict(w=lambda k,p:inv(k,p,120),real=True),
 "wild: half-way, real brake":dict(w=lambda k,p:(inv(k,p)+1/len(p))/2,real=True),"wild: half-way 60, real brake":dict(w=lambda k,p:(inv(k,p,60)+1/len(p))/2,real=True),"wild: year, most 1.5x, real brake":dict(w=lambda k,p:inv(k,p,252,1.5),real=True),
 "wild: half-way":dict(w=lambda k,p:(inv(k,p)+1/len(p))/2),"wild: year":dict(w=lambda k,p:inv(k,p)),"wild: 60 days":dict(w=lambda k,p:inv(k,p,60)),
 "futures stocks only":dict(rule=lambda k,u:FO[k,u]),"no jump of 10% in 21 days":dict(rule=lambda k,u:r[k-20:k+1][:,u].max(0)<.10),"no jump of 15% in 21 days":dict(rule=lambda k,u:r[k-20:k+1][:,u].max(0)<.15),"no jump of 15% in 252 days":dict(rule=lambda k,u:r[k-251:k+1][:,u].max(0)<.15),
 "listed for 2 years":dict(rule=lambda k,u:k-FIRSTDAY[u]>=504),"listed for 3 years":dict(rule=lambda k,u:k-FIRSTDAY[u]>=756),"gold with a trend":dict(gold=GT),
 "futures and wild year":dict(rule=lambda k,u:FO[k,u],w=lambda k,p:inv(k,p),real=True)}
def one(a):
    n,s=a; v=V3.get(n,{}); t.calm=False; t.rule=v.get("rule"); kw={}
    if v.get("w"): kw=dict(weigh=v["w"],real=v.get("real",False))
    return np.mean([o.book4(t,q,True,gold=v.get("gold",G),part=.25,idle=I,**kw) for q in (s,(s+10)%21)],0)
if __name__=="__main__":
    a=time.time(); step=int(sys.argv[1]); want=sys.argv[2].split(","); names=["as now"]+[n for n in V3 if any(z in n for z in want)]; starts=list(range(0,21,step)); jobs=[(n,s) for n in names for s in starts]
    if "futures" in sys.argv[2]: ks2=range(300,len(D)-1,250); print("futures stocks among the 200 most traded:",[(D[k][:4],int(FO[k,t.largest(k)].sum())) for k in ks2]); print("of our 20:",[(D[k][:4],int(FO[k,t.own(k)].sum())) for k in ks2])
    with Pool(4) as p: R=p.map(one,jobs,chunksize=1)
    np.savez_compressed(S+f"/twin/{sys.argv[3]}.npz",**{f"{n}|{s}":x for (n,s),x in zip(jobs,R)}); run2.show(names,R,jobs,starts); print(round(time.time()-a),"s")
