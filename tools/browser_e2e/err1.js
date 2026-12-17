const out = []; const E = await b.tab('err'); await E.viewport(390, 844)
for (const [name, url] of [['room-not-found', '/r/ZZZZZZ'], ['episode-not-found', '/episodes/nope'], ['bad-code-route', '/r/ab']]) {
  await E.goto('http://localhost:5173' + url); await sleep(1500)
  out.push(name + ': ' + (await E.text()).replace(/\n+/g, ' / ').slice(0, 200))
  out.push(await store.snap(E, 'err-' + name, { shotAt: name === 'room-not-found' ? [390] : [] }))
}
// 잘못된 복구 코드
const R = await b.tab('rec2'); await R.viewport(390, 844); await R.goto('http://localhost:5173/r/' + store.code); await sleep(1000)
await R.eval(`document.querySelectorAll('input')[0].focus()`); await R.send('Input.insertText', { text: '2' })
await R.eval(`document.querySelectorAll('input')[1].focus()`); await R.send('Input.insertText', { text: 'AAAA-BBBB' })
await R.click({ exact: '복구하기' }); await sleep(1200)
out.push('bad recover msg: ' + (await R.text()).replace(/\n+/g, ' / ').slice(150, 500))
await R.shot(store.SHOT + '/recover-bad-code-390.png')
return out
