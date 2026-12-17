const H = await b.tab('host'); const out = []
await H.eval('window.scrollTo(0,0)')
await H.viewport(360, 740)
await H.click({ tag: 'label', text: '계속 보기' }).catch(() => {}); await sleep(500)
await H.eval(`document.documentElement.style.fontSize='200%'`); await sleep(500)
const a = await store.audit(H)
out.push(`200% @360: hscroll=${a.hscroll} scrollW=${a.scrollW} overflowEls=${JSON.stringify(a.overflowEls)} clipped=${JSON.stringify(a.clipped)}`)
await H.shot(store.SHOT + '/font200-role-360.png')
// 다른 화면: 진행 탭 상단
await H.eval('window.scrollTo(0,0)'); await sleep(200); await H.shot(store.SHOT + '/font200-top-360.png')
await H.viewport(768, 1024); await sleep(300); const a2 = await store.audit(H); out.push(`200% @768: hscroll=${a2.hscroll} ${JSON.stringify(a2.overflowEls)}`)
await H.eval(`document.documentElement.style.fontSize=''`)
// reduced motion
await H.viewport(390, 844); await H.reducedMotion(true); await sleep(300)
out.push('reduced-motion media: ' + await H.eval(`matchMedia('(prefers-reduced-motion: reduce)').matches`))
out.push('animations running (reduced): ' + await H.eval(`document.getAnimations().filter(a=>a.playState==='running'&&a.effect&&a.effect.getTiming().iterations===Infinity).map(a=>a.animationName||a.constructor.name)`))
out.push('transition/animation durations non-zero (reduced): ' + await H.fn(() => [...document.querySelectorAll('body *')].filter((e) => { const c = getComputedStyle(e); return parseFloat(c.animationDuration) > 0.05 && c.animationName !== 'none' }).slice(0, 6).map((e) => e.className + ':' + getComputedStyle(e).animationName + ':' + getComputedStyle(e).animationDuration)))
await H.reducedMotion(false); await sleep(300)
out.push('animations running (normal): ' + await H.eval(`document.getAnimations().filter(a=>a.playState==='running').length`))
return out
