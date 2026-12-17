const t = await b.tab('host'); const out = []
// 긴 라운드 제목 주입(한 글자 세로 줄바꿈 검사) + 시트 닫기 줄 수
for (const w of [[360,740],[390,844]]) for (const pct of [100,150,200]) {
  await t.viewport(w[0], w[1]); await t.eval(`document.documentElement.style.fontSize='${pct}%'`); await t.eval('window.scrollTo(0,0)'); await sleep(500)
  const r = await t.fn(() => { const h2=document.querySelector('.gm-head h2'); const old=h2.textContent; h2.textContent='2라운드 현장 재조사와 증거 대조 토론'; const cs=getComputedStyle(h2); const lh=parseFloat(cs.fontSize)*1.3; const rect=h2.getBoundingClientRect(); const res={lines:Math.round(rect.height/lh), w:Math.round(rect.width), head:Math.round(document.querySelector('.gm-head').getBoundingClientRect().height), vh:innerHeight, pos:getComputedStyle(document.querySelector('.gm-head')).position}; h2.textContent=old; return res })
  out.push(`${w[0]} ${pct}% 긴제목: ${JSON.stringify(r)}`)
  await t.click({ label: '현장 배치도 열기' }); await sleep(500)
  const s = await t.fn(() => { const b=[...document.querySelectorAll('.cf-sheet__head button')].find(x=>x.textContent.trim()==='닫기'); const r=b.getBoundingClientRect(); const lineH=parseFloat(getComputedStyle(b).lineHeight)||parseFloat(getComputedStyle(b).fontSize)*1.4; const range=document.createRange(); range.selectNodeContents(b); const rects=[...range.getClientRects()]; const lines=new Set(rects.map(x=>Math.round(x.top))).size; const h3=document.querySelector('.cf-sheet__head h3').getBoundingClientRect(); return {btn:[Math.round(r.width),Math.round(r.height)], textLines:lines, titleH:Math.round(h3.height), titleW:Math.round(h3.width)} })
  out.push(`${w[0]} ${pct}% 시트 닫기: ${JSON.stringify(s)}`)
  if (w[0]===360 && pct===200) await t.shot(`${store.SHOT}/map-sheet-font200-360.png`)
  await t.click({ label: '닫기' }); await sleep(400)
}
await t.eval(`document.documentElement.style.fontSize=''`); await t.viewport(390,844)
return out
