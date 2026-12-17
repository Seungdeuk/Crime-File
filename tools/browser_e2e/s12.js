const t = await b.tab('host'); const out = []
await t.viewport(390, 844)
await t.click({ exact: '증거함', tag: '[role=tab],button' }); await sleep(900)
out.push(await t.text().then(x=>x.slice(150,1800)))
return out
