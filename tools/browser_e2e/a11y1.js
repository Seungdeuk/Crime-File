const H = await b.tab('host'); await H.viewport(390, 844); const out = []
await H.eval('window.scrollTo(0,0); document.activeElement.blur()')
const seq = []
for (let i = 0; i < 14; i++) { await H.key('Tab'); seq.push(await H.fn(() => { const e = document.activeElement; const cs = getComputedStyle(e); return (e.tagName + ':' + (e.getAttribute('aria-label') || e.innerText || e.value || '').slice(0, 14).split(String.fromCharCode(10)).join(' ') + ' outline=' + cs.outlineStyle + '/' + cs.outlineWidth + ' ' + cs.outlineColor + ' shadow=' + (cs.boxShadow !== 'none')) })) }
out.push(seq)
// 탭 ARIA
out.push(await H.fn(() => [...document.querySelectorAll('[role=tab]')].map((t) => t.innerText + ' sel=' + t.getAttribute('aria-selected')) .concat([document.querySelector('[role=tablist]') ? 'tablist ok' : 'no tablist'])))
// 시트 포커스 트랩/복귀: 배치도 시트
await H.click({ text: '현장 배치도', tag: 'button' }); await sleep(600)
out.push('sheet: ' + await H.fn(() => { const d = document.querySelector('[role=dialog]'); return d ? [d.getAttribute('aria-modal'), d.getAttribute('aria-label') || d.querySelector('h2,h3')?.innerText, document.activeElement.tagName + ':' + (document.activeElement.getAttribute('aria-label') || document.activeElement.innerText || '').slice(0, 10)] : null }))
await H.shot(store.SHOT + '/site-map-sheet-390.png')
out.push(await store.snap(H, 'site-map-sheet', { shotAt: [] })); await H.viewport(390, 844)
await H.key('Escape'); await sleep(500)
out.push('after Esc: dialog=' + await H.eval(`!!document.querySelector('[role=dialog]')`) + ' focus=' + await H.eval(`document.activeElement.tagName+':'+(document.activeElement.innerText||'').slice(0,10)`))
return out
