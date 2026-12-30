import sys,time; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/twin")
import warnings; warnings.filterwarnings("ignore")
from base import *; import multiprocessing as mp
from tradelab import day_facts
a0=time.time(); W,N=load(); t=o.Tables(*W,N); D=t.dates; T=len(D)
src=open(S+"/twin/sector.py").read(); g=day_facts.industry(); exec(src[src.index('J={"Finance"'):src.index("; Q=Q.where")])
R,P=pd.read_pickle(S+"/twin/sector.pkl"); P=P.reindex(W[0].index).to_numpy() if type(R.index[0])==type(W[0].index[0]) else None; sec=list(R.columns); code=np.array([sec.index(g[n]) if g.get(n) in sec else -1 for n in t.names])
def rank(k,Ls):
    out=[]
    for L in Ls:
        a=pd.Series(P[k]/P[k-L]-1); out.append(a.rank(pct=True))
    return np.nan_to_num(np.mean(out,0),nan=.5)
base=o.Tables.own
def pick(mode,x,Ls):
    def own(self,k,top=20):
        u=self.largest(k); s,_=o.score(self.r[k-o.YEAR+1:k+1][:,u]); s=np.nan_to_num(s,nan=-9); q=np.where(code[u]>=0,rank(k,Ls)[code[u]],.5)
        if mode=="drop": s=np.where(q<=x,s-100,s)
        if mode=="mix": s=(1-x)*pd.Series(s).rank(pct=True).to_numpy()+x*q
        return u[np.argsort(-s,kind="stable")][:top]
    return own
V={"rule today":None,"no weakest third":("drop",.34,(21,63)),"no weakest half":("drop",.5,(21,63)),"only strongest third":("drop",.67,(21,63)),"no weakest half, 21 days":("drop",.5,(21,)),"no weakest half, 63 days":("drop",.5,(63,)),"a quarter sector":("mix",.25,(21,63)),"half sector":("mix",.5,(21,63))}
def job(z):
    n,s=z; o.Tables.own=pick(*V[n]) if V[n] else base; return n,s,o.book(t,s,True)
if __name__=="__main__":
    print("loaded",round(time.time()-a0),"s, share of stocks with a sector",round((code>=0).mean(),2),flush=True); starts=(0,5,10,15); H=np.arange(T)>=o.FIRST+21; d=D[H]; new=d>="2016-07-01"; yr=np.array([x[:4] for x in d])
    with mp.get_context("fork").Pool(min(4,mp.cpu_count())) as p: Z={}; [Z.setdefault(n,[]).append(x) for n,s,x in p.imap_unordered(job,[(n,s) for s in starts for n in V])]
    B=np.mean(Z["rule today"],0)[H]
    def ann(x): return np.prod(1+x)**(252/len(x))-1
    def fall(x): c=np.cumprod(1+x); return (c/np.maximum.accumulate(c)-1).min()
    for n in V:
        x=np.mean(Z[n],0)[H]; e=x-B; out=[]
        for w in (~new,new): out.append(f"{ann(x[w])*100:5.1f}% a year ({(ann(x[w])-ann(B[w]))*100:+.1f}) worst fall {fall(x[w])*100:.0f}% worst days {np.sort(x[w])[:max(1,w.sum()//100)].mean()*100:.2f}%")
        ys=sum(np.prod(1+x[yr==y])>np.prod(1+B[yr==y]) for y in ("2022","2023","2024","2025","2026")); print(f"{n:26}",*out,f"last 5 years better {ys} t={e.mean()/(e.std()+1e-12)*len(e)**.5:+.1f}",sep=" | ")
    print(round(time.time()-a0),"s")
