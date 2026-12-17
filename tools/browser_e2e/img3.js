const H = await b.tab('host'); await H.viewport(390, 844); const out = []
await H.send('Network.setBlockedURLs', { urls: ['*assets/locprev*', '*assets/sitemap*', '*assets/locdetail*', '*assets/evidence*'] })
await H.reload(); await sleep(2500)
await H.click({ text: '현장 배치도', tag: 'button' }); await sleep(2500)
out.push('site map sheet: ' + JSON.stringify((await H.text()).split(String.fromCharCode(10)).filter((l) => /이미지|불러오|다시/.test(l))))
await H.shot(store.SHOT + '/image-error-sheet-390.png')
await H.key('Escape'); await sleep(400)
await H.click({ exact: '증거함', tag: '[role=tab],button' }); await sleep(800)
await H.click({ text: 'Instant photo', nth: 0 }); await sleep(2500)
const lines = (await H.text()).split(String.fromCharCode(10)).filter((l) => /이미지|불러오|다시/.test(l))
out.push('evidence image: ' + JSON.stringify(lines))
out.push('html leaks: ' + JSON.stringify((await H.html()).match(/(assets\/|evidence\/|locdetail|private\/|\.png)[a-zA-Z0-9\/_-]*/g)?.slice(0, 5)))
await H.shot(store.SHOT + '/image-error-evidence-390.png')
await H.send('Network.setBlockedURLs', { urls: [] })
const rb = await H.fn(() => [...document.querySelectorAll('button')].filter((b) => /다시 시도/.test(b.innerText)).map((b) => b.innerText + ':' + Math.round(b.getBoundingClientRect().height)))
out.push('retry buttons: ' + JSON.stringify(rb))
if (rb.length) { await H.click({ text: '다시 시도', tag: 'button' }); await sleep(2000); out.push('after retry: errors=' + (await H.text()).split(String.fromCharCode(10)).filter((l) => /불러오지/.test(l)).length + ' imgs=' + await H.eval(`document.querySelectorAll('img').length`)) }
return out
