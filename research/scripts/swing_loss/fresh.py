# the fresh proof: stocks ranked 201 to 500, not looked at before; one look a year, the next 252 sessions
import sys; sys.argv=["x","none"]
import ring; from ring import *
need=json.load(open(S+"/twin/need2.json")); seen=set()
k0=int(np.searchsorted(D,"2018-07-15"))
for k in range(k0,len(D)-22,21):                       # the ring pairs of the first test
    u=t.largest(k); O=[(t.names[j],who(t.names[j],str(D[k]))) for j in u]; O=[x for x in O if x[1]]
    for i in range(len(O)):
        for j in range(i+1,len(O)):
            if kind(O[i][1],O[j][1])=="ring": seen.add(tuple(sorted((O[i][0],O[j][0]))))
print("ring pairs of the first test, left out:",len(seen))
P={"ring":{},"group":{},"one common investor":{}}; tot=[0,0.,0,0]; known=0
for d,names in need.items():
    k=int(np.searchsorted(D,d)); O=[(ix[n],who(n,d)) for n in names if n in ix]; O=[x for x in O if x[1]]; known+=len(O); g=np.array([ix[n] for n in names if n in ix]); q=np.array([j for j,_ in O]); f=r[k+1:k+253]; m0=r[k-251:k+1][:,g].mean(1); mm=m0-m0.mean(); b=(r[k-251:k+1][:,q]*mm[:,None]).sum(0)/(mm**2).sum(); e=f[:,q]-np.outer(f[:,g].mean(1),b); c=np.nan_to_num(np.corrcoef(e.T)); h=lambda z:((e<=-z).astype(float).T@(e<=-z).astype(float))>0; H5,H8=h(.05),h(.08); n=len(q); kd={}
    for i in range(n):
        for j in range(i+1,n):
            z=kind(O[i][1],O[j][1])
            if z: kd[(i,j)]=z
    iu=np.triu_indices(n,1); mask=np.ones((n,n),bool)
    for i,j in kd: mask[i,j]=False
    w0=mask[iu]; base=[c[iu][w0].mean(),H5[iu][w0].mean(),H8[iu][w0].mean()]; tot[0]+=w0.sum(); 
    for x in range(3): tot[x+1]+=base[x]/len(need)
    for (i,j),z in kd.items():
        p=tuple(sorted((t.names[q[i]],t.names[q[j]])))
        if z=="ring" and p in seen: continue
        P[z].setdefault(p,[]).append((c[i,j]-base[0],float(H5[i,j]),base[1],float(H8[i,j]),base[2]))
print("stocks with a filing:",known,"| other pairs:",int(tot[0]),"own moves together %.3f, both 5%% on one day in a year %.1f%%, both 8%% %.2f%%"%(tot[1],tot[2]*100,tot[3]*100))
for z,p in P.items():
    if not p: continue
    a_=np.array([np.mean([v[0] for v in x]) for x in p.values()]); h5=np.array([[np.mean([v[1] for v in x]),np.mean([v[2] for v in x])] for x in p.values()]); h8=np.array([[np.mean([v[3] for v in x]),np.mean([v[4] for v in x])] for x in p.values()])
    # stocks that hang together through common owners count as one ring: the careful version of t
    comp={}
    def root(s):
        while comp.setdefault(s,s)!=s: s=comp[s]
        return s
    for x,y in p: comp[root(x)]=root(y)
    R_={}
    for (x,y),v in zip(p,a_): R_.setdefault(root(x),[]).append(v)
    rr=np.array([np.mean(v) for v in R_.values()])
    print(f"{z}: {len(p)} different pairs in {len(rr)} separate rings; own moves together {a_.mean():+.3f} above others, t {a_.mean()/a_.std()*len(a_)**.5:.1f} (by ring {rr.mean():+.3f}, t {rr.mean()/rr.std()*len(rr)**.5 if len(rr)>1 else 0:.1f}); both 5% on one day {h5[:,0].mean()*100:.1f}% against {h5[:,1].mean()*100:.1f}% = {h5[:,0].mean()/h5[:,1].mean():.1f}x; both 8% {h8[:,0].mean()*100:.2f}% against {h8[:,1].mean()*100:.2f}% = {h8[:,0].mean()/h8[:,1].mean():.1f}x",[(x,round(float(np.mean([q_[0] for q_ in v])),2)) for x,v in sorted(p.items(),key=lambda y:-abs(np.mean([q_[0] for q_ in y[1]])))[:12]])
