// 브라우저(host)로 한 판을 끝까지 진행한다. 변수: CODE, CULPRIT, N, TAG
const H = await b.tab('host'); await H.viewport(390, 844); const out = []; const log = (m) => out.push(m)
H.clearLogs(); store.last = {}
const st0 = await store.api(H, CODE, 'state'); const me = st0.you.characterId; const o = { cid: me, culprit: CULPRIT }
log(`TAG=${TAG} N=${N} me=${me} status=${st0.room.status}`)
const nameOf = (st, id) => st.players.find((p) => p.characterId === id)?.publicName
const stages = []; let last = '', t0 = Date.now(), voted = 0, revotes = 0
const click = async (...a) => H.click(...a)
while (Date.now() - t0 < 240000) {
  const st = await store.api(H, CODE, 'state')
  if (st.room.status === 'FINISHED') break
  const ph = st.phase; const key = st.room.status + ':' + (ph ? ph.roundId + ':' + ph.stage : '') + ':' + (st.vote ? st.vote.voteRound : '')
  if (key !== last) { last = key; stages.push(`${Math.round((Date.now() - t0) / 1000)}s ${key}`); const q = await store.quick(H, `play${TAG}-${(ph && ph.roundId) || st.room.status}${st.vote ? 'v' + st.vote.voteRound : ''}`); stages.push('   ' + q); const sc = await store.scan(H, `play${TAG} ${key}`, o); if (sc.violations.length) log('VIOLATION ' + key + ' ' + JSON.stringify(sc.violations)) }
  if (st.room.status === 'RUNNING' && ph && !ph.paused) {
    // 조사
    if (ph.type === 'investigation' && st.investigation && st.investigation.chargesLeft > 0) {
      await H.click({ exact: '진행', tag: '[role=tab],button' }).catch(() => {})
      const ok = await H.fn(() => [...document.querySelectorAll('button')].filter((b) => b.innerText.trim() === '이 장소 조사하기' && !b.disabled).length)
      if (ok) { await H.click({ text: '이 장소 조사하기', nth: 0 }).catch(() => {}); await sleep(500); await H.click({ exact: '조사 확정' }).catch(() => {}); await sleep(900) }
    }
    // 동의
    if (st.roundReady && !st.roundReady.you) {
      await H.click({ exact: '진행', tag: '[role=tab],button' }).catch(() => {})
      await H.click({ text: '다음 단계로 진행 동의', tag: 'button' }).catch(() => {}); await sleep(600)
    }
  }
  if (st.vote && !st.vote.youVoted) {
    let tgt = st.vote.candidates.includes(CULPRIT) && CULPRIT !== me ? CULPRIT : st.vote.candidates.find((c) => c !== me)
    const tt = typeof TIE_TARGET === 'object' ? TIE_TARGET[st.vote.voteRound] : TIE_TARGET
    if (tt && st.vote.candidates.includes(tt)) tgt = tt
    await H.click({ exact: '진행', tag: '[role=tab],button' }).catch(() => {})
    await store.quick(H, 'play' + TAG + '-vote-panel')
    const nm = nameOf(st, tgt)
    await H.click({ tag: 'label', text: nm }); await sleep(300); await H.click({ text: '투표하기', tag: 'button' }); await sleep(500); await H.click({ exact: '투표 확정' }); await sleep(700)
    voted++; log(`voted ${tgt} round ${st.vote.voteRound}`)
  }
  await sleep(700)
}
const fin = await store.api(H, CODE, 'state')
log('final status=' + fin.room.status + ' result.final=' + fin.result?.final + ' accused=' + fin.result?.accusedId + ' culprit=' + fin.result?.culpritId + ' winner=' + fin.result?.winner)
log('stages: ' + JSON.stringify(stages))
// 결과 단계 순회
for (let i = 0; i < 10; i++) { const nb = await H.fn(() => [...document.querySelectorAll('button')].filter((b) => /^다음/.test(b.innerText.trim())).length); if (!nb) break; await H.click({ text: '다음', tag: 'button' }); await sleep(500) }
const fsc = await store.scan(H, `play${TAG} finished`, { ...o, finished: true }); log('finished scan violations: ' + JSON.stringify(fsc.violations) + ' tokens=' + fsc.tokens.filter((x) => /MOTIVE|TRUTH|ENDING|TIMELINE|KEYEXPL/.test(x)).length)
const txt = await H.text(); log('ending shows: ' + (txt.match(/SENTINEL_ENDING_V\d_[A-Z]+/g) || []).join(','))
log(await store.quick(H, `play${TAG}-final`))
return out
