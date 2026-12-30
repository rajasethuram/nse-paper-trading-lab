import json,glob,collections; S=__import__("os").environ["LAB_TESTS"]+""; c=collections.Counter(); bad=collections.Counter(); ty=collections.Counter()
for f in glob.glob(S+"/ins/res_*.jsonl"):
    for l in open(f):
        r=json.loads(l); q=str(r.get("to") or r.get("toDate") or r.get("q") or r.get("period") or "")[-4:]; c[q]+=1
        if "err" in r: bad[q]+=1
print(sorted(c.items())); print(sorted(bad.items())); print(list(r.items())[:12])
