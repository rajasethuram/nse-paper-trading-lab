# Harder tests of "a part of the swing money always in a gold fund, unused money in an overnight fund".
import sys,pickle,numpy as np,pandas as pd,inspect; S=__import__("os").environ["LAB_TESTS"]+""; sys.path.insert(0,"/home/user/nse-paper-trading-lab"); from tradelab import own_strength as o
W=pickle.load(open(S+"/swhy/wide_names.pkl","rb")); nif=pd.read_pickle(S+"/swhy/nifty_long.pkl"); t=o.Tables(*W,nif); d=t.dates
src=inspect.getsource(o.book).replace("def book(","def book2(").replace("out, w, cash = np.zeros(T), np.zeros(n), 1.0","out, w, cash = np.zeros(T), np.zeros(n), 1.0; idle = np.ones(T)")
src=src.replace("        age = (k - FIRST - start) % cycle\n","        idle[k] = cash / (w.sum() + cash)\n        age = (k - FIRST - start) % cycle\n").replace("    return out\n","    return out, idle\n"); ns=dict(vars(o)); exec(src,ns); book2=ns["book2"]
def halves(s): a,b=book2(t,s,True),book2(t,s+10,True); return (a[0]+b[0])/2,(a[1]+b[1])/2
base=[halves(s) for s in(0,5)]; G=pd.read_pickle(S+"/swhy/gold.pkl").reindex(d)["ret"].fillna(0).to_numpy(); L=.055/250; C=.001; yr=np.array([x[:4] for x in d]); pickle.dump((base,G,d),open(S+"/swhy/gold2_base.pkl","wb"))
P=(("2007-04-02","2016-06-30"),("2016-07-01","2026-12-28"),("2007-04-02","2026-12-28")); liq=[r+np.r_[1,i[:-1]]*L-np.abs(np.diff(np.r_[1,1,i[:-1]]))*.0003 for r,i in base]; b0=np.array([b[0] for b in base])
def mix(rows,s,g,every=21,off=0,band=.0):
    out=[]
    for r in rows:
        a,b=1-s,s; y=np.zeros(len(r))
        for k in range(len(r)):
            y[k]=a*(1+r[k])+b*(1+g[k]); a,b=a*(1+r[k])/y[k],b*(1+g[k])/y[k]; y[k]-=1
            if (k-off)%every==0 and abs(b-s)>=band: y[k]-=abs(b-s)*(C+.0025); a,b=1-s,s
        out.append(y)
    return np.array(out)
def line(nm,v,ref=b0):
    s=f"{nm:58}"
    for a,b in P: h=(d>=a)&(d<=b); q=o.numbers(v[:,h]); al,tt=o.beyond(v[:,h].mean(0),ref[:,h].mean(0)); s+=f"| {q['a_year_pct']:5.1f} fall {q['worst_fall_pct']:6.1f} sh {q['sharpe']:.2f} y+{q['in_profit_pct']['years']} own {al:+.1f} t{tt:.1f} "
    m=v.mean(0); ys=[(np.prod(1+m[yr==y])-1)*100 for y in sorted(set(yr))]; print(s+f"| worst year {min(ys):.0f}, losing years {sum(y<0 for y in ys)}",flush=True)
line("now",b0); line("unused money in an overnight fund",np.array(liq))
for s in(.1,.2,.25,.3,.4,.5): line(f"{int(s*100)}% gold",mix(liq,s,G))
print("-- how much of it hangs on gold's good years?")
def handicap(rate): e=G-G.mean()+rate/250; return e
for rate in(.10,.07,.05,0): line(f"25% gold, if gold had made only {rate*100:.0f}% a year",mix(liq,.25,handicap(rate)))
no25=np.where((yr=="2025"),0.0,G); line("25% gold, 2025 (+72%) taken out",mix(liq,.25,no25))
line("25% in an overnight fund instead of gold",mix(liq,.25,np.full(len(G),L)))
print("-- other ways to do it"); 
for e,b in((21,.05),(63,0),(63,.05),(126,0),(250,0),(5,.05)): line(f"25% gold, looked at every {e} sessions, only if off by {int(b*100)}",mix(liq,.25,G,e,0,b))
for off in(5,10,15): line(f"25% gold, start {off} sessions later",mix(liq,.25,G,21,off))
C=.003; line("25% gold, charges three times as high",mix(liq,.25,G)); C=.001
v=mix(liq,.25,G).mean(0); u=b0.mean(0)
print("years now ",{y:round((np.prod(1+u[yr==y])-1)*100) for y in sorted(set(yr))}); print("years gold",{y:round((np.prod(1+v[yr==y])-1)*100) for y in sorted(set(yr))}); print("gold alone",{y:round((np.prod(1+G[yr==y])-1)*100) for y in sorted(set(yr))})
def months(x): k=np.arange(0,len(x),21); return np.array([np.prod(1+x[i:i+21])-1 for i in k])
h=d>="2007-04-02"
for n,x in(("now",u[h]),("25% gold",v[h])): m=months(x); s6=np.array([np.prod(1+x[i:i+125])-1 for i in range(0,len(x)-125,5)]); print(n,"months up %.0f%%, middle %+.1f%%, worst %.1f%% | half-years up %.0f%%, worst %.0f%%"%((m>0).mean()*100,np.median(m)*100,m.min()*100,(s6>0).mean()*100,s6.min()*100))
dn=pickle.load(open(S+"/swhy/dayres_new.pkl","rb")); do=pickle.load(open(S+"/swhy/dayres_old.pkl","rb")); print(type(dn),(dn.head(2) if hasattr(dn,"head") else list(dn)[:3]))
for nm,q,a in(("2016-2019",do,"2016-01-01"),("2022-2026",dn,"2022-01-01")):
    q=pd.Series(q) if not isinstance(q,pd.Series) else q; q=q[q.index.astype(str)>=a]; ix=[i for i in range(len(d)) if d[i] in set(q.index.astype(str))]; dd=np.array([float(q[d[i]]) for i in ix]); dd=dd/1e5 if np.abs(dd).max()>1 else dd
    for n,x in(("now",u),("25% gold",v)): z=(dd+x[ix])/2; g=(z>0); m=months(z); w=[g[i:i+20].sum() for i in range(0,len(g)-20,20)]; print(nm,n,"| Rs %.0f a day per lakh, good days %.1f of 20, months in profit %.0f%%, worst month %.1f%%, worst fall %.1f%%"%(z.mean()*1e5,g.mean()*20,(m>0).mean()*100,m.min()*100,((1+z).cumprod()/np.maximum.accumulate((1+z).cumprod())-1).min()*100))
