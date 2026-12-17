const H = await b.tab('host'); await H.viewport(390, 844); const out = []
await H.eval('window.scrollTo(0,0)')
H.clearLogs()
const res = await H.eval(`(async()=>{ let n=0, clicks=0; const t0=Date.now(); while(Date.now()-t0<22000){ const b=[...document.querySelectorAll('button')].find(x=>/^동의 취소$|다음 단계로 진행 동의/.test(x.innerText.trim())&&!x.disabled); if(b){ b.click(); clicks++ } await new Promise(r=>setTimeout(r,60)) } return clicks })()`)
out.push('clicks ' + res)
out.push('statuses: ' + JSON.stringify([...H.net.filter((r) => /round\/(un)?ready/.test(r.url)).reduce((m, r) => (m.set(r.status, (m.get(r.status) || 0) + 1), m), new Map())]))
await sleep(500)
const txt = await H.text()
out.push('visible msgs: ' + txt.split(String.fromCharCode(10)).filter((l) => /너무|잠시|많|제한|다시 시도|429|속도/.test(l)).join(' | '))
await H.shot(store.SHOT + '/rate-limited-390.png')
const r429 = H.net.find((r) => r.status === 429)
out.push('429 body: ' + (r429 && r429.body))
return out
