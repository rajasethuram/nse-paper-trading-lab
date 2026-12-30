# The live form: two halves ten sessions apart, 25% stop since the half's last decision, sales at the open, buys at the close, all charges.
import sys; WHICH="x"; sys.argv=["brake.py","own0"]; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/swhy"); from brake import *
def book4(pick,start,frac,check=5,cycle=21,top=20,first=k0,stop=None,count=None):
    r,night,day=L["r"],L["night"],L["day"]; out=np.zeros(T); w=np.zeros(n); cash=1.0; p=None; now=1.0; sell=set(); ref=k0; gone=set()
    for k in range(first+start,T-1):
        s=k-first-start; due=s%cycle==0; look=due or s%check==0
        if due: p=pick(k,None); gone=set()
        f=frac(k,p) if look else now
        if not due and abs(f-now)<.1 and not sell: new=w*(1+r[k+1]); a=new.sum()+cash; out[k+1]=a/(w.sum()+cash)-1; w=new
        else:
            change=due or abs(f-now)>=.1; tot=w.sum()+cash; w=w/tot; cash=cash/tot; held=w*night[k+1]; opened=held.sum()+cash; held/=opened; cash/=opened
            if due: want=np.zeros(n); want[p]=f/top
            elif change:
                want=held.copy()
                for j in sell: want[j]=0
                live=[j for j in p if j not in gone and j not in sell]
                if want.sum()>1e-6: want=want*(f*len(live)/top/want.sum())
                else: want=np.zeros(n); want[live]=f/top
            else: want=held.copy()
            for j in sell:
                if not due: want[j]=0; gone.add(j)
            if count is not None: count.append((k,len(sell),due))
            keep=np.minimum(held,want); sold=held-keep; cash+=sold.sum()*(1-C); grown=keep*day[k+1]; val=grown.sum()+cash; buy=np.maximum(want*val-grown,0) if change else np.zeros(n); buy=np.where(want>0,buy,0); need=buy.sum()*(1+C); g=min(1,cash/need) if need>0 else 0; buy*=g; cash-=buy.sum()*(1+C); w=grown+buy; out[k+1]=opened*(w.sum()+cash)-1; sell=set()
            if due: ref=k+1
            if change: now=f
        if stop: sell={j for j in np.flatnonzero(w>1e-9) if G[k+1,j]/G[ref,j]-1<=-stop and k+1>ref}
    return out
ONE=lambda k,p:1.; BR=both()
def calm(k,h): u=universe(L,k); w=pd.DataFrame(r_[k-125:k+1][:,u]).std().to_numpy(); g=w<=np.nanquantile(w,2/3); u=u[g]; return u[np.argsort(-mom(L,k,u),kind="stable")][:20]
V4={"plain":(pickplain(),ONE,.25),"NEW (own strength, two brakes, 25% stop)":(pickown(skip=0),BR,.25),"NEW without a stop":(pickown(skip=0),BR,None),"NEW with a 20% stop":(pickown(skip=0),BR,.20),"NEW with a 35% stop":(pickown(skip=0),BR,.35),"NEW, skipping the last month":(pickown(),BR,.25),"own strength, stop, no brake":(pickown(skip=0),ONE,.25),"plain with the two brakes":(pickplain(),BR,.25),"calm stocks, plain":(calm,ONE,.25)}
def go4(a): nm,s=a; p,f,st=V4[nm]; return book4(p,s,f,stop=st)
if os.environ.get("ONLY"): V4={k:V4[k] for k in list(V4) if k in ("plain","NEW (own strength, two brakes, 25% stop)","NEW, skipping the last month","own strength, stop, no brake","calm stocks, plain")}
if __name__=="__main__":
    ST=[0,3,6,9,10,13,16,19]
    with Pool(4) as q: z=q.map(go4,[(nm,s) for nm in V4 for s in ST],chunksize=1)
    R={}
    for i,nm in enumerate(V4): X=np.array(z[i*len(ST):(i+1)*len(ST)]); R[nm]=(X[:4]+X[4:])/2
    pickle.dump((R,np.array([str(x)[:10] for x in L["dates"]])),open(f"{S}/swhy/final20{os.environ.get('OUT','')}.pkl","wb")); print("saved",len(R),"half invested or less now?",UP200[-1],"index",round(IX[-1]/A200[-1]-1,3))
