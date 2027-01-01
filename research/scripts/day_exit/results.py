# A rival files its results and the market likes them (or not): what do the others of the industry and our day trades do?
import os; src=open(os.environ["LAB_TESTS"]+"/early/peers.py").read(); import sys
src=src.split("    for lab,lo,hi in((")[0].replace("kind in ('results','orders','deal','legal','press','money','rating')","kind='results'")
src+='''    gap=np.asarray(Q["out"]["gap"]); gk=np.nanmean(np.where(big&(np.abs(gap)<.18),gap,np.nan),1); ag=gap-gk[:,None]
    s=final.scores("old" if old else "new",see); mm=r.trades(s,Q["out"],Q["rk"],200,k=4,fo=fo_o if old else fo_n); R=(Q["out"]["ret"]-c)*25000
    for lab,f in (("GOOD results overnight (opens 2%+ higher)",lambda i:night[i]&(ag[i]>=.02)),("BAD results overnight (opens 2%+ lower)",lambda i:night[i]&(ag[i]<=-.02)),("GOOD results during the day before (+4%)",lambda i:has[i-1]&(ab[i-1]>=.04)),("BAD results during the day before (-4%)",lambda i:has[i-1]&(ab[i-1]<=-.04))):
        G,A,P=[],[],[]
        for i in np.flatnonzero(u)[1:]:
            for g in {ind[j] for j in np.flatnonzero(liq[i]&f(i)) if ind[j]}:
                x=grp[g]; x=x[big[i,x]&~night[i,x]&~has[i-1,x]]
                if len(x)<3: continue
                G.append(np.nanmean(ag[i,x])); A.append(np.nanmean(ar[i,x])); P+=[R[i,j] for j in x if mm[i,j] and np.isfinite(R[i,j])]
        P=np.array(P); print(f" {lab}: {len(G)} cases | others open {np.nanmean(G)*100:+.2f}% (t {tt(G):.1f}), then to 15:00 {np.nanmean(A)*100:+.2f}% (t {tt(A):.1f}) | our day trades in that industry: {len(P)}, avg Rs {P.mean():.0f}, won {(P>0).mean()*100:.0f}%")
'''
exec(src)
