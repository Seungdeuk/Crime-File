const t = await b.tab('host')
const o = { cid: 'bravo', culprit: 'echo' }
const out = []
out.push(await store.snap(t, 'role-card-hidden', { shotAt: [390] }))
out.push(JSON.stringify(await store.scan(t, 'role_read hidden', o)))
await t.click({ tag: 'label', text: '계속 보기' })
await sleep(800)
out.push(await store.snap(t, 'role-card-shown', { shotAt: [360, 390, 768, 1280], full: true }))
out.push(JSON.stringify(await store.scan(t, 'role_read shown', o)))
return out
