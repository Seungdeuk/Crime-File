const out = []; const CODE = store.code
out.push(JSON.stringify(store.report.screens['recovery-code-issued'][390].lowContrast))
const R = await b.tab('rec'); await R.viewport(390, 844)
await R.goto('http://localhost:5173/r/' + CODE); await sleep(1200)
out.push((await R.text()).slice(0, 300))
await R.shot(store.SHOT + '/join-started-room-390.png')
out.push(await R.fn(() => [...document.querySelectorAll('input')].map((i) => i.placeholder + '|' + i.type + '|' + i.getAttribute('aria-label'))))
return out
