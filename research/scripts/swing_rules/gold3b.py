import sys,pickle,numpy as np,pandas as pd; S=__import__("os").environ["LAB_TESTS"]+""; sys.path.insert(0,"/home/user/nse-paper-trading-lab"); from tradelab import own_strength as o
W=pickle.load(open(S+"/swhy/wide_names.pkl","rb")); d=np.array(W[0].index).astype(str); P=(("2007-04-02","2016-06-30"),("2016-07-01","2026-12-28"),("2007-04-02","2026-12-28")); yr=np.array([x[:4] for x in d])
X={n:np.array([np.load(f"{S}/swhy/g3_{n}_{s}.npy") for s in range(21)]) for n in("now","idle","gold15","gold25","gold35")}
old={s:np.load(f"{S}/swhy/g3_now_{s}.npy") for s in(0,3)}
for n,v in X.items():
    s=f"{n:7}"
    for a,b in P: h=(d>=a)&(d<=b); q=o.numbers(v[:,h]); al,tt=o.beyond(v[:,h].mean(0),X["now"][:,h].mean(0)); w=[ (np.cumprod(1+x)/np.maximum.accumulate(np.cumprod(1+x))-1).min()*100 for x in v[:,h]]; s+=f"| {q['a_year_pct']:5.1f} fall {q['worst_fall_pct']:6.1f} ({min(w):.0f}..{max(w):.0f}) sh {q['sharpe']:.2f} m+{q['in_profit_pct']['months']} y+{q['in_profit_pct']['years']} own {al:+.1f} t{tt:.1f} "
    m=v.mean(0); ys=[(np.prod(1+m[yr==y])-1)*100 for y in sorted(set(yr))[1:]]; h=d>="2007-04-02"; six=np.array([np.prod(1+m[h][i:i+125])-1 for i in range(0,h.sum()-125,5)]); print(s+f"| worst year {min(ys):.0f}, losing years {sum(y<0 for y in ys)}, half-years up {(six>0).mean()*100:.0f}% worst {six.min()*100:.0f}%")
for n in("idle","gold25"): print(n,"better than now in years:",sum((np.prod(1+X[n].mean(0)[yr==y])>np.prod(1+X["now"].mean(0)[yr==y])) for y in sorted(set(yr))[1:]),"of",len(set(yr))-1, "| smaller worst fall in", sum(((np.cumprod(1+X[n].mean(0)[yr==y])/np.maximum.accumulate(np.cumprod(1+X[n].mean(0)[yr==y]))).min()>(np.cumprod(1+X["now"].mean(0)[yr==y])/np.maximum.accumulate(np.cumprod(1+X["now"].mean(0)[yr==y]))).min()) for y in sorted(set(yr))[1:]))
