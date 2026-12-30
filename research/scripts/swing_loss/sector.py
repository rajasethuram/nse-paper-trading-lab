import sys; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/twin")
import warnings; warnings.filterwarnings("ignore")
from base import *
from tradelab import day_facts
W,N=load(); Q=W[0].astype(float); T=W[1].fillna(0).astype(float); D=np.array(Q.index).astype(str); g=day_facts.industry(); J={"Finance":"Financial Services","Banks":"Financial Services","Computers - Software":"Information Technology","Pharmaceuticals":"Healthcare","Auto Ancillaries":"Automobile and Auto Components","Automobile":"Automobile and Auto Components","Steel And Steel Products":"Metals & Mining","Electrical Equipment":"Capital Goods","Engineering":"Capital Goods","Food And Food Processing":"Fast Moving Consumer Goods","Sugar":"Fast Moving Consumer Goods","Hotels":"Consumer Services","Cement And Cement Products":"Construction Materials","Travel And Transport":"Services"}; g={k:("Textiles" if str(v).startswith("Textile") else J.get(v,v)) for k,v in g.items()}; Q=Q.where(Q.abs()<.35)
rk=T.rolling(126,min_periods=60).mean().rank(axis=1,ascending=False).shift(1); ok=(rk<=500)&Q.notna()
ind=pd.Series({c:g.get(c) for c in Q.columns}); names=[k for k,v in ind.value_counts().items() if v>=12 and k not in ('Trading','Packaging','Plastic And Plastic Products','Paper And Paper Products')]
R=pd.DataFrame({k:Q[ind.index[ind==k]].where(ok).mean(axis=1).where(ok[ind.index[ind==k]].sum(axis=1)>=4) for k in names}); R=R[D>="2007-01-01"]; d=np.array(R.index).astype(str)
P=(1+R.fillna(0)).cumprod().where(R.notna()); rel=R.sub(R.mean(axis=1),axis=0); print("sectors",len(names),names,"mapped share of 500",round(float((ok&ind.notna().to_numpy()).sum().sum()/ok.sum().sum()),2))
pd.to_pickle((R,P),__import__("os").environ["LAB_TESTS"]+"/twin/sector.pkl"); half=np.searchsorted(d,"2016-07-01"); v=P.to_numpy(); n=len(d)
def tt(x): x=np.array(x); return f"{x.mean()*100:+.2f}% t={x.mean()/x.std(ddof=1)*len(x)**.5:+.1f} beat {np.mean(x>0):.0%} n={len(x)}"
print("\n1 MOMENTUM: next return of the 3 strongest (and 3 weakest) minus average sector")
for L in (5,21,63,126,250):
    for H in (20,60):
        for side in ("strong","weak"):
            out=[[],[]]
            for i in range(255,n-H,H):
                a=v[i]/v[i-L]-1; b=v[i+H]/v[i]-1; q=np.isfinite(a)&np.isfinite(b)
                if q.sum()<8: continue
                o_=np.argsort(np.where(q,a,np.nan)); o_=o_[:q.sum()]; pick=o_[-3:] if side=="strong" else o_[:3]; out[int(i>=half)].append(b[pick].mean()-b[q].mean())
            print(f"  last {L:3} days, next {H}, {side:6}: {tt(out[0])} | {tt(out[1])} | both {tt(out[0]+out[1])}")
print("\n2 CALENDAR"); M=((1+R.fillna(0)).groupby([x[:7] for x in d]).prod()-1); M=M.sub(M.mean(axis=1),axis=0); mm=np.array([int(x[5:]) for x in M.index]); first=np.array([x<"2016-07" for x in M.index])
a=pd.DataFrame({m:M[first&(mm==m)].mean() for m in range(1,13)}); b=pd.DataFrame({m:M[~first&(mm==m)].mean() for m in range(1,13)}); print("  same sector and month, first against second period: correlation",round(float(np.corrcoef(a.to_numpy().ravel(),b.to_numpy().ravel())[0,1]),2),"cells",a.size)
top=a.stack().nlargest(15).index; x=np.concatenate([M[~first&(mm==m)][s].to_numpy() for s,m in top]); print("  15 best sector-months of the first period, in the second:",tt(x)); print("  January, both periods:",{s:(round(a.loc[s,1]*100,1),round(b.loc[s,1]*100,1)) for s in a.index})
print("\n3 REBOUND of a sector")
for lim in (-.07,-.10,-.15):
    for H in (20,60):
        out=[[],[]]; own=[]; norm=[]
        for i in range(255,n-H,H):
            a=v[i]/v[i-20]-1; b=v[i+H]/v[i]-1; q=np.isfinite(a)&np.isfinite(b); hit=q&(a<=lim)&(a-np.nanmean(a)<=lim/2); norm+=list(b[q]); own+=list(b[hit])
            if hit.any(): out[int(i>=half)].append(b[hit].mean()-b[q].mean())
        print(f"  fell {lim:.0%} in 20 days and clearly more than others, next {H}: up {np.mean(np.array(own)>0):.0%} (normal {np.mean(np.array(norm)>0):.0%}) n={len(own)} | against others {tt(out[0]) if len(out[0])>2 else '-'} | {tt(out[1]) if len(out[1])>2 else '-'}")
print("\nTODAY",d[-1]); now=pd.DataFrame({f"{L}d":(v[-1]/v[-1-L]-1)*100 for L in (5,21,63,126,250)},index=names).round(1).sort_values("126d"); print(now.to_string())
