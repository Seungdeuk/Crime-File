const H = await b.tab('host'); await H.viewport(390, 844); const out = []
const lbl = await H.fn(() => [...document.querySelectorAll('button[aria-label$="크게 보기"]')].map((b) => b.getAttribute('aria-label')))
out.push('viewer triggers: ' + JSON.stringify(lbl))
await H.click({ label: lbl[0] }); await sleep(900)
const tf = () => H.fn(() => { const i = document.querySelector('[role=dialog] img'); return i ? getComputedStyle(i).transform : null })
out.push('start ' + await tf())
const cx = 195, cy = 420
await H.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x: cx - 30, y: cy, id: 1 }, { x: cx + 30, y: cy, id: 2 }] })
for (let i = 1; i <= 8; i++) { await H.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x: cx - 30 - i * 12, y: cy, id: 1 }, { x: cx + 30 + i * 12, y: cy, id: 2 }] }); await sleep(30) }
await H.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] }); await sleep(300)
out.push('after pinch-out ' + await tf())
// 더블 탭
const r = await H.fn(() => { const i = document.querySelector('[role=dialog] img').getBoundingClientRect(); return [i.x + i.width / 2, i.y + i.height / 2] })
for (let k = 0; k < 2; k++) { await H.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x: r[0], y: r[1], id: 1 }] }); await H.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] }); await sleep(80) }
await sleep(300); out.push('after double-tap ' + await tf())
// 버튼 확대/원래대로/전체화면 존재
out.push('toolbar: ' + JSON.stringify(await H.fn(() => [...document.querySelectorAll('[role=dialog] button')].map((b) => (b.getAttribute('aria-label') || b.innerText) + ':' + Math.round(b.getBoundingClientRect().height)))))
await H.click({ label: '확대' }); await sleep(300); out.push('after zoom btn ' + await tf())
await H.click({ label: '축소' }); await sleep(300); out.push('after zoom-out btn ' + await tf())
await H.key('0'); await sleep(300); out.push('after key 0 ' + await tf())
// Tab 키 포커스가 다이얼로그 안에 머무는가
await H.key('Tab'); const f1 = await H.eval(`document.activeElement.getAttribute('aria-label')||document.activeElement.tagName`)
await H.key('Tab'); await H.key('Tab'); await H.key('Tab'); await H.key('Tab'); const f2 = await H.eval(`(document.querySelector('[role=dialog]')||document.body).contains(document.activeElement)+':'+(document.activeElement.getAttribute('aria-label')||document.activeElement.tagName)`)
out.push('focus after Tab: ' + f1 + ' | after 5 tabs inside dialog? ' + f2)
await H.key('Escape'); await sleep(400)
out.push('focus returned to: ' + await H.eval(`document.activeElement.getAttribute('aria-label')||document.activeElement.tagName`))
return out
