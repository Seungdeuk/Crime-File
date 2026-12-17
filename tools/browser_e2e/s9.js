const t = await b.tab('host'); const out = []
await t.viewport(390, 844)
await t.click({ text: 'Instant photo', nth: 0 }); await sleep(1000)
out.push(await t.text().then(x=>x.slice(0,900)))
out.push(await t.fn(()=>[...document.querySelectorAll('[role=dialog]')].map(d=>d.getAttribute('aria-label')+'|'+d.innerText.slice(0,200))))
await t.shot(store.SHOT+'/evidence-viewer-390.png')
return out
