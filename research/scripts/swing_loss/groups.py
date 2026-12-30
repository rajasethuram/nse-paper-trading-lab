import json,glob,collections,re; S=__import__("os").environ["LAB_TESTS"]+"/twin/root/data/cache/owners/"
G=collections.Counter(); E=collections.defaultdict(collections.Counter)
for f in glob.glob(S+"*.xml.json"):
    for n,g in json.load(open(f)): G[g]+=1; E[g][n.upper()]+=1
for g,c in G.most_common(80): print(c,g,[n[:34] for n,_ in E[g].most_common(3)])
