const t = await b.tab('host'); const out = []
const tok = JSON.parse(Object.values(await t.ls())[0] && (await t.ls())['crimefile:HGRPJ5']).token
const bd = await fetch('http://localhost:8000/api/rooms/HGRPJ5/me/board',{headers:{Authorization:'Bearer '+tok}}).then(r=>r.json())
out.push('server board: '+JSON.stringify(bd).slice(0,300))
await t.reload(); await sleep(1500)
await t.click({ exact: '증거함', tag: '[role=tab],button' }); await sleep(900)
out.push(await t.fn(()=>({memo:document.querySelector('textarea').value, stars:[...document.querySelectorAll('button[aria-pressed=true]')].map(b=>b.getAttribute('aria-label')||b.innerText), pickDom:[...document.querySelectorAll('.eb-pick')].map(b=>b.innerText+':'+b.className+':'+b.getAttribute('aria-checked')+b.getAttribute('aria-pressed'))})))
out.push(await t.fn(()=>[...document.querySelectorAll('*')].filter(e=>e.children.length==0&&/저장/.test(e.innerText||'')).map(e=>e.innerText)))
return out
