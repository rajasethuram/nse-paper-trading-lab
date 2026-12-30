# step aside in the day: sell some held stocks at the open, buy them back at the close
import sys,time; import run3; from run3 import *
sys.path.insert(0,S+"/online")
from tradelab import charges as ch
a0=time.time(); sl=ch.slippage_pct("equity_intraday")/100; C={v:ch.round_trip("equity_intraday",500.0,500.0,int(v/500),"SHORT").total/v for v in (12500,25000,40000,100000)}; COST=C[40000]+2*sl
print("charges by order size",{k:round(x*100,3) for k,x in C.items()},"slippage one side",round(sl*100,3),"-> cost of one round",round(COST*100,3),"%")
t.calm=False; t.rule=None; T=len(D); k0=int(np.searchsorted(D,"2007-01-01")); G2=t.day-1.0; G2=np.where(np.isfinite(G2),G2,0); R=t.r
cs=np.vstack([np.zeros(G2.shape[1]),np.cumsum(G2,0)]); mean=lambda q,n:(cs[q]-cs[q-n])/n       # average day part of the n sessions before q
def held():
    H={}
    for s in range(0,21,2):
        for k in range(k0+s,T-23,21):
            j=t.own(k)
            for q in range(k+2,k+23): H.setdefault(q,[]).append(j)
    return H
H=held(); print("lists ready",round(time.time()-a0),"s")
def quarter(n,part=4,best=False):
    def f(q,j):
        m=mean(q,n)[j]; o_=np.argsort(m if not best else -m,kind="stable"); w=np.zeros(len(j),bool); w[o_[:len(j)//part]]=True; return w
    return f
up=lambda z:(lambda q,j:R[q-1][j]>=z)
RULES={"all":lambda q,j:np.ones(len(j),bool),"worst quarter 60":quarter(60),"worst quarter 120":quarter(120),"worst quarter 250":quarter(250),"rose 3% yesterday":up(.03),"rose 5% yesterday":up(.05),
 "worst 120 and rose 3%":lambda q,j:quarter(120)(q,j)&up(.03)(q,j),"worst 120 half and rose 3%":lambda q,j:quarter(120,2)(q,j)&up(.03)(q,j),"best quarter 120 (control)":quarter(120,4,True),"fell 3% yesterday":lambda q,j:R[q-1][j]<=-.03}
yr=[]; out={n:[] for n in RULES}; cnt={n:0 for n in RULES}; gross={n:[0.,0] for n in RULES}
for q in sorted(H):
    yr.append(D[q][:4])
    for n,f in RULES.items():
        g=[]
        for j in H[q]:
            w=f(q,j); x=-G2[q][j[w]]-COST; g.append(x.sum()/20); gross[n][0]+=(-G2[q][j[w]]).sum(); gross[n][1]+=w.sum()
        out[n].append(np.mean(g))
yr=np.array(yr)
def line(n):
    x=np.array(out[n]); tt=lambda z:z.mean()/(z.std()+1e-12)*len(z)**.5; h1,h2=yr<"2016",yr>="2016"; L5=[x[yr==str(y)].sum()*100 for y in range(2022,2027)]
    print(f"{n:28s} trades a day {gross[n][1]/len(yr)/len(range(0,21,2)):4.1f}  gross a trade {gross[n][0]/gross[n][1]*100:+.3f}%  net points a year on the stock part: 2007-15 {x[h1].mean()*25000:+5.1f} (t {tt(x[h1]):+.1f}) 2016-26 {x[h2].mean()*25000:+5.1f} (t {tt(x[h2]):+.1f}) all t {tt(x):+.1f} | last five years {[round(v,1) for v in L5]}")
for n in RULES: line(n)
print(round(time.time()-a0),"s")
