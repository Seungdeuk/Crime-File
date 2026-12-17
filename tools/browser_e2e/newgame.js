// newgame.js: 변수 SC(시나리오 제목 일부), N(인원) 로 방 생성 + guest 합류. 코드 반환
const t = await b.tab('host')
const code = await store.createRoom(t, SC, N, '수사관')
const g = await b.tab('guest'); await g.goto('http://localhost:5173/r/' + code); await sleep(400)
await g.type('input:not([type=radio])', '조수'); await g.click({ exact: '참가', tag: 'button[type=submit]' }); await sleep(800)
store.code = code
return code
