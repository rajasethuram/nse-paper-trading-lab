import os; src=open(os.environ["LAB_TESTS"]+"/early/early.py").read().split('print("-- leave everything at a fixed hour")')[0]; exec(src)
R=np.arange(nd)
def more(n,d):
    m=pd.Series(d).groupby(R//21).sum(); q=d-base; cu=np.cumsum(d); print(f"{n:34} Rs {d.mean():4.0f} ({q.mean():+4.0f}, t {T(q) if q.std()>0 else 0:4.1f}) won {(d>0).mean()*100:3.0f}% avg loss day {d[d<=0].mean():6.0f} worst day {d.min():6.0f} worst month {m.min():7.0f} fall {(cu-np.maximum.accumulate(cu)).min():7.0f} {[int(round(q[yr==y].mean())) for y in np.unique(yr)]}",flush=True)
more("wait until 15:00",base)

P2=np.maximum.accumulate(B,1)
def both(pairs,x,top=1e9):
    fl=np.full(B.shape,-np.inf)
    for a,f in pairs: fl=np.where(P2>=a,f,fl)
    c_=(B<fl)|(B<=-x)|(B>=top); t=np.where(c_.any(1),c_.argmax(1),END); return B[R,np.minimum(t+1,END)],t
for n,p,x,top in(("room+limit",[(1500,1000),(2000,1500),(3000,2500)],2000,1e9),("out at 2000+limit",[],2000,2000),("1500>1000, out 2000",[(1500,1000)],2000,2000),("1500>500, out 2000",[(1500,500)],2000,2000),("1500>1000, out 2500",[(1500,1000),(2000,1500)],2000,2500),("2000>1500, 3000>2500",[(2000,1500),(3000,2500)],2000,1e9),("2000>1750, 2500>2250, 3000>2750",[(2000,1750),(2500,2250),(3000,2750),(4000,3750)],2000,1e9),("1500>1000, 2000>1750, 2500>2250..",[(1500,1000),(2000,1750),(2500,2250),(3000,2750),(4000,3750)],2000,1e9)): d,t=both(p,x,top); more(n,d)
h=(P2[:,END]>=2000); print("days at 2000+:",h.sum(),"ended below 1000: %.0f%%, in a loss %.0f%%, ended above 2000: %.0f%%, avg end %.0f"%((base[h]<1000).mean()*100,(base[h]<0).mean()*100,(base[h]>2000).mean()*100,base[h].mean()))
