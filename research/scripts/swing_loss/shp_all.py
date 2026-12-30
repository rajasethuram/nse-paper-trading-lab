# all shareholding filings the test needs, politely (5 at a time), only the names are kept
import sys,json,time,concurrent.futures as cf; sys.path.insert(0,__import__("os").environ["LAB_TESTS"]+"/online"); S=__import__("os").environ["LAB_TESTS"]+""
from tradelab.data import nse_owners as w
from tradelab.data.nse_http import NseHttp
import threading; L=threading.local()
def mine():
    if not hasattr(L,"c"): L.c=NseHttp()
    return L.c
w.shared=mine; need=json.load(open(S+"/twin/need.json")); a=time.time(); done=[0,0,0]; empty=[]
def quarter(d): return d[:4]+"Q"+str((int(d[5:7])-1)//3)
def one(s):
    first,last,qs=need[s]
    try: F=w.filings(s,10**9)
    except Exception as e: F=[]
    if not F: empty.append(s); return
    # every filing that was the newest one at some day of a needed quarter
    ends={q:(f"{q[:4]}-{int(q[5])*3+1:02d}-01",f"{q[:4]}-{int(q[5])*3+3:02d}-31T99") for q in qs}; take=set()
    for lo,hi in ends.values():
        before=[u for d,u in F if d<=lo][:1]; take|=set(before)|{u for d,u in F if lo<d<=hi}
    for u in take:
        try: w.named(u); done[1]+=1
        except Exception as e: done[2]+=1
    done[0]+=1
with cf.ThreadPoolExecutor(5) as e:
    fs=[e.submit(one,s) for s in sorted(need)]
    while not all(f.done() for f in fs): time.sleep(10); print(f"{done[0]} companies, {done[1]} filings, failed {done[2]}, without a list {len(empty)}, {time.time()-a:.0f} s",flush=True)
print("done",done,"without a list:",empty)
