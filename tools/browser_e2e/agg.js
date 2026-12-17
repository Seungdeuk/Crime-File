const small = new Map(), low = new Map(), inp = new Map(), unn = new Map(), hs = [], clip = new Map(), ovf = new Map()
for (const [name, sc] of Object.entries(store.report.screens)) {
  for (const [w, a] of Object.entries(sc)) {
    if (typeof a !== 'object' || !a) continue
    const ww = w.replace('q', '')
    if (a.hscroll) hs.push(name + '@' + ww)
    for (const x of a.small || []) { const k = x.s + '|' + x.t + '|' + x.h; (small.get(k) || small.set(k, new Set()).get(k)).add(name) }
    for (const x of a.lowContrast || []) { if (x.ratio <= 1.01) continue; const k = x.t + '|' + x.ratio + '|' + x.fg; (low.get(k) || low.set(k, new Set()).get(k)).add(name) }
    for (const x of a.smallInputs || []) { const k = x.s + '|' + x.fs; (inp.get(k) || inp.set(k, new Set()).get(k)).add(name) }
    for (const x of a.unnamed || []) { const k = x.s; (unn.get(k) || unn.set(k, new Set()).get(k)).add(name) }
    for (const x of a.clipped || []) { const k = x.s; (clip.get(k) || clip.set(k, new Set()).get(k)).add(name + '@' + ww) }
    for (const x of a.overflowEls || []) { const k = x.s; (ovf.get(k) || ovf.set(k, new Set()).get(k)).add(name + '@' + ww) }
  }
}
const f = (m) => [...m].map(([k, v]) => k + '  <= ' + [...v].slice(0, 4).join(','))
return { screens: Object.keys(store.report.screens).length, hscroll: hs, small: f(small), low: f(low), inputs: f(inp), unnamed: f(unn), clipped: f(clip), overflow: f(ovf) }
