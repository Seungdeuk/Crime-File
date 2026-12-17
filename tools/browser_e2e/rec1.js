const out = []; const CODE = store.code
let H = await b.tab('host')
// 1) 새로고침
await H.reload(); await sleep(1500)
out.push('reload: ' + (await store.phase(H)))
// 2) 탭 닫고 재오픈 (같은 컨텍스트 -> localStorage 유지)
await b.closeTab('host'); H = await b.tab('host', { context: 'host' }); await H.viewport(390, 844)
await H.goto('http://localhost:5173/r/' + CODE); await sleep(2000)
out.push('reopen: ' + (await store.phase(H)))
// 3) 복구 코드 발급
await H.click({ exact: '복구 코드 발급' }); await sleep(1200)
const txt = await H.text(); const m = txt.match(/[A-Z0-9]{4}-[A-Z0-9]{4}/)
out.push('recovery code shown: ' + (m ? m[0] : 'NONE'))
out.push(await store.snap(H, 'recovery-code-issued', { shotAt: [390] }))
store.rc = m && m[0]
const st = await store.api(H, CODE, 'state'); store.seat = st.you.seatNo
out.push('seat ' + store.seat)
await H.viewport(390, 844); await H.eval('window.scrollTo(0,document.body.scrollHeight)'); await sleep(300); await H.shot(store.SHOT + '/recovery-code-390.png')
return out
