"""python by_kind.py <old edition> <new edition> <out.json>     what differs between two editions, by kind. Reads only. For each table of both: rows gone, new and changed, by column, matched by record id and place in the file among equal ids; columns that only one side has are listed once."""
import collections,csv,json,os,pathlib,sys
import duckdb
A,B=map(pathlib.Path,sys.argv[1:3]); OUT=pathlib.Path(sys.argv[3])
con=duckdb.connect(config={"geometry_minimum_shredding_size":-1}); con.execute(f"load spatial; set threads={os.environ.get('RST_THREADS', 4)}; set memory_limit='{os.environ.get('RST_MEMORY', '8GB')}'; set temp_directory='{os.environ['RST_TMP']}'")
name=lambda r:(r.get("dataset") or r["id"],r["country"],r["state"],r.get("type") or r["theme"])   # the names in the index changed with schema 3.0
idx=lambda h:{name(r):r for r in csv.DictReader(open(h/"index.csv",newline="",encoding="utf-8"))}
a,b=idx(A),idx(B); q=lambda p:"'"+str(p).replace("'","''")+"'"
rows=[]
for k in sorted(a.keys()|b.keys()):
    if k not in b or k not in a: rows.append({"key":k,"kind":"gone" if k not in b else "new table","rows":int((a.get(k) or b.get(k))["rows"])}); continue
    fa,fb=A.parent/a[k]["path"],B.parent/b[k]["path"]
    if a[k]["sha256"]==b[k]["sha256"]: rows.append({"key":k,"kind":"same file","rows":int(a[k]["rows"])}); continue
    d=lambda f:{c:t for c,t,*_ in con.execute(f"describe select * from read_parquet({q(f)})").fetchall()}
    ca,cb=d(fa),d(fb); both=[c for c in ca if c in cb]
    side=lambda c,t:f'ST_AsWKB({t}."{c}")' if ca[c].startswith("GEOMETRY") else f'{t}."{c}"::varchar'
    src=lambda f:f"(select *,row_number() over (partition by rid order by n) k from (select *,sources[1].record_id rid,file_row_number n from read_parquet({q(f)},file_row_number=true)))"
    skip=[c for c in both if c!="sources"]
    lic="x.sources::varchar is distinct from y.sources::varchar"
    r=con.execute(f"""select count(*) filter(y.rid is null),count(*) filter(x.rid is null),count(*) filter(x.rid is not null and y.rid is not null and ({lic})),
      {', '.join(f"count(*) filter(x.rid is not null and y.rid is not null and {side(c,'x')} is distinct from {side(c,'y')})" for c in skip)}
      from {src(fa)} x full join {src(fb)} y on x.rid is not distinct from y.rid and x.k=y.k""").fetchone()
    diff={c:n for c,n in zip(["(rows gone)","(rows new)","sources",*skip],r) if n}
    ex={}
    for c in list(diff):
        if c.startswith("("): continue
        ex[c]=con.execute(f"select left({side(c,'x')}::varchar,160),left({side(c,'y')}::varchar,160) from {src(fa)} x join {src(fb)} y on x.rid is not distinct from y.rid and x.k=y.k where {side(c,'x')} is distinct from {side(c,'y')} order by x.n limit 1").fetchone()
    rows.append({"key":k,"kind":"compared","rows":int(a[k]["rows"]),"diff":diff,"columns_new":[c for c in cb if c not in ca],"columns_gone":[c for c in ca if c not in cb],"example":ex})
    print(*k,int(a[k]["rows"]),diff,flush=True)
OUT.write_text(json.dumps(rows,indent=1,ensure_ascii=False))
print(collections.Counter(r["kind"] for r in rows)); s=collections.Counter(); t=collections.Counter()
for r in rows:
    for c,n in r.get("diff",{}).items(): s[c]+=n; t[c]+=1
print("rows / tables by column:",{c:(s[c],t[c]) for c in s}); print("new columns:",collections.Counter((c,r["key"][3]) for r in rows for c in r.get("columns_new",[])))
if len(sys.argv)>4:  # the index of a build of the same rows elsewhere: a fingerprint holds the rows and the papers, not the day or the computer
    o={name(r):r["fingerprint"] for r in csv.DictReader(open(sys.argv[4],newline="",encoding="utf-8"))}; both=o.keys()&b.keys(); other=sorted(k for k in both if o[k]!=b[k]["fingerprint"])
    print(f"against {sys.argv[4]}: {len(both)-len(other)} of {len(both)} tables have the same fingerprint; others by source:",dict(collections.Counter(k[0] for k in other)),"; only there:",len(o.keys()-b.keys()),"; only here:",len(b.keys()-o.keys()))
