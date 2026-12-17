const H = await b.tab('host'); await H.viewport(390, 844); const out = []
await H.send('Network.setBlockedURLs', { urls: ['*assets/locprev*', '*assets/sitemap*', '*assets/locdetail*', '*assets/evidence*', '*assets/victim*'] })
await H.reload(); await sleep(3000)
const txt = await H.text()
out.push('error lines: ' + JSON.stringify(txt.split(String.fromCharCode(10)).filter((l) => /이미지|불러오|다시 시도/.test(l))))
out.push('leaks in DOM (assets/, ids): ' + JSON.stringify((await H.html()).match(/assets\/[a-z0-9\/_-]+|ev-[a-z-]+|\.png/g)?.filter((x) => !x.includes('locprev')).slice(0, 5)))
out.push('img alt/aria: ' + JSON.stringify(await H.fn(() => [...document.querySelectorAll('[role=img],img')].map((i) => i.getAttribute('alt') || i.getAttribute('aria-label')).slice(0, 6))))
await H.shot(store.SHOT + '/image-error-390.png')
out.push(await store.snap(H, 'image-error', { shotAt: [] })); await H.viewport(390, 844)
await H.send('Network.setBlockedURLs', { urls: [] })
const rb = await H.fn(() => [...document.querySelectorAll('button')].filter((b) => /다시 시도/.test(b.innerText)).map((b) => b.innerText + ':' + Math.round(b.getBoundingClientRect().height)))
out.push('retry buttons: ' + JSON.stringify(rb))
if (rb.length) { await H.click({ text: '다시 시도', tag: 'button' }); await sleep(1500); out.push('after retry error lines: ' + (await H.text()).split(String.fromCharCode(10)).filter((l) => /불러오지/.test(l)).length) }
return out
