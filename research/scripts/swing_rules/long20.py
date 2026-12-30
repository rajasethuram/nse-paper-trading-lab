# 20 years: plain 12-month strength against own strength, in never-seen and seen years, year by year, and in the crashes.
import sys; sys.argv=["resid.py","long"]; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/swhy"); from resid import *; import pickle
V2={"plain":(pickplain(),20),"own":(pickown(),20),"own, last month too":(pickown(skip=0),20),"own, not divided":(pickown(scale=0.),20),"plain, last month too":(lambda k,h:(lambda u:u[np.argsort(-mom(L,k,u,252,0),kind="stable")][:20])(universe(L,k)),20)}
def go(a): nm,s=a; f,t=V2[nm]; return I.book2(f,s,21,t)[0]
if __name__=="__main__":
    ST=list(range(0,21,3))
    with Pool(4) as q: z=q.map(go,[(nm,s) for nm in V2 for s in ST],chunksize=1)
    R={nm:np.array(z[i*len(ST):(i+1)*len(ST)]) for i,nm in enumerate(V2)}; d=np.array([str(x)[:10] for x in L["dates"]]); pickle.dump((R,d),open(S+"/swhy/long20.pkl","wb")); print("saved",len(d))
