# (h) what does a stock do after its first day in futures and options?
import sys; MODE=sys.argv[1]; STEP=int(sys.argv[2]) if len(sys.argv)>2 else 1; import run2,run3; from run3 import *
import pickle
X=pickle.load(open(S+"/twin/fostart.pkl","rb")); ix={n:i for i,n in enumerate(t.names)}; pos={str(d):i for i,d in enumerate(D)}; NI=np.where(np.isfinite(t.night),t.night-1,0.); DA=np.where(np.isfinite(t.day),t.day-1,0.); R0=np.nan_to_num(t.r)
E=[(ix[w],pos[d]) for w,_,d,_ in X if w in ix and d in pos and pos[d]>=260]
def tt(v): v=np.array(v); return v.mean()/(v.std(ddof=1)+1e-12)*len(v)**.5
def study():
    rows=[]
    for j,k in E:
        u=t.largest(k-1); full=k+63<len(D); m=lambda a,b:np.prod(1+R0[a:b][:,u].mean(1))-1
        own=lambda a,b:(np.prod(1+R0[a:b,j])-1)-m(a,b)
        s=np.nan_to_num(o.score(R0[k-o.YEAR:k][:,u])[0],nan=-9); rk=int((s>s[list(u).index(j)]).sum())+1 if j in set(u) else 999
        day0=DA[k,j]-DA[k,u].mean(); night0=NI[k,j]-NI[k,u].mean(); f=lambda h:((1+DA[k,j])*np.prod(1+R0[k+1:k+h,j])-1)-((1+DA[k,u].mean())*np.prod(1+R0[k+1:k+h][:,u].mean(1))-1) if k+h<=len(D) else np.nan
        rows.append((D[k],t.names[j],rk,own(k-21,k),night0,day0,f(5),f(10),f(21),f(42),f(63)))
    d=np.array([x[0] for x in rows]); V=np.array([x[3:] for x in rows],float); rk=np.array([x[2] for x in rows]); H=["21 before","night into","first day","5 days","10 days","21 DAYS","42 days","63 days"]
    def show(name,w):
        for h,lab in ((w,"all"),(w&(d<"2016-07"),"to 6.2016"),(w&(d>="2016-07"),"since")):
            if h.sum()<5: print(f"{name} {lab}: only {h.sum()}"); continue
            # stocks that start on the same day count as one event for the careful t
            out=[]
            for c in range(V.shape[1]):
                v=V[h,c]; ok=np.isfinite(v); g={}
                for dd,x in zip(d[h][ok],v[ok]): g.setdefault(dd,[]).append(x)
                gg=[np.mean(x) for x in g.values()]; out.append(f"{H[c]} {v[ok].mean()*100:+.1f}% (t {tt(v[ok]):+.1f}, by day {tt(gg) if len(gg)>2 else 0:+.1f}, below {np.mean(v[ok]<0)*100:.0f}%)")
            print(f"{name}, {lab}: {h.sum()} starts on {len(set(d[h]))} days | "+" | ".join(out))
    show("ALL",np.ones(len(d),bool)); show("STRONG rank 1-35",rk<=35); show("rank 1-20",rk<=20); show("rank 36-100",(rk>35)&(rk<=100)); show("not strong",rk>100)
    s=[x for x in rows if x[2]<=35]; print("the strong ones:",[(x[0],x[1],x[2],f"{x[5]*100:+.0f}",f"{x[8]*100:+.0f}") for x in s][-60:])
if __name__=="__main__":
    a=time.time() if "time" in globals() else 0
    study()
