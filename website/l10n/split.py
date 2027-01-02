"""Cut the English page into strings by position.
usage: split.py page.html en.json   ->  [{id, en}] in page order.
Names come from keys.json beside this file (fixed names, the same in every language: 069-pre stays 069-pre).
When the page has more or fewer strings than keys.json, the names are plain positions and a warning is printed:
add the new name (such as 028a-p) to keys.json at its place and run again."""
import json,os,re,sys
RX=re.compile(r'<(title|h1|h2|h3|h4|p|dt|dd|summary|pre|button|label)\b[^>]*>(?P<b>.*?)</\1>'
 r'|<li>(?P<li>.*?)</li>'
 r'|<meta (?:name="description"|property="og:(?:title|description|image:alt)") content="(?P<m>[^"]*)"'
 r'|<a class="skip"[^>]*>(?P<sk>.*?)</a>'
 r'|<nav aria-label="(?P<nl>[^"]*)"|(?<=</a>)<a href="[^"]*"(?: aria-current="page")?>(?P<na>[^<]*)</a>(?=<a|</nav>)|(?<=Site">)<a [^>]*>(?P<nf>[^<]*)</a>'
 r'|placeholder="(?P<ph>[^"]*)"|textContent = "(?P<js>[^"]*)"',re.S)
def cut(src):
    out=[]
    for n,m in enumerate(RX.finditer(src),1):
        k=next(k for k,v in m.groupdict().items() if v is not None)
        tag=(m.group(1) or 'b') if k=='b' else {'li':'li','m':'meta','sk':'skip','nl':'navlabel','na':'nav','nf':'nav','ph':'placeholder','js':'js'}[k]
        out.append((f'{n:03d}-{tag}',m.start(k),m.end(k),m.group(k)))
    return out
if __name__=='__main__':
    s=cut(open(sys.argv[1]).read())
    K=json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'keys.json')))
    if len(K)==len(s): s=[(k,a,b,t) for k,(_,a,b,t) in zip(K,s)]
    else: print(f'WARNING: {len(s)} strings on the page, {len(K)} names in keys.json')
    json.dump([{'id':i,'en':t} for i,_,_,t in s],open(sys.argv[2],'w'),ensure_ascii=False,indent=1)
    print(len(s))
