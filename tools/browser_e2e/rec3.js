const out = []; const R = await b.tab('rec')
const ins = await R.fn(() => [...document.querySelectorAll('input')].map((i, k) => k))
await R.eval(`document.querySelectorAll('input')[0].focus()`); await R.send('Input.insertText', { text: String(store.seat) })
await R.eval(`document.querySelectorAll('input')[1].focus()`); await R.send('Input.insertText', { text: store.rc })
// 잘못된 코드 먼저
await R.click({ exact: '복구하기' }); await sleep(1200)
out.push('after recover: ' + (await store.phase(R)))
out.push('recovered into same seat? ' + (await R.text()).includes('좌석 1'))
return out
