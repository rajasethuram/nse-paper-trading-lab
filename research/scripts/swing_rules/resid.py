# "Strength beyond the market": how much a stock rose on its own over the year (its rise minus its usual share of the market's rise), measured against its own noise. Many settings, to see whether the result hangs on one choice.
import sys; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/swhy"); from swinglab import *; from multiprocessing import Pool
db=sys.argv[1]; L=load(db); T,n=L["r"].shape; r_=L["r"]; G=L["G"]; k0=260; ST=[int(x) for x in (sys.argv[2] if len(sys.argv)>2 else "0,5,10,15").split(",")]
import improve as I
def own(k,u,far=252,skip=21,market="equal",scale=1.0,wide=None):
    v=u if wide is None else universe(L,k,wide); a,b=k-far+1,k-skip+1; x=r_[a:b][:,u]; m=r_[a:b][:,v].mean(1) if market=="equal" else (r_[a:b][:,v]*L["money"][k,v]).sum(1)/L["money"][k,v].sum()
    mm=m-m.mean(); be=(x*mm[:,None]).sum(0)/(mm**2).sum(); al=x.mean(0)-be*m.mean(); e=x-al-np.outer(m,be); return al/(e.std(0)+1e-9)**scale
def pickown(top=20,uni=200,**kw): 
    def f(k,held): u=universe(L,k,uni); return u[np.argsort(-np.nan_to_num(own(k,u,**kw),nan=-9),kind="stable")][:top]
    return f
def pickplain(top=20,uni=200):
    def f(k,held): u=universe(L,k,uni); return u[np.argsort(-mom(L,k,u),kind="stable")][:top]
    return f
V={"plain, 20 of 200":(pickplain(),20),"OWN STRENGTH, 20 of 200":(pickown(),20),"market weighted by trading":(pickown(market="big"),20),"market = 500 stocks":(pickown(wide=500),20),"not divided by its noise":(pickown(scale=0.),20),"half divided":(pickown(scale=.5),20),
"9 months":(pickown(far=189),20),"6 months":(pickown(far=126),20),"18 months":(pickown(far=378),20),"last month too":(pickown(skip=0),20),"without the last 2 months":(pickown(skip=42),20),
"plain, 10 of 200":(pickplain(10),10),"own, 10 of 200":(pickown(10),10),"plain, 30 of 200":(pickplain(30),30),"own, 30 of 200":(pickown(30),30),"plain, 20 of 100":(pickplain(20,100),20),"own, 20 of 100":(pickown(20,100),20),"plain, 20 of 300":(pickplain(20,300),20),"own, 20 of 300":(pickown(20,300),20),"plain, 20 of 500":(pickplain(20,500),20),"own, 20 of 500":(pickown(20,500),20)}
def run(a): nm,s,cyc=a; f,top=V[nm]; return I.book2(f,s,cyc,top)
def alpha(y,x): 
    X=np.c_[np.ones(len(x)),x]; b=np.linalg.lstsq(X,y,rcond=None)[0]; e=y-X@b; se=np.sqrt(e.var()*np.linalg.inv(X.T@X)[0,0]); return b[0]*250*100,b[0]/se
if __name__=="__main__":
    print("=====",db,str(L["dates"][k0+21])[:10],"to",str(L["dates"][-1])[:10]); f1=k0+21; M={}; names=list(V) if len(sys.argv)<4 else list(V)[:int(sys.argv[3])]
    with Pool(4) as q:
        z=q.map(run,[(nm,s,21) for nm in names for s in ST],chunksize=1)
        for i,nm in enumerate(names):
            X=np.array([a for a,_ in z[i*len(ST):(i+1)*len(ST)]]); base=None
            if nm.startswith("own,"): base=M[nm.replace("own","plain")]
            elif not nm.startswith("plain"): base=M["plain, 20 of 200"]
            m=show(nm,L,X,f1,base); M[nm]=m
            if base is not None: a,t=alpha(m,base); c,u=alpha(base,m); print(f"        beyond the plain rule {a:+.1f} points a year t {t:+.1f}; the plain rule beyond this one {c:+.1f} t {u:+.1f}",flush=True)
