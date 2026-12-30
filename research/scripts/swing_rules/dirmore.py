# Directors' buying, trade by trade against the average of the same 500 stocks on the same days. t by calendar month (trades of one month count as one).
import sys; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/swhy"); from swinglab import *; from pit import D,K,event,boss,eq
db=sys.argv[1]; L=load(db); r,night,day,G=L["r"],L["night"],L["day"],L["G"]; T,n=r.shape; days=pd.to_datetime(L["dates"]); m=L["money"]; c=L["close"]; ok=np.isfinite(c)&(c>=20)&np.isfinite(m); rk=pd.DataFrame(np.where(ok,m,np.nan)).rank(axis=1,ascending=False).to_numpy()
mask=K["director buys"]; ev=event(days,L["cols"],mask); roll=lambda x,w:pd.DataFrame(x).rolling(w,min_periods=1).sum().to_numpy(); cnt=event(days,L["cols"],mask,None)
X=D[mask].copy(); ci={s:i for i,s in enumerate(L["cols"])}; X=X[X.symbol.isin(ci)]; X["i"]=np.searchsorted(days.values,X.day.values); X["c"]=X.symbol.map(ci); X["who"]=X.acqName.str.lower().str.replace(r"[^a-z]","",regex=True).str[:14]
who={}
for i,cc,w in zip(X.i,X.c,X.who): who.setdefault(cc,[]).append((i,w))
def people(k,j): return len({w for i,w in who.get(j,[]) if k-20<=i<=k})
wk=roll(ev,5); last={}; rows=[]
for k in range(130,T-2):
    for j in np.flatnonzero((wk[k]>=1e6)&(ev[k]>0)&(rk[k]<=500)):
        if k<last.get(j,-1): continue
        last[j]=k+21; e=min(k+22,T-1); u=np.flatnonzero(rk[k]<=500); own=G[e-1,j]*night[e,j]/G[k+1,j]*(1-C)/(1+C)-1; mk=np.nanmean(np.clip(G[e-1,u]*night[e,u]/G[k+1,u]-1,-.6,1.5)); far=G[k,j]/G[max(k-21,0),j]-1; yrs=G[k-21,j]/G[k-252,j]-1 if k>=252 else np.nan
        rows.append((k,j,own,mk,rk[k,j],wk[k,j],people(k,j),far,yrs,wk[k,j]/(m[k,j]+1)))
t=pd.DataFrame(rows,columns=["k","j","own","mk","rk","val","people","far","mom","rel"]); t["ex"]=t.own+2*C-t.mk; t["mo"]=[str(days[k])[:7] for k in t.k]; t["yr"]=[str(days[k])[:4] for k in t.k]
def say(nm,z):
    if len(z)<15: print(f"  {nm:48} only {len(z)}"); return
    g=z.groupby("mo").ex.agg(["mean","size"]); w=np.sqrt(g["size"]); a=(g["mean"]*w).sum()/w.sum(); se=np.sqrt((((g["mean"]-a)*w)**2).sum())/w.sum(); y=z.groupby("yr").ex.mean()*100
    print(f"  {nm:48} {len(z):4} trades, own {z.own.mean()*100:+.2f}% net, market {z.mk.mean()*100:+.2f}%, better than the market {z.ex.mean()*100:+.2f}% (middle {z.ex.median()*100:+.2f}%), beats it {(z.ex>0).mean()*100:.0f}%, t {a/se:+.1f}, years {[round(x,1) for x in y]}")
print("=====",db); say("all: 10 lakh in a week, top 500",t); say("  top 200",t[t.rk<=200]); say("  201 to 500",t[t.rk>200]); say("  two or more people in the month",t[t.people>=2]); say("  one person",t[t.people==1]); say("  50 lakh or more",t[t.val>=5e6]); say("  1 crore or more",t[t.val>=1e7]); say("  10 to 50 lakh",t[t.val<5e6]); say("  stock fell more than 5% in the month before",t[t.far<-.05]); say("  stock -5 to +5%",t[t.far.abs()<=.05]); say("  stock rose more than 5%",t[t.far>.05]); say("  12-month rise above 0",t[t.mom>0]); say("  12-month fall",t[t.mom<=0]); say("  large against the stock's daily trade (>0.5%)",t[t.rel>.005])
t.to_pickle(f"{S}/swhy/dirtrades_{db}.pkl")
