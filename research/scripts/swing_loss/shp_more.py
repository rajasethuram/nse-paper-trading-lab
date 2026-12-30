import sys,json,time,threading,concurrent.futures as cf; S=__import__("os").environ["LAB_TESTS"]+""; sys.path.insert(0,S+"/online")
from tradelab.data import nse_owners as w
from tradelab.data.nse_http import NseHttp
L=threading.local()
def mine():
    if not hasattr(L,"c"): L.c=NseHttp()
    return L.c
w.shared=mine; need=json.load(open(S+"/twin/need2.json")); by={}; a=time.time(); done=[0,0,0]; empty=[]
for d,v in need.items():
    for s in v: by.setdefault(s,[]).append(d)
def one(s):
    try: F=w.filings(s,10**9)
    except Exception: F=[]
    if not F: empty.append(s); return
    for u in {next((u for when,u in F if when[:10]<=d),None) for d in by[s]}-{None}:
        try: w.named(u); done[1]+=1
        except Exception: done[2]+=1
    done[0]+=1
with cf.ThreadPoolExecutor(5) as e:
    fs=[e.submit(one,s) for s in sorted(by)]
    while not all(f.done() for f in fs): time.sleep(10); print(f"{done[0]} of {len(by)} companies, {done[1]} filings, failed {done[2]}, without a list {len(empty)}, {time.time()-a:.0f} s",flush=True)
print("done",done,"without a list:",len(empty),empty[:20])
