import sys; MODE=sys.argv[1]; STEP=int(sys.argv[2]) if len(sys.argv)>2 else 1; sys.argv=["x","0"]
import run6; from run6 import *
def kind(a,b):
    both=[n for n in a if n in b]
    if not both: return None
    if any(a[n] and b[n] for n in both): return "group"
    if any(a[n] or b[n] for n in both) or len(both)>1: return "ring"
    return "one common investor"
class T7(T6):
    def own(self,k,top=20):
        if self.mode!="c": return super().own(k,top)
        u=self.largest(k); s=np.nan_to_num(o.score(self.r[k-o.YEAR+1:k+1][:,u])[0],nan=-9); got=[]; ow=[]; d=str(self.dates[k])
        for j in u[np.argsort(-s,kind="stable")]:
            x=who(self.names[j],d)
            if any(kind(x,y)=="ring" for y in ow):
                if self.log is not None: self.log.append((k,j,[self.names[g] for g,y in zip(got,ow) if kind(x,y)=="ring"]))
                continue
            got.append(j); ow.append(x)
            if len(got)==top: break
        return np.array(got)
t.__class__=T7
def wide():
    k0=int(np.searchsorted(D,"2018-07-15")); P={"group":{},"ring":{},"one common investor":{}}; Q=[0,0.,0,0]
    for k in range(k0,len(D)-22,21):
        u=t.largest(k); O=[who(t.names[j],str(D[k])) for j in u]; q=np.array([i for i,x in enumerate(O) if x]); f=r[k+1:k+22][:,u]; x=r[k-o.YEAR+1:k+1][:,u]; m=x.mean(1); mm=m-m.mean(); b=(x*mm[:,None]).sum(0)/(mm**2).sum(); e=(f-np.outer(f.mean(1),b))[:,q]; c=np.nan_to_num(np.corrcoef(e.T)); h5=(e<=-.05).astype(float); h8=(e<=-.08).astype(float); H5=(h5.T@h5)>0; H8=(h8.T@h8)>0; n=len(q); iu=np.triu_indices(n,1); mask=np.ones((n,n),bool)
        for a_ in range(n):
            for b_ in range(a_+1,n):
                kd=kind(O[q[a_]],O[q[b_]])
                if kd: mask[a_,b_]=False; P[kd].setdefault(tuple(sorted((t.names[u[q[a_]]],t.names[u[q[b_]]]))),[]).append((c[a_,b_],H5[a_,b_],H8[a_,b_]))
        g=mask[iu]; Q[0]+=g.sum(); Q[1]+=c[iu][g].sum(); Q[2]+=H5[iu][g].sum(); Q[3]+=H8[iu][g].sum()
    print(f"other pairs: {Q[0]:.0f}; own moves together {Q[1]/Q[0]:.3f}; both fall 5% on one day within 21 sessions {Q[2]/Q[0]*100:.2f}%, both 8% {Q[3]/Q[0]*100:.3f}%")
    for n,p in P.items():
        A=np.array([[np.mean([z[i] for z in v]) for i in range(3)] for v in p.values()]); sd=A.std(0)/len(A)**.5; base=np.array([Q[1],Q[2],Q[3]])/Q[0]; tt=(A.mean(0)-base)/sd
        print(f"{n}: {len(A)} different pairs, {sum(len(v) for v in p.values())} pair months; together {A[:,0].mean():.3f} (t {tt[0]:.1f}); both 5% {A[:,1].mean()*100:.2f}% (t {tt[1]:.1f}); both 8% {A[:,2].mean()*100:.2f}% (t {tt[2]:.1f})", [(k_,len(v),round(float(np.mean([z[0] for z in v])),2)) for k_,v in sorted(p.items(),key=lambda x:-len(x[1]))[:10]])
def one(a):
    n,s=a; t.calm=False; t.rule=None; t.mode={"no ring (c)":"c"}.get(n)
    return np.mean([o.book4(t,q,True,gold=G,part=.25,idle=I) for q in (s,(s+10)%21)],0)
if __name__=="__main__" and MODE!="none":
    a=time.time()
    if MODE=="wide": wide()
    else:
        names=["as now","no ring (c)"]; starts=list(range(0,21,STEP)); jobs=[(n,s) for n in names for s in starts]
        with Pool(4) as p: R=p.map(one,jobs,chunksize=1)
        show6(names,R,jobs,starts); t.mode,t.log="c",[]; ks=range(int(np.searchsorted(D,"2018-07-15")),len(D)-22,21); mine=[t.own(k) for k in ks]; L=t.log; t.mode=None; base=[t.own(k) for k in ks]; out=[]
        for k,a_,b_ in zip(ks,mine,base):
            f=np.prod(1+r[k+1:k+22],0)-1; gone=[j for j in b_ if j not in set(a_)]; new=[j for j in a_ if j not in set(b_)]
            if gone: out.append((D[k][:7],[(t.names[j],*[y for (kk,jj,y) in L if kk==k and jj==j]) for j in gone],round((f[gone].mean()-f[new].mean())*100)))
        print(f"lists with a stock left out: {len(out)} of {len(ks)}; what was left out against its substitutes a month: {np.mean([x[2] for x in out]) if out else 0:+.1f}%",out[:30])
    print(round(time.time()-a),"s")
