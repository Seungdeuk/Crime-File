const P = await b.tab('poll', { context: 'host' }); await P.viewport(360, 740); await P.blockWebSocket()
await P.goto('http://localhost:5173/r/' + store.codeZ)
const seen = []; const t0 = Date.now(); let last = ''
while (Date.now() - t0 < 40000) {
  const txt = await P.fn(() => { const c=[...document.querySelectorAll('.gm-status__chips .cf-badge')].map(e=>e.innerText.trim()).filter(x=>/연결|갱신|재연결|새로고침/.test(x)).join('/'); const bn=document.querySelector('.cf-conn'); return c + ' | banner=' + (bn ? bn.innerText.replace(/\n/g,' ').slice(0,12) : '-') })
  if (txt !== last) { seen.push(((Date.now()-t0)/1000).toFixed(1)+'s '+txt); last = txt }
  await sleep(250)
}
await P.shot(store.SHOT + '/polling-fallback-360.png')
return seen
