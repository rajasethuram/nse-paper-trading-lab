# Idle money of the swing book (the brakes leave some of it unused): cash, an overnight fund, or a gold fund. 20 years, after charges.
import sys,pickle,numpy as np,pandas as pd,inspect; S=__import__("os").environ["LAB_TESTS"]+""; sys.path.insert(0,"/home/user/nse-paper-trading-lab"); from tradelab import own_strength as o
W=pickle.load(open(S+"/swhy/wide_names.pkl","rb")); nif=pd.read_pickle(S+"/swhy/nifty_long.pkl"); t=o.Tables(*W,nif); d=t.dates
src=inspect.getsource(o.book).replace("def book(","def book2(").replace("out, w, cash = np.zeros(T), np.zeros(n), 1.0","out, w, cash = np.zeros(T), np.zeros(n), 1.0; idle = np.ones(T)")
src=src.replace("        age = (k - FIRST - start) % cycle\n","        idle[k] = cash / (w.sum() + cash)\n        age = (k - FIRST - start) % cycle\n").replace("    return out\n","    return out, idle\n"); ns=dict(vars(o)); exec(src,ns); book2=ns["book2"]
g=pd.read_pickle(S+"/swhy/gold.pkl").reindex(d); gr=g["ret"].fillna(0).to_numpy(); gl=np.cumprod(1+gr); ga=pd.Series(gl).rolling(200,min_periods=150).mean().to_numpy(); up=gl>ga; C=.0008; L=.055/250                       # a fund costs about 0.08% a side with slippage; an overnight fund about 5.5% a year
R={}
def halves(s): a,b=book2(t,s,True),book2(t,s+10,True); return (a[0]+b[0])/2,(a[1]+b[1])/2
base=[halves(s) for s in(0,5)]; print("old and new code the same:",np.allclose(base[0][0],(o.book(t,0,True)+o.book(t,10,True))/2)," money in stocks on average %.0f%%"%((1-np.mean([b[1][300:].mean() for b in base]))*100))
def over(r,idle,kind,keep=0.0):
    """idle money of the evening before earns the fund's move of the day; switching costs are paid."""
    x=np.r_[1,idle[:-1]]
    if kind=="gold": w=x; e=gr
    elif kind=="gold when it rises": w=x*np.r_[False,up[:-1]]; e=gr
    elif kind=="liquid": return r+x*L-np.abs(np.diff(np.r_[x[0],x]))*.0003
    y=r+w*e-np.abs(np.diff(np.r_[0,w]))*C
    if kind=="gold when it rises": y=y+(x-w)*L
    return y
R["now: idle money earns nothing"]=np.array([b[0] for b in base])
for k in("liquid","gold","gold when it rises"): R["idle money in: "+k]=np.array([over(*b,k) for b in base])
def mix(rows,share,kind="gold",every=21):
    out=[]
    for r in rows:
        a,b=1-share,share; y=np.zeros(len(r))
        for k in range(len(r)):
            on=1 if kind=="gold" else (up[k-1] if k else False); e=gr[k] if on else L; y[k]=(a*(1+r[k])+b*(1+e))/(a+b)-1; a*=1+r[k]; b*=1+e
            if k%every==0: z=a+b; y[k]-=abs(b/z-share)*C*2; a,b=z*(1-share),z*share
        out.append(y)
    return np.array(out)
liq=R["idle money in: liquid"]
for s in(.15,.25,.35): R[f"{int(s*100)}% always in gold, idle in liquid"]=mix(liq,s)
R["25% in gold while it rises, idle in liquid"]=mix(liq,.25,"up")
P=(("2007-04-02","2016-06-30"),("2016-07-01","2026-12-28"),("2007-04-02","2026-12-28")); b0=R["now: idle money earns nothing"].mean(0); yr=np.array([x[:4] for x in d])
for k,v in R.items():
    print(f"{k:46}",end=" ")
    for a,b in P: h=(d>=a)&(d<=b); q=o.numbers(v[:,h]); print(f"| {q['a_year_pct']:5.1f} fall {q['worst_fall_pct']:6.1f} sharpe {q['sharpe']:.2f} yrs+ {q['in_profit_pct']['years']}",end=" ")
    h=d>=P[0][0]; e=(v.mean(0)-b0)[h]; T=e.mean()/e.std()*len(e)**.5 if e.std()>0 else 0; print(f"| {e.mean()*25000:+.1f} points, t {T:.1f}, better in {sum(np.prod(1+v.mean(0)[h&(yr==y)])>np.prod(1+b0[h&(yr==y)]) for y in sorted(set(yr[h])))}/20 years")
print("link of gold with the swing book, daily %.2f, monthly %.2f"%(np.corrcoef(gr[h],b0[h])[0,1],np.corrcoef(np.add.reduceat(gr[h],np.arange(0,h.sum(),21)),np.add.reduceat(b0[h],np.arange(0,h.sum(),21)))[0,1]))
best=R["25% always in gold, idle in liquid"].mean(0)
for n,a,b in(("2008","2008-01-08","2008-10-27"),("2011","2010-11-05","2011-12-20"),("2015/16","2015-03-03","2016-02-25"),("Covid","2020-01-14","2020-03-23"),("2024/25","2024-09-26","2025-03-04")): h=(d>a)&(d<=b); print(n,"now %.0f%%"%((np.prod(1+b0[h])-1)*100),"with 25%% gold %.0f%%"%((np.prod(1+best[h])-1)*100),"gold %.0f%%"%((np.prod(1+gr[h])-1)*100))
