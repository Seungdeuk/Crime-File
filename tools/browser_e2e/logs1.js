const out = {}
for (const [n, t] of b.tabs) {
  const cons = t.console.filter((c) => /error|warn/.test(c.type)).map((c) => c.type + ': ' + c.text.slice(0, 160))
  const bad = t.net.filter((r) => r.failed || r.status >= 400).map((r) => `${r.status || r.failed} ${r.method} ${r.url.replace(/^https?:\/\/[^/]+/, '').slice(0, 90)}`)
  out[n] = { errors: t.errors.map((e) => e.text.slice(0, 120)), cons: [...new Set(cons)].slice(0, 8), bad: [...new Set(bad)].slice(0, 12), nNet: t.net.length }
}
return out
