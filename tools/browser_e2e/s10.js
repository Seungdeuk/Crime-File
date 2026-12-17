const t = await b.tab('host'); const out = []
await t.viewport(390, 844)
const lbl = 'Synthetic plain photo placeholder 크게 보기'
await t.click({ label: lbl }); await sleep(800)
out.push(await t.fn(()=>{const d=document.querySelector('[role=dialog]'); return d?{aria:d.getAttribute('aria-modal'), label:d.getAttribute('aria-label'), text:d.innerText.slice(0,200), btns:[...d.querySelectorAll('button')].map(b=>(b.getAttribute('aria-label')||b.innerText)+':'+Math.round(b.getBoundingClientRect().width)+'x'+Math.round(b.getBoundingClientRect().height)), active:document.activeElement.getAttribute('aria-label')||document.activeElement.tagName}:null}))
await t.shot(store.SHOT+'/image-viewer-390.png')
const imgT = () => t.fn(()=>{const i=document.querySelector('[role=dialog] img'); return i? getComputedStyle(i).transform+' | '+i.parentElement.style.transform:null})
out.push('t0 '+await imgT())
await t.key('+'); out.push('after + '+await imgT())
await t.key('+'); out.push('after ++ '+await imgT())
await t.key('-'); out.push('after - '+await imgT())
// 버튼으로 확대
const b1 = await t.fn(()=>[...document.querySelectorAll('[role=dialog] button')].map(b=>b.getAttribute('aria-label')||b.innerText))
out.push(b1)
await t.key('Escape'); await sleep(500)
out.push('closed dialog? '+await t.eval(`!!document.querySelector('[role=dialog]')`)+' active='+await t.eval(`document.activeElement.getAttribute('aria-label')||document.activeElement.tagName`))
return out
