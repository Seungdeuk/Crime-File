const t = await b.tab('host'); const o = { cid: 'bravo', culprit: 'echo' }; const out = []
await t.viewport(390, 844)
await t.click({ exact: '조사 확정' }); await sleep(1200)
out.push(await t.text().then(x=>x.slice(180,1300)))
out.push(await t.eval(`document.activeElement.tagName+':'+(document.activeElement.innerText||'').slice(0,20)`))
out.push(await store.snap(t, 'investigation-after-confirm', { shotAt: [390] }))
out.push(JSON.stringify(await store.scan(t, 'investigation-after-atrium', o)))
return out
