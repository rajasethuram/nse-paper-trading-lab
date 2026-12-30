# Swing book with company figures. Main question, fixed before the older years were seen: the 20 best by the average of the momentum rank and the business rank
# (business = average rank of sales growth, profit growth against sales, change of the profit margin). The rest are variants, to see whether the result hangs on one choice.
import sys; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/swhy"); from swinglab import *; import fund; from multiprocessing import Pool
db,start=sys.argv[1],sys.argv[2]; L=load(db); f=fund.facts(fund.table()); F=fund.panel(f,L["dates"],L["cols"],L["G"],L["close"]); T,n=L["r"].shape; k0=max(260,int(np.searchsorted(L["dates"].astype("datetime64[D]"),np.datetime64(start)))); U={}
def uni(k):
    if k not in U: U[k]=universe(L,k)
    return U[k]
def rank(x): 
    r=pd.Series(x).rank(pct=True).to_numpy(); return np.where(np.isfinite(r),r,.5)          # unknown = the middle
def bus(k,u,names=("sales_g","profit_g","margin_ch")): return rank(np.mean([rank(F[a][k,u]) for a in names],0))
def top(u,s,m=20): return u[np.argsort(-s,kind="stable")][:m]
W={"momentum (now)":lambda k,u,m:top(u,m),
"MAIN momentum + business, half each":lambda k,u,m:top(u,m+bus(k,u)),
"business alone":lambda k,u,m:top(u,bus(k,u)),
"momentum 2 parts, business 1":lambda k,u,m:top(u,2*m+bus(k,u)),
"momentum 1 part, business 2":lambda k,u,m:top(u,m+2*bus(k,u)),
"momentum + margin change":lambda k,u,m:top(u,m+rank(F["margin_ch"][k,u])),
"momentum + profit growth":lambda k,u,m:top(u,m+rank(F["profit_g"][k,u])),
"momentum + sales growth":lambda k,u,m:top(u,m+rank(F["sales_g"][k,u])),
"best 40 by momentum, 20 best business":lambda k,u,m:(lambda v:top(v,bus(k,u)[np.argsort(-m,kind="stable")[:40]]))(top(u,m,40)),
"momentum without the weakest fifth":lambda k,u,m:(lambda b:top(u[b>.2],m[b>.2]))(bus(k,u)),
"momentum without the weaker half":lambda k,u,m:(lambda b:top(u[b>.5],m[b>.5]))(bus(k,u)),
"momentum + business, 30 stocks":lambda k,u,m:top(u,m+bus(k,u),30),
"business alone, calm two thirds":lambda k,u,m:(lambda w:top(u[w<=.67],bus(k,u)[w<=.67]))(rank(WILD[k,u])),
"business alone, only rising stocks":lambda k,u,m:(lambda g:top(u[g],bus(k,u)[g]))(mom(L,k,u)>0),
"calm momentum (trial)":lambda k,u,m:(lambda w:top(u[w<=.67],m[w<=.67]))(rank(WILD[k,u]))}
WILD=pd.DataFrame(L["r"]).rolling(126,min_periods=100).std().to_numpy()
def run(a):
    nm,st=a; P={}
    def pick(k):
        u=uni(k); return W[nm](k,u,rank(mom(L,k,u)))
    return book(L,pick,st,21,None,30 if "30 stocks" in nm else 20,first=k0)
def trades(a): nm,st=a; t=[]; P={}; book(L,lambda k:W[nm](k,uni(k),rank(mom(L,k,uni(k)))),st,21,None,20,trades=t,first=k0); return [z[3] for z in t]
if __name__=="__main__":
    print("=====",db,"from",str(L["dates"][k0])[:10],"known figures in the 200:",round(float(np.mean([np.isfinite(F["profit_g"][k,uni(k)]).mean() for k in range(k0,T,21)]))*100),"%"); ref=None; f1=k0+21
    B={}
    with Pool(3) as q:
        for nm in (list(W) if len(sys.argv)<4 else list(W)[:int(sys.argv[3])]):
            X=np.array(q.map(run,[(nm,s) for s in range(0,21,2)])); B[nm]=X; m=show(nm,L,X,f1,ref); ref=m if ref is None else ref
        a,b=B["momentum (now)"],B["business alone"]; r1=lambda x:np.roll(x,-5,0); print("  link of the two books' days:",round(float(np.corrcoef(a[:,f1:].mean(0),b[:,f1:].mean(0))[0,1]),2))
        for nm,X in {"HALF momentum, HALF business (two books)":(a+r1(b))/2,"half momentum, half business in rising stocks":(a+r1(B.get("business alone, only rising stocks",b)))/2,"half calm momentum, half business":(B.get("calm momentum (trial)",a)+r1(b))/2,"both halves momentum (as live)":(a+r1(a))/2}.items(): show(nm,L,X,f1,ref)
        for nm in("momentum (now)","business alone","MAIN momentum + business, half each"):
            t=np.array(sum(q.map(trades,[(nm,s) for s in range(0,21,4)]),[])); w=t[t>0]; l=t[t<=0]; print(f"  {nm}: {len(t)/6/((T-f1)/250):.0f} trades a year, won {len(w)/len(t)*100:.0f}%, average win {w.mean()*100:+.1f}%, loss {l.mean()*100:+.1f}%, win/loss {-w.mean()/l.mean():.2f}, a trade {t.mean()*100:+.2f}%")
