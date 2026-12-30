# Neighbours of the own-strength rule on the never-seen years: does it hang on one setting?
import sys; sys.argv=["resid.py","long"]; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/swhy"); from resid import *
V["own, 10, last month too"]=(pickown(10,skip=0),10); V["own, 30, last month too"]=(pickown(30,skip=0),30); V["own, 20 of 100, last month too"]=(pickown(20,100,skip=0),20); V["own, 20 of 300, last month too"]=(pickown(20,300,skip=0),20); V["own 6 months, last month too"]=(pickown(far=126,skip=0),20); V["own 9 months, last month too"]=(pickown(far=189,skip=0),20); V["own 18 months, last month too"]=(pickown(far=378,skip=0),20); V["own, last week left out"]=(pickown(skip=5),20)
def go(a): nm,s=a; f,t=V[nm]; return I.book2(f,s,21,t)[0]
if __name__=="__main__":
    ST=[0,7,14]
    with Pool(4) as q: z=q.map(go,[(nm,s) for nm in V for s in ST],chunksize=1)
    d=np.array([str(x)[:10] for x in L["dates"]]); g=(d>="2007-08-15")&(d<="2016-06-30"); g2=(d>="2016-07-01"); R={nm:np.array(z[i*3:i*3+3]) for i,nm in enumerate(V)}
    def st(X): x=X; y=(np.prod(1+x,1)**(250/x.shape[1])-1)*100; nav=np.cumprod(1+x,1); m=x.mean(0); return f"{np.median(y):5.1f}% a year, sharpe {m.mean()/m.std()*250**.5:.2f}"
    for nm,X in R.items():
        b=None
        if nm.startswith("own, 10"): b="plain, 10 of 200"
        elif nm.startswith("own, 30"): b="plain, 30 of 200"
        elif nm.startswith("own, 20 of"): b=nm.replace("own","plain").replace(", last month too","")
        elif not nm.startswith("plain"): b="plain, 20 of 200"
        s=f"{nm:34} never seen: {st(X[:,g])}"
        if b: a,t=alpha(X[:,g].mean(0),R[b][:,g].mean(0)); s+=f" beyond plain {a:+5.1f} t {t:+.1f}"
        s+=f" | 2016-26: {st(X[:,g2])}"
        if b: a,t=alpha(X[:,g2].mean(0),R[b][:,g2].mean(0)); s+=f" beyond plain {a:+5.1f} t {t:+.1f}"
        print(s)
