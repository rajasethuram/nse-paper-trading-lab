import sys,os; os.environ.setdefault("TABLE","crash"); WHICH="x"; sys.argv=["brake.py","own0"]; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/swhy"); from brake import *
nif=pd.read_pickle(S+"/swhy/nifty_long.pkl").reindex([str(x)[:10] for x in L["dates"]]).ffill(); NUP=~(nif<nif.rolling(200,min_periods=150).mean()).to_numpy()
def book5(pick,start,frac,check=5,cycle=21,top=20,first=k0,stop=.25,step=.1,band=0.,trim=True):
    """band: a kept stock is only traded when it is further than this share away from its target."""
    r,night,day=L["r"],L["night"],L["day"]; out=np.zeros(T); w=np.zeros(n); cash=1.0; p=None; now=1.0; sell=set(); ref=first; gone=set(); orders=scal=0; spent=0.; inv=[]
    for k in range(first+start,T-1):
        s=k-first-start; due=s%cycle==0; look=due or s%check==0
        if due: p=pick(k,None); gone=set()
        f=frac(k,p) if look else now
        if not due and abs(f-now)<step and not sell: new=w*(1+r[k+1]); a=new.sum()+cash; out[k+1]=a/(w.sum()+cash)-1; w=new
        else:
            change=due or abs(f-now)>=step; tot=w.sum()+cash; w=w/tot; cash=cash/tot; held=w*night[k+1]; opened=held.sum()+cash; held/=opened; cash/=opened
            if due:
                want=np.zeros(n); want[p]=f/top; kept=(held>1e-9)&(want>0)
                near=kept&(np.abs(held/np.where(want>0,want,1)-1)<=band); want=np.where(near,held,want)
            elif change:
                want=held.copy()
                for j in sell: want[j]=0
                live=[j for j in p if j not in gone and j not in sell]
                if want.sum()>1e-6: want=want*(f*len(live)/top/want.sum())
                else: want=np.zeros(n); want[live]=f/top
                scal+=1
            else: want=held.copy()
            for j in sell:
                if not due: want[j]=0; gone.add(j)
            keep=np.minimum(held,want); sold=held-keep; cash+=sold.sum()*(1-C); grown=keep*day[k+1]; val=grown.sum()+cash; buy=np.maximum(want*val-grown,0) if change else np.zeros(n)
            if due: buy=np.where(near,0,buy)
            buy=np.where(want>0,buy,0); need=buy.sum()*(1+C); g=min(1,cash/need) if need>0 else 0; buy*=g; cash-=buy.sum()*(1+C); w=grown+buy; out[k+1]=opened*(w.sum()+cash)-1; sell=set(); orders+=int((sold>1e-4).sum()+(buy>1e-4).sum()); spent+=sold.sum()+buy.sum()
            if due: ref=k+1
            if change: now=f
        inv.append(w.sum()/(w.sum()+cash))
        if stop: sell={j for j in np.flatnonzero(w>1e-9) if G[k+1,j]/G[ref,j]-1<=-stop and k+1>ref}
    y=(T-1-first-start)/250; return out,(orders/y,scal/y,spent/y,float(np.mean(inv)))
OWN0=pickown(skip=0); ONE=lambda k,p:1.
def br(up=UP200,tgt=.25,win=60,low=.5): v=vol(tgt,win); return lambda k,p:v(k,p)*(1. if up[k] else low)
V5={"plain":(pickplain(),ONE,{}),"LIVE":(OWN0,br(NUP),dict(band=.25,step=.2)),"LIVE without a stop":(OWN0,br(NUP),dict(band=.25,step=.2,stop=None)),"LIVE, 15% stop":(OWN0,br(NUP),dict(band=.25,step=.2,stop=.15)),"LIVE, 20% stop":(OWN0,br(NUP),dict(band=.25,step=.2,stop=.20)),"LIVE, last month left out":(pickown(),br(NUP),dict(band=.25,step=.2)),"LIVE, 10 stocks":(pickown(10,skip=0),br(NUP),dict(band=.25,step=.2,top=10)),"LIVE, 30 stocks":(pickown(30,skip=0),br(NUP),dict(band=.25,step=.2,top=30)),"LIVE, best 300":(pickown(20,300,skip=0),br(NUP),dict(band=.25,step=.2)),"LIVE, swings 20%":(OWN0,br(NUP,.2),dict(band=.25,step=.2)),"LIVE, swings 30%":(OWN0,br(NUP,.3),dict(band=.25,step=.2)),"LIVE, none when weak":(OWN0,br(NUP,low=0.),dict(band=.25,step=.2)),"plain (live until now)":(pickplain(),ONE,{}),"NEW as tested":(OWN0,br(),{}),"NEW, Nifty as the signal":(OWN0,br(NUP),{}),"both must be weak":(OWN0,br(UP200|NUP),{}),"either one is weak":(OWN0,br(UP200&NUP),{}),
"NEW, band 25%":(OWN0,br(),dict(band=.25)),"NEW, band 50%":(OWN0,br(),dict(band=.5)),"NEW, step 20 points":(OWN0,br(),dict(step=.2)),"NEW, band 25% step 20":(OWN0,br(),dict(band=.25,step=.2)),"NEW, band 25% step 15":(OWN0,br(),dict(band=.25,step=.15)),"NEW, checked every 10":(OWN0,br(),dict(check=10,band=.25)),"NEW, no brake band 25%":(OWN0,ONE,dict(band=.25))}
if os.environ.get("PICK"): V5=dict((k,V5[k]) for k in V5 if any((x==k) if x[-1]!="*" else k.startswith(x[:-1]) for x in os.environ["PICK"].split("|")))
def go5(a): nm,s=a; p,f,kw=V5[nm]; return book5(p,s,f,**kw)
if __name__=="__main__":
    ST=[0,5,10,15]
    with Pool(4) as q: z=q.map(go5,[(nm,s) for nm in V5 for s in ST],chunksize=1)
    R={}; I2={}
    for i,nm in enumerate(V5): X=np.array([a for a,_ in z[i*4:i*4+4]]); R[nm]=(X[:2]+X[2:])/2; I2[nm]=np.mean([b for _,b in z[i*4:i*4+4]],0)
    pickle.dump((R,np.array([str(x)[:10] for x in L["dates"]])),open(f"{S}/swhy/final2{os.environ.get('OUT','')}.pkl","wb"))
    for nm,x in I2.items(): print(f"{nm:30} orders a year per half {x[0]:.0f}, rescaled {x[1]:.1f} times a year, traded {x[2]*100:.0f}% of the money, invested on average {x[3]*100:.0f}%")
