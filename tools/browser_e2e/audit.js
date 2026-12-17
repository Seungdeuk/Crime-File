// 페이지에 주입해 레이아웃·접근성 기본 지표를 측정한다. 결과: {scrollW, innerW, hscroll, small:[...], smallInputs:[...], lowContrast:[...], unnamed:[...]}
(() => {
  const pr = (c) => { const m = c.match(/rgba?\(([^)]+)\)/); if (!m) return [0, 0, 0, 0]; const p = m[1].split(/[ ,\/]+/).filter(Boolean).map(Number); return [p[0], p[1], p[2], p[3] ?? 1] }
  const lin = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4) }
  const lum = ([r, g, b]) => 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)
  const blend = (fg, bg) => [0, 1, 2].map((i) => fg[i] * fg[3] + bg[i] * (1 - fg[3])).concat(1)
  const vis = (e) => { const r = e.getBoundingClientRect(); const cs = getComputedStyle(e); return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none' && cs.opacity !== '0' }
  const sel = (e) => { let s = e.tagName.toLowerCase(); if (e.id) s += '#' + e.id; const c = (e.getAttribute('class') || '').trim().split(/\s+/).slice(0, 2).join('.'); if (c) s += '.' + c; return s }
  const bgOf = (e) => { // 배경색 추정 (그라디언트/이미지는 unknown)
    let layers = []; let el = e; let unknown = false
    while (el && el.nodeType === 1) {
      const cs = getComputedStyle(el)
      if (cs.backgroundImage && cs.backgroundImage !== 'none') unknown = true
      const c = pr(cs.backgroundColor)
      if (c[3] > 0) { layers.push(c); if (c[3] >= 1) break }
      el = el.parentElement
    }
    let base = [255, 255, 255, 1]
    for (let i = layers.length - 1; i >= 0; i--) base = blend(layers[i], base)
    return { c: base, unknown }
  }
  const out = { scrollW: document.documentElement.scrollWidth, innerW: innerWidth, small: [], smallInputs: [], lowContrast: [], unnamed: [] }
  out.hscroll = out.scrollW > out.innerW
  const interactive = [...document.querySelectorAll('button,a[href],input,select,textarea,[role=button],[role=tab],[role=checkbox],[role=radio],summary,[tabindex]:not([tabindex="-1"])')].filter(vis)
  for (const e of interactive) {
    if (e.matches('input[type=hidden]')) continue
    const wrapLab = e.matches('input[type=radio],input[type=checkbox]') ? e.closest('label') : null
    const r = (wrapLab || e).getBoundingClientRect()
    if (r.width < 44 || r.height < 44) out.small.push({ s: sel(e), w: Math.round(r.width), h: Math.round(r.height), t: (e.innerText || e.getAttribute('aria-label') || '').trim().slice(0, 24) })
    if (e.matches('input,select,textarea') && !e.matches('input[type=radio],input[type=checkbox]')) {
      const fs = parseFloat(getComputedStyle(e).fontSize)
      if (fs < 16) out.smallInputs.push({ s: sel(e), fs })
    }
    const name = (e.getAttribute('aria-label') || e.innerText || e.getAttribute('title') || e.getAttribute('alt') || e.value || '').trim()
    const lab = e.labels && e.labels.length
    if (!name && !lab && !e.getAttribute('aria-labelledby')) out.unnamed.push({ s: sel(e) })
  }
  const seen = new Set()
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
  let n
  while ((n = walker.nextNode())) {
    const txt = n.nodeValue.trim(); if (!txt) continue
    const e = n.parentElement; if (!e || !vis(e)) continue
    if (e.closest('script,style,noscript,[disabled],[aria-disabled=true]')) continue
    const cs = getComputedStyle(e)
    let op = 1; for (let x = e; x; x = x.parentElement) op *= parseFloat(getComputedStyle(x).opacity)
    const fg = pr(cs.color); const bg = bgOf(e)
    const fgc = blend([fg[0], fg[1], fg[2], fg[3] * op], bg.c)
    const L1 = lum(fgc), L2 = lum(bg.c)
    const ratio = (Math.max(L1, L2) + 0.05) / (Math.min(L1, L2) + 0.05)
    const fs = parseFloat(cs.fontSize); const bold = parseInt(cs.fontWeight) >= 700
    const large = fs >= 24 || (fs >= 18.66 && bold)
    const need = large ? 3 : 4.5
    if (ratio < need) {
      const key = sel(e) + '|' + cs.color + '|' + bg.c.join(',')
      if (seen.has(key)) continue
      seen.add(key)
      out.lowContrast.push({ s: sel(e), t: txt.slice(0, 28), ratio: +ratio.toFixed(2), need, fs, fg: cs.color, bg: `rgb(${bg.c.slice(0, 3).map(Math.round)})`, bgUnknown: bg.unknown })
    }
  }
  // 겹침 힌트: 잘린 텍스트 (overflow hidden + scrollWidth>clientWidth)
  out.clipped = []
  for (const e of document.querySelectorAll('body *')) {
    if (!vis(e)) continue
    const cs = getComputedStyle(e)
    if ((cs.overflowX === 'hidden' || cs.overflowX === 'clip') && e.scrollWidth > e.clientWidth + 2 && e.children.length === 0 && cs.textOverflow !== 'ellipsis') out.clipped.push({ s: sel(e), sw: e.scrollWidth, cw: e.clientWidth })
  }
  // 가로로 삐져나온 요소
  out.overflowEls = []
  for (const e of document.querySelectorAll('body *')) {
    if (!vis(e)) continue
    const r = e.getBoundingClientRect()
    if (r.right > innerWidth + 1 && !e.closest('[aria-hidden=true]')) { out.overflowEls.push({ s: sel(e), right: Math.round(r.right) }); if (out.overflowEls.length > 6) break }
  }
  return out
})()
