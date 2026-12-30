# Each fact alone: does it rank the next weeks? Correlation of ranks each day (Newey-West t), and the best fifth against all, top 200 and top 500. Bought at the close of the day after.
import sys; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/swhy"); from swinglab import *; from pit import nw; import fund
db=sys.argv[1]; L=load(db); t=fund.table(); f=fund.facts(t); P=fund.panel(f,L["dates"],L["cols"],L["G"],L["close"]); T,n=L["r"].shape; m=L["money"]; c=L["close"]; ok=np.isfinite(c)&(c>=20)&np.isfinite(m); rk=pd.DataFrame(np.where(ok,m,np.nan)).rank(axis=1,ascending=False).to_numpy(); G=L["G"]; yr=np.array([int(str(d)[:4]) for d in L["dates"]])
from feat import other_facts
P["reaction"]=other_facts(L)["reaction"]; P["momentum"]=np.full((T,n),np.nan); P["momentum"][252:]=G[231:-21]/G[:-252]-1
print("=====",db,len(t),"filings"); 
for top in(200,):
    U=rk<=top; cover=np.array([(np.isfinite(P["sales_g"])&U)[k].sum() for k in range(T)]); start=max(260,int(np.argmax(cover>=top*.5)) if (cover>=top*.5).any() else T); print(f"-- top {top}, from {str(L['dates'][min(start,T-1)])[:10]}, known sales growth {cover[start:].mean():.0f} stocks")
    if start>T-150: continue
    for nm,x in P.items():
        s=f"  {nm:15}"
        for h in(10,21,63):
            F=np.full((T,n),np.nan); F[:T-1-h]=G[1+h:]/G[1:T-h]-1; F=np.where(U,np.clip(F,-.6,1.5),np.nan); ic=np.full(T,np.nan); up=np.full(T,np.nan); lo=np.full(T,np.nan)
            for k in range(start,T-1-h):
                g=np.isfinite(F[k])&np.isfinite(x[k])
                if g.sum()<60: continue
                a=pd.Series(x[k,g]).rank().to_numpy(); b=pd.Series(F[k,g]).rank().to_numpy(); 
                if a.std()==0: continue
                ic[k]=np.corrcoef(a,b)[0,1]; q=a/g.sum(); al=np.nanmean(F[k]); up[k]=F[k,g][q>.8].mean()-al if (q>.8).any() else np.nan; lo[k]=F[k,g][q<=.2].mean()-al if (q<=.2).any() else np.nan
            o=np.isfinite(ic); y=[round(float(np.nanmean(ic[o&(yr==j)])*100)) for j in np.unique(yr[o])]
            s+=f" | {h:2}d link {np.nanmean(ic)*100:+.1f} t {nw(ic,h):+.1f} best fifth {np.nanmean(up)*100:+.2f}% t {nw(up,h):+.1f} worst {np.nanmean(lo)*100:+.2f}% t {nw(lo,h):+.1f}"+(f" {y}" if h==21 else "")
        print(s,flush=True)
