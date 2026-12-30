# one futures file of NSE a month, 2006 to 2026: which stocks have futures
import os,sys,time,datetime as dt,concurrent.futures as cf,subprocess,pickle; S=__import__("os").environ["LAB_TESTS"]+""; out=S+"/twin/fo_raw"
D=[str(x)[:10] for x in pickle.load(open(S+"/swhy/wide_names.pkl","rb"))[0].index]; first={}
for d in D: first.setdefault(d[:7],d)
M="JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()
def url(d):
    y,m,x=d.split("-"); 
    if d>="2024-07-08": return f"https://nsearchives.nseindia.com/content/fo/BhavCopy_NSE_FO_0_0_0_{y}{m}{x}_F_0000.csv.zip"
    return f"https://nsearchives.nseindia.com/content/historical/DERIVATIVES/{y}/{M[int(m)-1]}/fo{x}{M[int(m)-1]}{y}bhav.csv.zip"
def get(d):
    p=f"{out}/{d}.zip"
    if os.path.exists(p) and os.path.getsize(p)>2000: return d,200
    r=subprocess.run(["curl","-s","-m","40","-A","Mozilla/5.0","-o",p,"-w","%{http_code}",url(d)],capture_output=True,text=True); return d,r.stdout
with cf.ThreadPoolExecutor(6) as e: R=list(e.map(get,first.values()))
bad=[x for x in R if str(x[1])!="200"]; print(len(R),"months, failed",len(bad),bad[:12])
