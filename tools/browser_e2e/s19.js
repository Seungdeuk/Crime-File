const t = await b.tab('host'); const out = []; const o = { cid: 'bravo', culprit: 'echo' }
await t.viewport(390, 844)
// Test Roof / Garden 카드의 조사 버튼: 텍스트 순서상 마지막 2개
const n = await t.fn(()=>[...document.querySelectorAll('button')].filter(b=>b.innerText.trim()==='이 장소 조사하기').length)
out.push('buttons '+n)
for (let i=0;i<2;i++){
  const cnt = await t.fn(()=>[...document.querySelectorAll('button')].filter(b=>b.innerText.trim()==='이 장소 조사하기'&&!b.disabled).length)
  await t.click({ text: '이 장소 조사하기', nth: cnt-1 }); await sleep(600)
  out.push('sheet: '+await t.fn(()=>(document.querySelector('[role=dialog]')||{}).innerText))
  if (i===0) { // 취소 경로: 취소 후 포커스 복귀 확인
    await t.click({ exact: '취소' }); await sleep(500)
    out.push('focus after cancel: '+await t.eval(`document.activeElement.tagName+':'+(document.activeElement.innerText||'').slice(0,12)`))
    await t.click({ text: '이 장소 조사하기', nth: cnt-1 }); await sleep(600)
  }
  await t.click({ exact: '조사 확정' }); await sleep(1200)
}
out.push(await t.text().then(x=>x.match(/내 남은 조사 기회\n\d \/ \d/)?.[0]))
out.push(JSON.stringify(await store.scan(t, 'inv2-after', o)))
await t.shot(store.SHOT+'/investigation2-done-390.png')
return out
