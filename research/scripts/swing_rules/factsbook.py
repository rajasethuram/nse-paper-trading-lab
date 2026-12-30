# New facts in the swing book: insiders, seized pledges, the reaction to company results. Written before looking: 8 changes, one main question each.
import sys; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/swhy"); from swinglab import *; from pit import D,K,event; from multiprocessing import Pool
db=sys.argv[1]; L=load(db); T,n=L["r"].shape; days=pd.to_datetime(L["dates"]); roll=lambda x,w:pd.DataFrame(x).rolling(w,min_periods=1).sum().to_numpy()
EV={k:event(days,L["cols"],K[k]) for k in("director buys","director sells","promoter buys")}; EV["seized"]=event(days,L["cols"],K["pledge seized"],None)
def reaction():
    E=pd.read_pickle(S+"/ins/list.pkl"); E=E[(E["lag"]>3)&(E["lag"]<100)].sort_values("when").drop_duplicates(["symbol","q"]); ci={s:i for i,s in enumerate(L["cols"])}; e=E[E.symbol.isin(ci)]; i=np.searchsorted(days.values,pd.to_datetime((e.when+pd.Timedelta(hours=8.5)).dt.date).values); c=e.symbol.map(ci).to_numpy(); r=L["r"]; mk=np.array([np.clip(r[k,universe(L,k,500)],-.3,.3).mean() if k>=126 else 0 for k in range(T)]); m=(i>=126)&(i<T-2); i,c=i[m],c[m]
    x=(1+r[i,c])*(1+r[i+1,c])/((1+mk[i])*(1+mk[i+1]))-1; out=np.full((T,n),np.nan); out[i+1,c]=x; return pd.DataFrame(out).ffill(limit=62).to_numpy()
RX=reaction(); B21=roll(EV["director buys"],21); S63=roll(EV["director sells"],63); Z63=roll(EV["seized"],63); P21=roll(EV["promoter buys"],21)
def order(k,u): return u[np.argsort(-mom(L,k,u))]
def flagged(k,m=500): u=universe(L,k,m); f=u[B21[k,u]>=1e6]; return f[np.argsort(-B21[k,f])]
def rx(k,o): return np.nan_to_num(RX[k,o])
W={"momentum (now)":lambda k:order(k,universe(L,k))[:20],
"without seized pledges":lambda k:(lambda o:o[Z63[k,o]==0][:20])(order(k,universe(L,k))),
"without bad results (-4%)":lambda k:(lambda o:o[rx(k,o)>-.04][:20])(order(k,universe(L,k))),
"without directors selling 1 crore":lambda k:(lambda o:o[S63[k,o]<1e7][:20])(order(k,universe(L,k))),
"only good results (above +1%)":lambda k:(lambda o:np.r_[o[:60][rx(k,o[:60])>.01],o[:60][rx(k,o[:60])<=.01]][:20])(order(k,universe(L,k))),
"up to 5 director buys, rest momentum":lambda k:(lambda o,f:np.r_[f[:5],o[~np.isin(o,f[:5])][:20-len(f[:5])]])(order(k,universe(L,k)),flagged(k)),
"up to 10 director buys, rest momentum":lambda k:(lambda o,f:np.r_[f[:10],o[~np.isin(o,f[:10])][:20-len(f[:10])]])(order(k,universe(L,k)),flagged(k)),
"no seized, no bad results, 5 directors":lambda k:(lambda o,f:np.r_[f[:5],o[~np.isin(o,f[:5])&(Z63[k,o]==0)&(rx(k,o)>-.04)][:20-len(f[:5])]])(order(k,universe(L,k)),flagged(k))}
def run(a): nm,st=a; return book(L,W[nm],st)
if __name__=="__main__":
    f=FIRST+21; print("=====",db); ref=None
    with Pool(3) as q:
        for nm in W: X=np.array(q.map(run,[(nm,s) for s in range(0,21,2)])); m=show(nm,L,X,f,ref); ref=m if ref is None else ref
