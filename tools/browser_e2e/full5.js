const H = await b.tab('host'); const out = []
await H.viewport(390, 844)
for (let i = 0; i < 12; i++) {
  const btn = await H.fn(() => [...document.querySelectorAll('button')].filter((b) => /^다음/.test(b.innerText.trim())).map((b) => b.innerText.trim()))
  if (!btn.length) { out.push('no next button; stop at ' + i); break }
  out.push(`step${i}: next="${btn[0]}"`)
  if (i < 6) { await H.eval('window.scrollTo(0, document.body.scrollHeight)'); await sleep(300); await H.shot(`${store.SHOT}/result-seq${i}-390.png`) }
  out.push('  ' + await store.quick(H, 'result-seq' + i))
  await H.click({ text: '다음', tag: 'button' }); await sleep(700)
}
const txt = await H.text()
out.push(txt.slice(txt.indexOf('사건의 진상'), txt.indexOf('사건의 진상') + 2500))
return out
