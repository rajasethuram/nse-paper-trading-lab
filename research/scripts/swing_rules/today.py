# What the live book holds and what the new rule would hold, on the live data (read only copy).
import sys,sqlite3,shutil,numpy as np,pandas as pd; sys.path.insert(0,"/home/user/nse-paper-trading-lab"); from tradelab.momentum import _panel,_wide
p=sys.argv[1]; c=sqlite3.connect(f"file:{p}?mode=ro",uri=True); c.row_factory=sqlite3.Row
print("days",c.execute("select count(distinct date),min(date),max(date) from daily_bars").fetchone()[:]); print("index days",c.execute("select count(distinct date),min(date),max(date) from index_bars where name='Nifty 50'").fetchone()[:])
W=_wide(_panel(c)); ret,turn,opn,cls=W; ret=ret.fillna(0); k=len(ret)-1; r=ret.to_numpy(); print("last day",ret.index[-1],"sessions",len(ret))
hist=cls.iloc[k-252].notna()&cls.iloc[k].notna(); liq=turn.iloc[k-125:k+1].mean()[hist&(cls.iloc[k]>=20)].nlargest(200).index; J=[ret.columns.get_loc(s) for s in liq]
def own(skip): a,b=k-251,k-skip+1; x=r[a:b][:,J]; m=x.mean(1); mm=m-m.mean(); be=(x*mm[:,None]).sum(0)/(mm**2).sum(); al=x.mean(0)-be*m.mean(); e=x-al-np.outer(m,be); return pd.Series(al/(e.std(0)+1e-9),index=liq)
G=(1+ret).cumprod(); plain=(G.iloc[k-21][liq]/G.iloc[k-252][liq]-1).nlargest(20).index; new=own(0).nlargest(20).index; new21=own(21).nlargest(20).index
held={h:[x[0] for x in c.execute("select symbol from mom_positions where half=?",(h,))] for h in(0,10)}
print("held main",len(held[0]),"same as plain now",len(set(held[0])&set(plain)),"| in the new rule",len(set(held[0])&set(new)),"| new with skip",len(set(held[0])&set(new21)),"| calm in new",len(set(held[10])&set(new)))
print("new:",*new); print("stay:",*sorted(set(held[0])&set(new))); print("go:",*sorted(set(held[0])-set(new))); print("come:",*[s for s in new if s not in held[0]])
for nm,z in(("plain",plain),("new",new)):
    q=[ret.columns.get_loc(s) for s in z]; v=r[k-59:k+1][:,q].mean(1).std()*250**.5; print(nm,"swings of the 20 over 60 sessions, a year:",round(v*100,1),"% -> share invested",round(min(1,.25/v),2))
m=turn.rolling(126,min_periods=100).mean(); rk=m.where(cls.notna()).rank(axis=1,ascending=False); big=(rk<=200).shift(1).fillna(False).to_numpy(); x=np.where(big,r,np.nan); d=np.nanmean(x,1); d=np.nan_to_num(d); first=np.argmax(big.any(1)); ix=np.cumprod(1+d[first:]); n=len(ix); print("index from",ret.index[first],n,"sessions; last / 200-day average",round(ix[-1]/ix[-200:].mean()-1,4))
nf=[x[0] for x in c.execute("select close from index_bars where name='Nifty 50' and close>0 order by date desc limit 200")]; print("Nifty / 200-day average",round(nf[0]/np.mean(nf)-1,4),len(nf))
