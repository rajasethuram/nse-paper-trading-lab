import json,re,sys,subprocess; S=__import__("os").environ["LAB_TESTS"]+""; sys.path.insert(0,"/home/user/nse-paper-trading-lab"); from tradelab.data.corp_actions import factor as new
src=subprocess.run(["git","-C","/home/user/nse-paper-trading-lab","show","HEAD:tradelab/data/corp_actions.py"],capture_output=True,text=True).stdout; ns={}; body=src[src.index("SKIP ="):src.index("def fetch(con")]; exec("import re\nfrom __future__ import annotations\n".replace("import re\nfrom __future__ import annotations\n","from __future__ import annotations\nimport re\n")+body,ns); old=ns["factor"]
A=json.load(open(S+"/labanc/actions.json"))
for i in "1234": A+=json.load(open(f"{S}/labanc/acts_{i}.json"))
d={}
for x in A:
    t=x[2] or ""; a,b=old(t),new(t)
    if (a or 1)!=(b or 1): d.setdefault((re.sub(r"\d+","#",t.lower())[:70],),[]).append((x[0],x[1],t[:110],a and round(a,3),b and round(b,3)))
print(len(A),"subjects, changed",sum(map(len,d.values())),"kinds",len(d))
for k,v in sorted(d.items(),key=lambda z:-len(z[1]))[:45]: print(len(v),v[0])
print("used:",sum(1 for x in A if new(x[2] or "")),"before:",sum(1 for x in A if old(x[2] or "")))
