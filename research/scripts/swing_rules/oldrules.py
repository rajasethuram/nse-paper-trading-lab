# The four older swing rules exactly as they ran live (four-rule filter, trailing stop, 40 days), every signal of every day, both periods.
import os,sys,time,sqlite3,json; S=__import__("os").environ["LAB_TESTS"]+""; db=sys.argv[1]; os.environ["TRADELAB_ROOT"]=S+"/"+db; sys.path.insert(0,"/home/user/nse-paper-trading-lab"); T0=time.time()
import numpy as np,pandas as pd; from multiprocessing import Pool; from tradelab import indicators as ind; from tradelab.data.store import adjust; from tradelab.data.corp_actions import factors,fix_prev_close
con=sqlite3.connect(f"file:{S}/{db}/data/tradelab.sqlite?mode=ro",uri=True); con.row_factory=sqlite3.Row
p=pd.read_sql_query("SELECT symbol,date,series,open,high,low,close,prev_close,volume,turnover FROM daily_bars WHERE series='EQ' AND (isin IS NULL OR isin NOT LIKE 'INF%') ORDER BY symbol,date",con); print(db,len(p),"rows",round(time.time()-T0),"s",flush=True)
p=fix_prev_close(p,factors(con)); nf=pd.read_sql_query("SELECT date,close FROM index_bars WHERE name='Nifty 50' ORDER BY date",con).drop_duplicates("date").set_index("date")["close"].astype(float); days=sorted(p.date.unique()); di={d:i for i,d in enumerate(days)}
if len(nf)<len(days)-20:                                      # index file starts later in the old period: use the average of the 50 most traded as a stand-in before
    pass
nfw=nf.reindex(days).ffill(); n50=nfw.rolling(50,min_periods=50).mean(); n63=nfw/nfw.shift(63)-1
p["t20"]=p.groupby("symbol")["turnover"].transform(lambda x:x.rolling(20,min_periods=20).mean()); p["rank"]=p.groupby("date")["t20"].rank(ascending=False); p["r"]=(p.close/p.prev_close-1).clip(-.3,.3); p["oc"]=(p.close/p.open-1).clip(-.3,.3); p["rk1"]=p.groupby("symbol")["rank"].shift(1); big=p[p["rk1"]<=200]; mr=big.groupby("date")["r"].mean().reindex(days).fillna(0).to_numpy(); moc=big.groupby("date")["oc"].mean().reindex(days).fillna(0).to_numpy(); mup=np.log1p(mr).cumsum()
liq=p.groupby("symbol")["t20"].max(); keep=liq[liq>=5e7].index; G=[(s,g) for s,g in p[p.symbol.isin(keep)].groupby("symbol",sort=False) if len(g)>230]; print(len(G),"stocks",round(time.time()-T0),"s",flush=True)
def one(a):
    s,g=a; rk=g["rank"].to_numpy(); t20=g["t20"].to_numpy(); d=adjust(g.reset_index(drop=True)); o,h,l,c=(d[k].to_numpy(float) for k in("open","high","low","close")); C=d["close"]; ds=d["date"].to_numpy(); n=len(d); ix=np.array([di[x] for x in ds]); raw=g["close"].to_numpy(float)
    a14=ind.atr(d,14).to_numpy(); e20=ind.ema(C,20).to_numpy(); s50=C.rolling(50).mean().to_numpy(); s200=C.rolling(200).mean().to_numpy(); e4,e9,e18=(ind.ema(C,k).to_numpy() for k in(4,9,18)); hh=C.shift(1).rolling(20,min_periods=20).max().to_numpy(); v=d["volume"].to_numpy(float); v50=d["volume"].shift(1).rolling(50,min_periods=50).mean().to_numpy(); r2=ind.rsi(C,2).to_numpy(); reg=ind.regime(C).to_numpy(); r63=(C/C.shift(63)-1).to_numpy(); c5=C.shift(5).to_numpy(); lo3=d["low"].rolling(3).min().to_numpy()
    up=(c>s200)&(s50>s200)&(e20>s50); P=lambda x:np.r_[np.nan,x[:-1]]; ok=(raw>=20)&(t20>=5e7)&np.isfinite(s200)&np.isfinite(a14)&(np.arange(n)>=209)
    al=(e4>e9)&(e9>e18); alp=np.r_[False,al[:-1]]
    sig={"breakout":(up&(c>hh)&(v>=1.5*v50),c-2*a14,2.0,r63*100+np.minimum(v/v50,5),40),"pullback":(up&(l<=e20*1.003)&(c>e20)&(P(c)>P(e20)),np.minimum(lo3,c-a14),2.0,r63*100,40),"rsi2 dip":((c>s200)&(r2<10),c-2.5*a14,1.5,10-r2,20),"triple ema":((reg=="bull")&al&~alp,c-2*a14,2.0,r63*100,40)}
    nif=nfw.to_numpy()[ix]; nav=n50.to_numpy()[ix]; n6=n63.to_numpy()[ix]; pi=np.maximum(ix-1,0); good=nfw.to_numpy()[pi]>n50.to_numpy()[pi]; strong=(r63-n63.to_numpy()[pi])>0; rise=c>c5; out=[]
    for nm,(m,st,rr,sc,md) in sig.items():
        far=rr*(c-st)/c*100>=5
        for i in np.flatnonzero(ok&m&far):
            if i+1>=n: continue
            four=bool(good[i] and strong[i] and rise[i]); e=o[i+1]; stop=st[i]
            if not e>stop: continue
            r0=e-stop; hi=e; px=None; worst=0.0; mf=0.0
            for j in range(i+1,min(n,i+1+md)):
                q=o[j] if j>i+1 else e; w="stop" if stop<e else "trail"
                if q<=stop: px,why=q,w+" gap"; worst=min(worst,q/c[j-1]-1); break
                worst=min(worst,(c[j]/c[j-1] if j>i+1 else c[j]/e)-1); mf=max(mf,h[j]/e-1)
                if l[j]<=stop: px,why=stop,w; break
                hi=max(hi,h[j])
                if hi>=e+r0: stop=max(stop,e,hi-2.5*a14[i])
                if j-i>=md: px,why=c[j],"time"; break
            if px is None: continue
            a_,b_=ix[i+1],ix[j]; mk=(1+moc[a_])*np.exp(mup[b_]-mup[a_])-1
            out.append((s,ds[i],ds[i+1],nm,float(sc[i]),four,e,st[i],a14[i],ds[j],px,why,j-i,rk[i],t20[i]/1e7,px/e-1,mk,mf,worst,float(c[min(i+11,j)]/e-1),float(o[min(i+12,n-1)]) if i+12<=j else np.nan,ix[min(i+12,n-1)],b_))
    return out
if __name__=="__main__":
    with Pool(3) as q: R=[x for y in q.imap_unordered(one,G,chunksize=20) for x in y]
    t=pd.DataFrame(R,columns=["symbol","signal","bought","rule","score","four","entry","stop","atr","sold","price","why","days","rank","cr","ret","market","best","worst_day","at11","open12","i12","iout"]); t["mk12"]=np.exp(mup[t.iout.to_numpy()]-mup[np.minimum(t.i12.to_numpy(),len(mup)-1)])-1; t.to_pickle(f"{S}/swhy/{db}.pkl"); print(len(t),"trades",round(time.time()-T0),"s")
