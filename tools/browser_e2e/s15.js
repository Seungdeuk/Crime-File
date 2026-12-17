const t = await b.tab('host'); const out = []; const o = { cid: 'bravo', culprit: 'echo' }
await t.viewport(390, 844)
out.push(await store.phase(t))
await t.click({ exact: '진행', tag: '[role=tab],button' }); await sleep(700)
await t.click({ text: '이 장소 조사하기', nth: 0 }); await sleep(600)
await t.click({ exact: '조사 확정' }); await sleep(1200)
out.push(await t.text().then(x=>x.slice(120,520)))
out.push(await t.fn(()=>[...document.querySelectorAll('button')].filter(b=>/이 장소 조사하기|조사 기회/.test(b.innerText)).map(b=>b.innerText+':'+b.disabled+':'+b.getAttribute('aria-disabled'))))
out.push(JSON.stringify(await store.scan(t, 'after-2nd-location', o)))
await t.shot(store.SHOT+'/investigation-charges-0-390.png')
return out
