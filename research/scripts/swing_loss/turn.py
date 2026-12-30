import pandas as pd,numpy as np
R,P=pd.read_pickle(__import__("os").environ["LAB_TESTS"]+"/twin/sector.pkl"); v=P.to_numpy(); d=np.array(P.index).astype(str); n=len(d); half=np.searchsorted(d,"2016-07-01")
rk=lambda i,L:pd.Series(v[i]/v[i-L]-1).rank(pct=True).to_numpy()
def tt(x): x=np.array(x); return f"{x.mean()*100:+.2f}% t={x.mean()/x.std(ddof=1)*len(x)**.5:+.1f} beat {np.mean(x>0):.0%} n={len(x)}" if len(x)>4 else "-"
def run(name,f,H):
    # every 5th session as a start would overlap: 4 shifted, non-overlapping series are averaged for the share, one t per period and shift
    e=[[],[]]; own=[]; nor=[]; one=[[],[]]
    for sh in range(0,H,5):
        for i in range(255+sh,n-H,H):
            b=v[i+H]/v[i]-1; q=np.isfinite(b)&np.isfinite(rk(i,63)); h=q&f(i); nor+=list(b[q]>0); own+=list(b[h]>0); one[int(i>=half)]+=list(b[h]>b[q].mean())
            if h.any(): e[int(i>=half)].append(b[h].mean()-b[q].mean())
    k=H/5; t=lambda x:np.mean(x)/np.std(x,ddof=1)*(len(x)/k)**.5
    print(f"{name:44} next {H}: rises itself {np.mean(own):.0%} (any sector {np.mean(nor):.0%}) | beats the average sector {np.mean(one[0]):.0%} / {np.mean(one[1]):.0%} | extra {np.mean(e[0])*100:+.2f}% / {np.mean(e[1])*100:+.2f}%, careful t {t(e[0]+e[1]):+.1f}, cases {len(own)}")
for H in (20,60):
    both=lambda i:(rk(i,21)+rk(i,63))/2
    run("3 strongest (21+63 days)",lambda i:both(i)>=np.sort(np.nan_to_num(both(i),nan=-1))[-3],H); run("3 weakest (21+63 days)",lambda i:both(i)<=np.sort(np.nan_to_num(both(i),nan=9))[2],H)
    for L in (5,10,21): run(f"weak for 63 days, strong for the last {L}",lambda i:(rk(i,63)<=.34)&(rk(i,L)>.67),H)
    for L in (5,10,21): run(f"weak for 63 days, still weak for the last {L}",lambda i:(rk(i,63)<=.34)&(rk(i,L)<=.34),H)
    run("1 strongest",lambda i:both(i)>=np.nanmax(both(i)),H)
