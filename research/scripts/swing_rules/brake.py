import sys; WHICH=sys.argv[1] if len(sys.argv)>1 else "own"; import os; sys.argv=["resid.py",os.environ.get("TABLE","long")]; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/swhy"); from resid import *; import pickle
def market():
    # each day's average return of the 200 most traded stocks known the day before
    m=L["money"]; rk=pd.DataFrame(np.where(np.isfinite(L["close"]),m,np.nan)).rank(axis=1,ascending=False).to_numpy(); big=np.vstack([np.zeros((1,n),bool),rk[:-1]<=200]); x=np.where(big,r_,np.nan); return np.nan_to_num(np.nanmean(x,1))
MK=market(); IX=np.cumprod(1+MK); A200=pd.Series(IX).rolling(200,min_periods=150).mean().to_numpy(); UP200=~(IX<A200); UP12=np.r_[np.ones(252,bool),IX[252:]>=IX[:-252]]
def book3(pick,start,frac,check=21,cycle=21,top=20,first=k0):
    """frac(k, picks) -> share of the money that may be invested; looked at every `check` sessions, stocks are chosen every `cycle`."""
    r,night,day=L["r"],L["night"],L["day"]; out=np.zeros(T); w=np.zeros(n); cash=1.0; p=None; now=1.0; spent=0.
    for k in range(first+start,T-1):
        s=k-first-start; due=s%cycle==0; look=due or s%check==0
        if due: p=pick(k,None)
        f=frac(k,p) if look else now
        if not due and abs(f-now)<.1: new=w*(1+r[k+1]); a=new.sum()+cash; out[k+1]=a/(w.sum()+cash)-1; w=new; continue
        tot=w.sum()+cash; w=w/tot; cash=cash/tot; held=w*night[k+1]; opened=held.sum()+cash; held/=opened; cash/=opened
        if due: want=np.zeros(n); want[p]=f/top
        else: want=held*(f/max(held.sum(),1e-9)) if held.sum()>1e-6 else np.where(np.isin(np.arange(n),p),f/top,0)
        keep=np.minimum(held,want); sold=held-keep; cash+=sold.sum()*(1-C); grown=keep*day[k+1]; val=grown.sum()+cash; buy=np.maximum(want*val-grown,0); buy=np.where(want>0,buy,0); need=buy.sum()*(1+C); g=min(1,cash/need) if need>0 else 0; buy*=g; cash-=buy.sum()*(1+C); w=grown+buy; out[k+1]=opened*(w.sum()+cash)-1; now=f; spent+=buy.sum()+sold.sum()
    return out
VOL=lambda k,p:min(1.,.25/max(r_[k-59:k+1][:,p].mean(1).std()*250**.5,.05))
F={"no brake":(lambda k,p:1.,21),"below 200-day: half, at decisions":(lambda k,p:1. if UP200[k] else .5,21),"below 200-day: none, at decisions":(lambda k,p:1. if UP200[k] else 0.,21),"below 200-day: half, every 5 days":(lambda k,p:1. if UP200[k] else .5,5),"below 200-day: none, every 5 days":(lambda k,p:1. if UP200[k] else 0.,5),
"below 200-day: half, daily":(lambda k,p:1. if UP200[k] else .5,1),"below 200-day: none, daily":(lambda k,p:1. if UP200[k] else 0.,1),"lower than a year ago: half":(lambda k,p:1. if UP12[k] else .5,21),"lower than a year ago: none":(lambda k,p:1. if UP12[k] else 0.,21),"money by the swings, at decisions":(VOL,21),"money by the swings, every 5 days":(VOL,5)}
UPM={m:~(IX<pd.Series(IX).rolling(m,min_periods=int(m*.75)).mean().to_numpy()) for m in(100,150,200,250)}
def vol(tgt,win): return lambda k,p:min(1.,tgt/max(r_[k-win+1:k+1][:,p].mean(1).std()*250**.5,.05))
def both(tgt=.25,win=60,ma=200,low=.5): v=vol(tgt,win); return lambda k,p:v(k,p)*(1. if UPM[ma][k] else low)
if WHICH.endswith("+"): F={"no brake":(lambda k,p:1.,21),"swings 25%, half below 200 (weekly)":(both(),5),"the same, daily":(both(),1),"the same, at decisions only":(both(),21),"swings 25%, none below 200 (weekly)":(both(low=0.),5),"swings 20%, half":(both(.20),5),"swings 30%, half":(both(.30),5),"swings 40%, half":(both(.40),5),"swings of 120 days, half":(both(win=120),5),"swings of 30 days, half":(both(win=30),5),"half below 150":(both(ma=150),5),"half below 250":(both(ma=250),5),"half below 100":(both(ma=100),5)}
P0={"plain":pickplain(),"own":pickown(),"own0":pickown(skip=0)}
def go(a): b,f,s=a; return book3(P0[b],s,*F[f])
if __name__=="__main__":
    b=WHICH.rstrip("+"); ST=[0,4,8,12,16]
    with Pool(4) as q: z=q.map(go,[(b,f,s) for f in F for s in ST],chunksize=1)
    R={("plain" if i==0 else f):np.array(z[i*len(ST):(i+1)*len(ST)]) for i,f in enumerate(F)}; b=b+("p" if WHICH.endswith("+") else ""); pickle.dump((R,np.array([str(x)[:10] for x in L["dates"]])),open(f"{S}/swhy/brake_{b}.pkl","wb")); print("saved",len(R))
