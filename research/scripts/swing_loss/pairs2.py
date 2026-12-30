# each pair counted once: how much do the own moves of two stocks with one owner run together, and how often do they crash together
import sys; sys.argv=["x","0"]
import run6; from run6 import *
def go():
    k0=int(np.searchsorted(D,"2018-07-15")); P={}; Q=[0,0.,0,0]
    for k in range(k0,len(D)-22,21):
        u=t.largest(k); x=r[k-o.YEAR+1:k+1][:,u]; s=np.nan_to_num(o.score(x)[0],nan=-9); q=np.argsort(-s,kind="stable")[:35]; m=x.mean(1); mm=m-m.mean(); b=(x[:,q]*mm[:,None]).sum(0)/(mm**2).sum(); f=r[k+1:k+22][:,u]; e=f[:,q]-np.outer(f.mean(1),b); O=[who(t.names[u[j]],str(D[k])) for j in q]; c=np.nan_to_num(np.corrcoef(e.T))
        for i in range(35):
            for j in range(i+1,35):
                hit=((e[:,i]<=-.05)&(e[:,j]<=-.05)).sum(); names=common(O[i],O[j])
                if names: P.setdefault(tuple(sorted((t.names[u[q[i]]],t.names[u[q[j]]]))),[]).append((c[i,j],hit,((e[:,i]<=-.08)&(e[:,j]<=-.08)).sum(),len(names)))
                else: Q[0]+=1; Q[1]+=c[i,j]; Q[2]+=hit>0; Q[3]+=1
    a=np.array([np.mean([z[0] for z in v]) for v in P.values()]); h=np.array([np.mean([z[1]>0 for z in v]) for v in P.values()]); print("different pairs with one owner:",len(P),"| own moves together, each pair once:",round(a.mean(),2),"t",round((a.mean()-Q[1]/Q[0])/(a.std()/len(a)**.5),1),"against",round(Q[1]/Q[0],2),"| both fall 5% on one day in the next 21 sessions:",round(h.mean()*100,1),"% against",round(Q[2]/Q[0]*100,1),"%")
    clean=[(k_,v) for k_,v in P.items() if k_ not in (("TATAMTRDVR","TMPV"),)]; print("examples:",[(k_,len(v),round(np.mean([z[0] for z in v]),2)) for k_,v in sorted(clean,key=lambda x:-len(x[1]))[:22]])
go()
