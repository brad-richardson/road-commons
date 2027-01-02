"""Build site/ from the English page and strings.json (id, en, pt).
Stops when the English page has changed against the table, and names each changed string."""
import json,re,shutil,os,sys
sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)),'..','..'))  # the repo
from rst import hosting
from split import cut
H=os.path.dirname(os.path.abspath(__file__)); SRC=os.path.normpath(H+'/../../reuse/docs')
src=open(SRC+'/license-request.html').read(); tab=json.load(open(H+'/strings.json')); s=cut(src)
L=json.load(open(H+'/lang.json')); D=L['dir']   # language folder, codes, all language versions of the page
if len(s)!=len(tab): sys.exit(f'{len(s)} strings on the page, {len(tab)} in the table: run split.py and align the table')
bad=[(i,t) for (i,_,_,t),r in zip(s,tab) if t!=r['en']]
if bad: sys.exit('English changed, translate again:\n'+'\n'.join(f'{i}: {t}' for i,t in bad))
out='';cur=0
for (i,a,b,t),r in zip(s,tab):
    # links and tags must be the same in number; an address may change only as listed in the brief
    if len(re.findall('<',t))!=len(re.findall('<',r['pt'])): print('tag count differs',r['id'])
    # the two emails have a greeting and a signature that the English does not have
    more=L['more_brackets'].get(r['id'],0)
    if t.count('[')+more!=r['pt'].count('['): print('brackets differ',r['id'])
    out+=src[cur:a]+r['pt'];cur=b
out+=src[cur:]
B=hosting.SITE+'/'
alt=''.join(f'<link rel="alternate" hreflang="{l}" href="{B}{p}">\n' for l,p in L['alternates'])
def one(t,a,b):
    assert t.count(a)==1,(a,t.count(a)); return t.replace(a,b)
canon='<link rel="canonical" href="'+B+'license-request.html">\n'
en=one(src,canon,canon+alt)
p=one(out,canon,f'<link rel="canonical" href="{B}{D}/license-request.html">\n'+alt)
p=one(p,'<html lang="en">',f'<html lang="{L["lang"]}">')
p=one(p,f'property="og:url" content="{B}license-request.html"',f'property="og:url" content="{B}{D}/license-request.html"')
p=one(p,'<meta property="og:site_name"',f'<meta property="og:locale" content="{L["og"]}">\n<meta property="og:site_name"')
# relative links of the English page go one folder up; the page itself stays here
p=re.sub(r'(href|action)="(?!https?:|#)([^"]+)"',r'\1="../\2"',p)
p=one(p,'<a href="../license-request.html" aria-current="page">','<a href="license-request.html" aria-current="page">')
p=re.sub(r'(<a (?:class="name" )?href="\.\./[^"]*")',r'\1 hreflang="en"',p)
X=json.load(open(H+'/extra.json'))   # sentences that the English page does not have
p=one(p,'<link rel="stylesheet" href="../style.css">','<link rel="stylesheet" href="../style.css">\n<style>nav { flex-wrap: wrap; row-gap: 0; } .lang { font-size: .9375rem; margin-bottom: .4rem; } h1, h2, h3 { overflow-wrap: break-word; } @media (max-width: 23.5rem) { nav { justify-content: flex-start; gap: 0 .9rem; } }</style>')
p=one(p,'<section>\n  <h1>','<section>\n  <p class="soft lang">'+X['top']+'</p>\n  <h1>')
p=one(p,'<footer>\n','<footer>\n  <p>'+X['error']+'</p>\n')
os.makedirs(H+'/site/'+D,exist_ok=True); shutil.copytree(SRC+'/fonts',H+'/site/fonts',dirs_exist_ok=True)
for f in ('style.css','favicon.png'): shutil.copy(SRC+'/'+f,H+'/site/'+f)
open(H+'/site/license-request.html','w').write(en); open(H+'/site/'+D+'/license-request.html','w').write(p)
print('built',len(p))
