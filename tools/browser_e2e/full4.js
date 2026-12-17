const H = await b.tab('host'); const out = []
await H.viewport(390, 844)
await H.eval('window.scrollTo(0,0)')
out.push((await H.text()).slice(0, 3500))
out.push(await store.snap(H, 'result-final', { shotAt: [360, 390, 768, 1280], full: false }))
await H.viewport(390, 844); await H.eval('window.scrollTo(0,0)')
return out
