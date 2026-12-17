const P = await b.tab('down', { context: 'host' }); await P.viewport(360, 740)
await P.goto('http://localhost:5173/r/' + store.codeZ).catch(()=>{})
const t0 = Date.now(); const seen = []; let last=''
while (Date.now() - t0 < 25000) {
  const txt = (await P.text()).split(String.fromCharCode(10)).filter(l=>l.trim()).slice(0,6).join(' / ').slice(0,140)
  if (txt !== last) { seen.push(((Date.now()-t0)/1000).toFixed(1)+'s '+txt); last = txt }
  if (/서버에 연결할 수 없습니다/.test(txt)) break
  await sleep(500)
}
const hasRetry = await P.fn(()=>[...document.querySelectorAll('button')].map(b=>b.innerText.trim()))
await P.shot(store.SHOT + '/err-offline-5xx-360.png')
return {seen, buttons: hasRetry}
