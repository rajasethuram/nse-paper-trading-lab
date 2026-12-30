# Which company figure is worth half the money? Chosen on 2021-26 only, then examined once on 2017-19. Two separate halves, each re-decided every 21 sessions.
import sys; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/swhy"); from swinglab import *; import fund; from multiprocessing import Pool; from feat import other_facts
db,start=sys.argv[1],sys.argv[2]; L=load(db); f=fund.facts(fund.table()); F=fund.panel(f,L["dates"],L["cols"],L["G"],L["close"]); F["reaction"]=other_facts(L)["reaction"]; T,n=L["r"].shape; k0=max(260,int(np.searchsorted(L["dates"].astype("datetime64[D]"),np.datetime64(start)))); U={}
WILD=pd.DataFrame(L["r"]).rolling(126,min_periods=100).std().to_numpy()
def uni(k):
    if k not in U: U[k]=universe(L,k)
    return U[k]
def rank(x): 
    r=pd.Series(x).rank(pct=True).to_numpy(); return np.where(np.isfinite(r),r,.5)
def bus(k,u,names): return rank(np.mean([rank(F[a][k,u]) for a in names],0))
def top(u,s,m=20): return u[np.argsort(-s,kind="stable")][:m]
M=("margin_ch",); P2=("profit_g","margin_ch"); P3=("profit_g","margin_ch","reaction")
W={"momentum (now)":lambda k,u,m:top(u,m),
"margin":lambda k,u,m:top(u,bus(k,u,M)),
"profit + margin":lambda k,u,m:top(u,bus(k,u,P2)),
"profit + margin + reaction":lambda k,u,m:top(u,bus(k,u,P3)),
"rank: momentum + margin":lambda k,u,m:top(u,m+bus(k,u,M)),
"rank: momentum + (profit+margin)":lambda k,u,m:top(u,m+bus(k,u,P2)),
"rank: momentum + (profit+margin+reaction)":lambda k,u,m:top(u,m+bus(k,u,P3)),
"calm: profit + margin":lambda k,u,m:(lambda g:top(u[g],bus(k,u,P2)[g]))(rank(WILD[k,u])<=.67),
"calm: momentum + (profit+margin)":lambda k,u,m:(lambda g:top(u[g],(m+bus(k,u,P2))[g]))(rank(WILD[k,u])<=.67)}
def run(a): nm,st=a; return book(L,lambda k:W[nm](k,uni(k),rank(mom(L,k,uni(k)))),st,21,None,20,first=k0)
def trades(a): nm,st=a; t=[]; book(L,lambda k:W[nm](k,uni(k),rank(mom(L,k,uni(k)))),st,21,None,20,trades=t,first=k0); return [z[3] for z in t]
if __name__=="__main__":
    f1=k0+21; allu=np.array([L["r"][k+1,uni(k)].mean() if k+1<T else 0 for k in range(T-1)]+[0]); allu=np.roll(allu,1); allu[0]=0; yr=np.array([str(d)[:4] for d in L["dates"][f1:]]); a200=allu[f1:]
    print("=====",db,"from",str(L["dates"][k0])[:10],"known figures in the 200:",round(float(np.mean([np.isfinite(F["profit_g"][k,uni(k)]).mean() for k in range(k0,T,21)]))*100),"%","| all 200 equally, no charges:",round((np.prod(1+a200)**(250/len(a200))-1)*100,1),"% a year"); ref=None; B={}
    def skill(m): d=m-a200; return f"      against all 200: {d.mean()*250*100:+.1f} pts t {d.mean()/d.std()*len(d)**.5:+.1f} years {sum(d[yr==u].sum()>0 for u in np.unique(yr))}/{len(np.unique(yr))}, link {np.corrcoef(d,(ref if ref is not None else m)-a200)[0,1]:.2f} with momentum's own part"
    with Pool(3) as q:
        for nm in W:
            X=np.array(q.map(run,[(nm,s) for s in range(0,21,2)])); B[nm]=X; m=show(nm,L,X,f1,ref); ref=m if ref is None else ref; print(skill(m),flush=True)
        r1=lambda x:np.roll(x,-5,0); a=B["momentum (now)"]
        for nm in("margin","profit + margin","profit + margin + reaction","rank: momentum + (profit+margin)"): m=show("HALVES momentum | "+nm,L,(a+r1(B[nm]))/2,f1,ref); print(skill(m),flush=True)
        for nm in("momentum (now)","margin","profit + margin","rank: momentum + (profit+margin)"):
            t=np.array(sum(q.map(trades,[(nm,s) for s in range(0,21,4)]),[])); w=t[t>0]; l=t[t<=0]; print(f"  {nm}: {len(t)/6/((T-f1)/250):.0f} trades a year, won {len(w)/len(t)*100:.0f}%, average win {w.mean()*100:+.1f}%, loss {l.mean()*100:+.1f}%, win/loss {-w.mean()/l.mean():.2f}, a trade {t.mean()*100:+.2f}%")
