const t = await b.tab('host'); const out = []
for (const w of [[360,740],[390,844]]) for (const pct of [100,130,150,175,200]) {
  await t.viewport(w[0], w[1]); await t.eval(`document.documentElement.style.fontSize='${pct}%'`); await t.eval('window.scrollTo(0,0)'); await sleep(600)
  const r = await t.fn(() => { const h=document.querySelector('.gm-head'); const hr=h.getBoundingClientRect(); const h2=h.querySelector('h2'); const lh=parseFloat(getComputedStyle(h2).lineHeight)||parseFloat(getComputedStyle(h2).fontSize)*1.3; const tabs=h.querySelector('.cf-tabs'); const tr=[...tabs.querySelectorAll('[role=tab]')].map(e=>Math.round(e.getBoundingClientRect().right)); return {pos:getComputedStyle(h).position, headH:Math.round(hr.height), vh:innerHeight, h2lines:Math.round(h2.getBoundingClientRect().height/lh), h2w:Math.round(h2.getBoundingClientRect().width), tabsH:Math.round(tabs.getBoundingClientRect().height), tabRight:tr, hscroll:document.documentElement.scrollWidth>innerWidth} })
  await t.eval('window.scrollTo(0,400)'); await sleep(300)
  const st = await t.fn(() => { const h=document.querySelector('.gm-head'); return Math.round(h.getBoundingClientRect().top) })
  const fixedPct = r.pos==='sticky' ? Math.round(r.headH/r.vh*100) : 0
  out.push(`${w[0]}px ${pct}%: pos=${r.pos} head=${r.headH}px (${Math.round(r.headH/r.vh*100)}% of vh) stickyShare=${fixedPct}% h2lines=${r.h2lines} h2w=${r.h2w} tabsH=${r.tabsH} tabRight=${r.tabRight} hscroll=${r.hscroll} topAfterScroll=${st}`)
  if ((w[0]===360||w[0]===390) && [175,200].includes(pct)) { await t.eval('window.scrollTo(0,0)'); await sleep(200); await t.shot(`${store.SHOT}/font${pct}-top-${w[0]}.png`); await t.eval('window.scrollTo(0,600)'); await sleep(300); await t.shot(`${store.SHOT}/font${pct}-scrolled-${w[0]}.png`) }
}
await t.eval(`document.documentElement.style.fontSize=''`); await t.viewport(390,844)
return out
