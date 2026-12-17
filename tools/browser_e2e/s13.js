const t = await b.tab('host'); const out = []; const o = { cid: 'bravo', culprit: 'echo' }
await t.viewport(390, 844)
out.push(await t.fn(()=>{const i=document.querySelector('input[aria-label="증거 제목 검색"]'); const p=i.closest('label,div'); const r=p.getBoundingClientRect(); return {inp:i.getBoundingClientRect().height, fs:getComputedStyle(i).fontSize, wrap:[p.tagName,Math.round(r.width),Math.round(r.height)]}}))
if(!store.boardSnap){ store.boardSnap=1; out.push(await store.snap(t, 'evidence-board', { shotAt: [360, 390, 768, 1280] })) }
// 검색
await t.type('input[aria-label="증거 제목 검색"]', 'ledger'); await sleep(500)
out.push('search ledger -> '+await t.fn(()=>[...document.querySelectorAll('button')].filter(b=>/^\d /.test(b.innerText)).map(b=>b.innerText.split(String.fromCharCode(10))[1])))
await t.type('input[aria-label="증거 제목 검색"]', 'zzz'); await sleep(400)
out.push('search zzz -> '+(await t.text()).includes('없') + ' ' + await t.fn(()=>[...document.querySelectorAll('p,div')].filter(e=>e.children.length==0&&/검색|없습니다/.test(e.innerText)).map(e=>e.innerText).slice(0,3)))
await t.type('input[aria-label="증거 제목 검색"]', ''); await sleep(300)
// 별표
out.push('star labels before -> '+await t.fn(()=>[...document.querySelectorAll('button[aria-label*="Visitor ledger"]')].map(b=>b.getAttribute('aria-label')+'|'+b.getAttribute('aria-pressed')+'|'+b.innerText)))
if (!(await t.fn(()=>!!document.querySelector('button[aria-label*="Visitor ledger"][aria-pressed=true]')))) { await t.click({ label: 'Visitor ledger 내 별표' }); await sleep(800) }
out.push('star labels after -> '+await t.fn(()=>[...document.querySelectorAll('button[aria-label*="Visitor ledger"]')].map(b=>b.getAttribute('aria-label')+'|'+b.getAttribute('aria-pressed')+'|'+b.innerText)))
await t.click({ exact: '중요(별표)' }); await sleep(400)
out.push('filter star -> '+await t.fn(()=>[...document.querySelectorAll('button')].filter(b=>/^\d /.test(b.innerText)).map(b=>b.innerText.split(String.fromCharCode(10))[1])))
await t.click({ exact: '공개' }); await sleep(400)
out.push('filter public -> '+(await t.text()).includes('공개된 증거가 아직 없습니다'))
await t.click({ exact: '전체' }); await sleep(300)
// 메모
await t.type('textarea[aria-label="개인 메모"]', '메모 테스트 SENTINEL_NOTE_QA 한글입력'); await sleep(2500)
out.push('memo status -> '+await t.fn(()=>[...document.querySelectorAll('*')].filter(e=>e.children.length==0&&/저장/.test(e.innerText)).map(e=>e.innerText)))
// 임시 지목
await t.click({ exact: 'Eli Echo' }); await sleep(800)
out.push('suspect -> '+await t.fn(()=>[...document.querySelectorAll('button')].filter(b=>/Eli Echo|Cal Charlie/.test(b.innerText)).map(b=>b.innerText+':'+b.getAttribute('aria-pressed')+':'+b.className)))
out.push(JSON.stringify(await store.scan(t, 'board', o)))
return out
