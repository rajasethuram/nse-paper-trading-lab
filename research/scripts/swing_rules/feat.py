# All facts for a swing decision, as ranks inside the 200 most traded stocks of that evening (0 = middle, missing = 0). Saved for every session of both periods.
import sys; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/swhy"); from swinglab import *; import fund; from pit import D,K,event
def small(L):
    """Only the stocks that were ever among the 230 most traded: smaller tables, same choices."""
    c,m=L["close"],L["money"]; ok=np.isfinite(c)&(c>=20)&np.isfinite(m); rk=pd.DataFrame(np.where(ok,m,np.nan)).rank(axis=1,ascending=False).to_numpy(); keep=(rk<=230).any(0); return {k:(v[:,keep] if isinstance(v,np.ndarray) and v.ndim==2 else v) for k,v in L.items()}|{"cols":[s for s,x in zip(L["cols"],keep) if x]}
def price_facts(L):
    r,G,night,day=L["r"],L["G"],L["night"]-1,L["day"]-1; df=pd.DataFrame; T,n=r.shape; lg=np.log1p(np.clip(r,-.9,3)); roll=lambda x,w,f,mp=None:getattr(df(x).rolling(w,min_periods=mp or int(w*.8)),f)().to_numpy(); lag=lambda x,k:np.vstack([np.full((k,n),np.nan),x[:-k]]); P={}
    P["mom12"]=lag(G,21)/lag(G,252)-1; P["mom6"]=lag(G,21)/lag(G,126)-1; P["mom3"]=lag(G,5)/lag(G,63)-1; P["month"]=G/lag(G,21)-1; P["week"]=G/lag(G,5)-1; P["mom_old"]=lag(G,126)/lag(G,252)-1
    P["high52"]=G/roll(G,252,"max"); P["wild126"]=roll(r,126,"std"); P["wild21"]=roll(r,21,"std"); P["smooth"]=roll((r>0).astype(float),252,"mean")-roll((r<0).astype(float),252,"mean"); P["biggest"]=roll(r,21,"max"); P["smallest"]=roll(r,21,"min")
    nl,dl=np.log1p(np.clip(night,-.5,.5)),np.log1p(np.clip(day,-.5,.5)); P["night_mom"]=roll(nl,126,"sum"); P["day_mom"]=roll(dl,126,"sum"); P["night_month"]=roll(nl,21,"sum")
    m=L["money"]; t=L.get("turn"); 
    if t is not None: P["trade_up"]=roll(t,21,"mean")/roll(t,126,"mean"); P["trade_week"]=roll(t,5,"mean")/roll(t,63,"mean")
    P["size"]=m; mk=np.nanmean(np.where(np.isfinite(L["close"]),np.clip(r,-.3,.3),np.nan),1,keepdims=True); cov=roll(r*mk,126,"mean")-roll(r,126,"mean")*roll(mk*np.ones((1,n)),126,"mean"); var=roll(mk*np.ones((1,n)),126,"var"); P["beta"]=cov/var; P["mom_risk"]=P["mom12"]/P["wild126"]
    return P
def other_facts(L):
    days=pd.to_datetime(L["dates"]); T,n=L["r"].shape; roll=lambda x,w:df(x).rolling(w,min_periods=1).sum().to_numpy(); df=pd.DataFrame; P={}
    e=lambda k,by="val":event(days,L["cols"],K[k],by)
    P["boss_buys"]=np.log1p(roll(e("director buys"),21)/1e5); P["boss_buys_q"]=np.log1p(roll(e("director buys"),63)/1e5); P["boss_sells"]=np.log1p(roll(e("director sells"),63)/1e5); P["owner_buys"]=np.log1p(roll(e("promoter buys"),63)/1e5); P["owner_sells"]=np.log1p(roll(e("promoter sells"),63)/1e5); P["seized"]=roll(e("pledge seized",None),63); P["pledged"]=roll(e("pledge made",None),63)-roll(e("pledge freed",None),63)
    E=pd.read_pickle(S+"/ins/list.pkl"); E=E[(E["lag"]>3)&(E["lag"]<100)].sort_values("when").drop_duplicates(["symbol","q"]); ci={s:i for i,s in enumerate(L["cols"])}; E=E[E.symbol.isin(ci)]; i=np.searchsorted(days.values,pd.to_datetime((E.when+pd.Timedelta(hours=8.5)).dt.date).values); c=E.symbol.map(ci).to_numpy(); r=L["r"]; mk=np.array([np.clip(r[k,universe(L,k)],-.3,.3).mean() if k>=126 else 0 for k in range(T)]); m=(i>=126)&(i<T-2); i,c=i[m],c[m]
    x=(1+r[i,c])*(1+r[i+1,c])/((1+mk[i])*(1+mk[i+1]))-1; a=np.full((T,n),np.nan); a[i+1,c]=x; P["reaction"]=df(a).ffill(limit=70).to_numpy(); g=np.full((T,n),np.nan); g[i+1,c]=i+1; P["days_since"]=np.arange(T)[:,None]-df(g).ffill(limit=90).to_numpy(); return P
def build(db):
    ret,turn,opn,cls=pickle.load(open(f"{S}/swhy/wide_{db}.pkl","rb")); L=load(db); L["turn"]=turn.to_numpy(); L=small(L); f=fund.facts(fund.table()); P=price_facts(L)|other_facts(L)|{"b_"+k:v for k,v in fund.panel(f,L["dates"],L["cols"],L["G"],L["close"]).items()}; T,n=L["r"].shape; names=list(P); X=np.zeros((T,200,len(names)),np.float32); u=np.full((T,200),-1,np.int32)
    for k in range(260,T):
        v=universe(L,k); u[k,:len(v)]=v
        for a,nm in enumerate(names):
            x=P[nm][k,v]; g=np.isfinite(x)
            if g.sum()<20: continue
            q=pd.Series(x[g]).rank().to_numpy(); X[k,np.flatnonzero(g),a]=(q-.5)/g.sum()-.5
    return dict(names=names,X=X,u=u,G=L["G"],r=L["r"],night=L["night"],day=L["day"],close=L["close"],money=L["money"],dates=L["dates"],cols=L["cols"])
if __name__=="__main__":
    import time; t=time.time(); R=build(sys.argv[1]); pickle.dump(R,open(f"{S}/swhy/feat_{sys.argv[1]}.pkl","wb")); print(sys.argv[1],R["X"].shape,len(R["cols"]),round(time.time()-t),"s"); k=len(R["dates"])-30; print({n:round(float((R["X"][k,:,a]!=0).mean()),2) for a,n in enumerate(R["names"])})
