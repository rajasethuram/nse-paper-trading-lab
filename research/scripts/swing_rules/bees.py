# Nifty for 2006-2015 from the price of its oldest fund (NiftyBeES, one tenth of the index), then the index itself.
import glob,io,os,zipfile,sqlite3; from multiprocessing import Pool; import pandas as pd; S=__import__("os").environ["LAB_TESTS"]+""
def one(p):
    with zipfile.ZipFile(p) as z: df=pd.read_csv(io.BytesIO(z.read(z.namelist()[0])),dtype=str)
    df.columns=[c.strip() for c in df.columns]; x=df[(df["SYMBOL"].str.strip()=="NIFTYBEES")&(df["SERIES"].str.strip()=="EQ")]; d=os.path.basename(p)[3:11]; return f"{d[:4]}-{d[4:6]}-{d[6:]}",(float(x["CLOSE"].iloc[0]) if len(x) else None)
if __name__=="__main__":
    with Pool(4) as q: a=pd.Series(dict(q.map(one,sorted(glob.glob(S+"/labanc/raw/*.zip")),chunksize=32))).astype(float).ffill()*10
    z=[]
    for db in("labold","labroot"): c=sqlite3.connect(f"file:{S}/{db}/data/tradelab.sqlite?mode=ro",uri=True); z.append(pd.Series(dict(c.execute("select date,close from index_bars where name='Nifty 50'"))).astype(float))
    b=pd.concat(z).sort_index(); b=b[~b.index.duplicated(keep="last")]; j=a.index.intersection(b.index); print("common days",len(j),"ratio",(a[j]/b[j]).describe()[["min","mean","max"]].round(4).to_dict()); s=pd.concat([a[a.index<b.index[0]],b]); s.to_pickle(S+"/swhy/nifty_long.pkl"); print(len(s),s.index[0],s.index[-1],s.iloc[[0,500,700,-1]].round(0).to_dict(),"biggest day moves",s.pct_change().abs().nlargest(4).round(3).to_dict())
