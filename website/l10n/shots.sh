#!/bin/bash
# pictures at 1280 and 360, light; and a test for sideways overflow at 320, 360, 1280 with all three texts open
P=$(cd "$(dirname "$0")" && pwd); CH=("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --user-data-dir=$P/prof --allow-file-access-from-files --blink-settings=preferredColorScheme=1 --hide-scrollbars --virtual-time-budget=4000)
D=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1]))['dir'])" "$P/lang.json"); PG=${1:-$D/license-request.html}; T=${2:-}
# headless Chrome has a smallest window of about 500 px, so 360 px is shown in frames: the page in columns of 2600 px, texts open
cat > $P/shots/f.html <<H
<!doctype html><meta charset=utf-8><style>body{margin:0;background:#777;display:flex;gap:20px}div{width:360px;height:2600px;overflow:hidden;background:#fff;position:relative}iframe{border:0;width:360px;height:10400px;position:absolute;left:0}</style>
<div><iframe style="top:0" src="../site/$PG"></iframe></div><div><iframe style="top:-2600px" src="../site/$PG"></iframe></div><div><iframe style="top:-5200px" src="../site/$PG"></iframe></div><div><iframe style="top:-7800px" src="../site/$PG"></iframe></div>
<script>onload=()=>{for(const f of document.querySelectorAll('iframe'))for(const d of f.contentDocument.querySelectorAll('details'))d.open=true}</script>
H
cat > $P/shots/t.html <<H
<!doctype html><meta charset=utf-8><body><script>
let n=0;const W=[320,360,768,1280];for(const w of W){const f=document.createElement('iframe');f.style='width:'+w+'px;height:900px';f.src='../site/$PG';f.onload=()=>{const d=f.contentDocument;for(const x of d.querySelectorAll('details'))x.open=true;
const o=[...d.querySelectorAll('body *')].filter(e=>e.getBoundingClientRect().right>w+1&&!e.closest('pre')).map(e=>e.tagName+':'+e.textContent.trim().slice(0,40));
document.body.append('RESULT '+w+' scrollWidth='+d.documentElement.scrollWidth+' height='+d.documentElement.scrollHeight+' out='+o.join('|')+'\n')};document.body.append(f)}</script>
H
"${CH[@]}" --window-size=1280,3200 --screenshot=$P/shots/1280$T.png "file://$P/site/$PG" 2>/dev/null
"${CH[@]}" --window-size=1500,2600 --screenshot=$P/shots/360$T.png "file://$P/shots/f.html" 2>/dev/null
"${CH[@]}" --dump-dom "file://$P/shots/t.html" 2>/dev/null | grep -o 'RESULT.*'
