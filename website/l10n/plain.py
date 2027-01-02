"""check/pt.txt: only the Portuguese, numbered, links as [text -> address]; no English source in it."""
import json,re,html
X=json.load(open('extra.json'));o=[]
f=lambda t:html.unescape(re.sub(r'<[^>]+>','',re.sub(r'<a [^>]*?href="([^"]*)"[^>]*>(.*?)</a>',r'\2 {link: \1}',t)))
o.append('topo: '+f(X['top']))
for r in json.load(open('strings.json')): o.append(r['id'].split('-')[0]+': '+f(r['pt']))
o.append('rodapé: '+f(X['error']))
open('check/pt.txt','w').write('\n\n'.join(o)+'\n')
