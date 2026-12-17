const t = await b.tab('host'); const g = await b.tab('guest'); const o = { cid: 'bravo', culprit: 'echo' }; const out = []
await g.viewport(390,844); await t.viewport(390,844)
await g.click({ exact: '준비 완료' }); await t.click({ exact: '준비 완료' }); await sleep(500)
await t.click({ exact: '게임 시작' }); await sleep(1500)
await store.consent(['host', 'guest']); await sleep(2500)
out.push(await store.phase(t))
out.push(await store.snap(t, 'briefing', { shotAt: [390], full: true }))
out.push(JSON.stringify((await store.scan(t, 'briefing', o)).violations))
return out
