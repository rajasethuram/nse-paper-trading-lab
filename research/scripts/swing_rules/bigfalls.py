# Which one-day falls of more than 40% were real (my tables count them as zero)? Real: the price opened near the old price and fell during the day, or stayed low with no split.
import glob,io,os,zipfile,sys,json; from multiprocessing import Pool; import numpy as np,pandas as pd; S=__import__("os").environ["LAB_TESTS"]+""
def one(p):
    with zipfile.ZipFile(p) as z: df=pd.read_csv(io.BytesIO(z.read(z.namelist()[0])),dtype=str)
    df.columns=[c.strip() for c in df.columns]; df=df[df["SERIES"].str.strip()=="EQ"]; d=os.path.basename(p)[3:11]; o,c,q,t=(pd.to_numeric(df[x],errors="coerce") for x in("OPEN","CLOSE","PREVCLOSE","TOTTRDVAL")); m=(c/q-1<-.4)&(t>2e7); return [(d,s.strip(),round(a/b,3),round(e/b,3),int(v/1e5)) for s,a,b,e,v in zip(df["SYMBOL"][m],o[m],q[m],c[m],t[m])]
if __name__=="__main__":
    P=[p for p in sorted(glob.glob(S+"/labanc/raw/*.zip"))]
    with Pool(4) as q: R=[x for y in q.map(one,P,chunksize=32) for x in y]
    A={}
    for s,ex,sub,_ in json.load(open(S+"/labanc/actions.json")):
        try: A.setdefault((s,pd.to_datetime(ex,format="%d-%b-%Y").strftime("%Y%m%d")),[]).append(sub)
        except Exception: pass
    n=0
    for d,s,o,c,t in R:
        a=A.get((s,d))
        if not a or not any(k in " ".join(a).lower() for k in("split","bonus","bon","fv","spl","sub")): n+=1; print(d,s,"open",o,"close",c,"lakh",t,a or "")
    print(len(R),"falls over 40%, without a split notice:",n)
