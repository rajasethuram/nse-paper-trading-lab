# Swing: never buy a stock that stands at its lower limit (nobody can sell it again). Decision day k, buying at the close of k+1.
import warnings; warnings.filterwarnings("ignore")
from base import *; import inspect,multiprocessing as mp
src=inspect.getsource(o.book).replace("def book(","def book4(").replace("idle: np.ndarray | None = None)","idle: np.ndarray | None = None, no=None)")
a="            want[names] = f * (1 - part) / top\n"; assert src.count(a)==1; src=src.replace(a,a+"            if no is not None:\n                bad=no[k + 1]; want[bad & (held <= 1e-9)] = 0; COUNT.append(int((bad[names] & (held[names] <= 1e-9)).sum()))\n")
o.__dict__["COUNT"]=[]; exec(compile(src,"book4","exec"),o.__dict__)
W,N=load(); BAD={"none":None}
class T(o.Tables):
    bad=None
    def own(self,k,top=20):
        if self.bad is None: return super().own(k,top)
        x=super().own(k,top+15); return x[~self.bad[k][x]][:top]
t=T(*W,N); D=t.dates; r=t.r; z=np.load(S+"/twin/lows.npz"); full=pickle.load(open(S+"/swhy/wide_names.pkl","rb"))[1]; LOW=pd.DataFrame(z["low"],index=full.index,columns=full.columns)[t.names].to_numpy()/1; assert LOW.shape==r.shape
day=t.day; flat=np.abs(day-1)<2e-4
atlow=(r<=-.0475)&(np.abs(LOW-1)<1e-3 if np.nanmedian(LOW)>.9 else False)      # closed at the lowest price of the day, 5% or more lower
lock=atlow&flat                                                                  # and opened there too: no buyers all day
def last(x,n): return pd.DataFrame(x).rolling(n,min_periods=1).max().to_numpy()>0
BAD|={"no buyers all day":lock,"no buyers all day, last 3 days":last(lock,3),"closed at the lower limit":atlow,"closed at the lower limit, last 3 days":last(atlow,3),"no buyers all day, last 5 days":last(lock,5)}
G=pd.read_pickle(S+"/swhy/gold.pkl").reindex(D)["ret"].fillna(0).to_numpy(); I=np.full(len(D),.0516/250)
def job(z):
    n,k=z; t.bad=BAD[n]; o.__dict__["COUNT"]=[]; x=o.book4(t,k,True,stop=.2,gold=G,part=.25,idle=I,no=BAD[n]); return n,x,sum(o.__dict__["COUNT"])
if __name__=="__main__":
    print("median of LOW",np.nanmedian(LOW),"share of stock days locked: top200",np.mean([lock[k][t.largest(k)].mean() for k in range(o.FIRST,len(D)-1,21)]))
    H=np.arange(len(D))>=o.FIRST+21; d=D[H]; new=d>="2016-07-01"; Z={}; C={}
    with mp.get_context("fork").Pool(4) as p:
        for n,x,c in p.imap_unordered(job,[(n,k) for n in BAD for k in(0,10)]): Z.setdefault(n,[]).append(x[H]); C[n]=C.get(n,0)+c
    ann=lambda x:(np.prod(1+x)**(252/len(x))-1)*100
    fall=lambda x:(np.cumprod(1+x)/np.maximum.accumulate(np.cumprod(1+x))-1).min()*100
    b=np.mean(Z["none"],0); yr=np.array([a[:4] for a in d])
    for n in BAD:
        x=np.mean(Z[n],0); q=x-b; better=sum(q[yr==y].sum()>1e-9 for y in np.unique(yr)); worse=sum(q[yr==y].sum()<-1e-9 for y in np.unique(yr))
        print(f"{n:42}",*[f"{ann(x[w]):.1f}% a year ({ann(x[w])-ann(b[w]):+.2f}, t {q[w].mean()/(q[w].std() or 1)*w.sum()**.5:.1f}), fall {fall(x[w]):.0f}%" for w in(~new,new)],f"years better {better} worse {worse}, buys blocked on the day {C[n]}",sep=" | ")
    # what happened to picks that were locked at the decision or on the buying day
    ev=[]
    for k in range(o.FIRST,len(D)-25):
        x=o.Tables.own(t,k) if k%3==0 else []
        for j in x:
            if lock[k,j] or lock[k+1,j]: ev.append((D[k],t.names[j],t.growth[k+6,j]/t.growth[k+1,j]-1,t.growth[k+22,j]/t.growth[k+1,j]-1))
    e=pd.DataFrame(ev,columns=["d","s","5d","21d"]); print(len(e),"cases,",e.s.nunique(),"stocks; after 5 days %.1f%%, after 21 days %.1f%% (median %.1f%%), lower after 21 days %.0f%%"%(e["5d"].mean()*100,e["21d"].mean()*100,e["21d"].median()*100,(e["21d"]<0).mean()*100)); u=e.drop_duplicates("s"); print(len(u),"first cases: 21 days %.1f%%"%(u["21d"].mean()*100)); print(D[0],D[-1])
