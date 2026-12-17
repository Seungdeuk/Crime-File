const t = await b.tab('host'); const out = []
await t.viewport(390, 844)
out.push(t.net.filter(r=>r.url.includes('/assets/')).map(r=>r.status+' '+r.url.replace(/^https?:\/\/[^/]+/,'')))
await t.click({ text: '이 장소 조사하기', nth: 0 }); await sleep(700)
out.push(await t.text().then(x=>x.slice(0,1500)))
out.push(await store.snap(t, 'investigation-confirm-sheet', { shotAt: [390, 1280] }))
out.push(await t.eval(`JSON.stringify([document.activeElement.tagName, document.activeElement.getAttribute('aria-label'), document.querySelector('[role=dialog]')?.getAttribute('aria-modal')])`))
return out
