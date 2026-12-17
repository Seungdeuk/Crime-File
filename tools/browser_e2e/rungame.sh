#!/bin/bash
# usage: rungame.sh N CULPRIT TAG [TIE_TARGET] [ctl-json]   (QA 시나리오 syn-qa, 브라우저 1명 + 봇 N-1)
cd /c/dev/CrimeFile/tools/browser_e2e
Q=${CF_QA_DIR:?CF_QA_DIR 에 저장소 밖 임시 폴더를 지정하세요}
PY=/c/dev/CrimeFile/backend/.venv/Scripts/python.exe
N=$1; CUL=$2; TAG=$3; TIE=${4:-}; CTL=${5:-'{"consent":"always","vote":"culprit","invest":"all"}'}
sed "1i var SC='SYNTHETIC QA', N=$N" mk.js > /tmp/mk$TAG.js
CODE=$(node run.mjs /tmp/mk$TAG.js | tr -d '"'); echo "room $CODE"
echo "$CTL" > $Q/ctl$TAG.json
(nohup $PY bot.py $CODE --n $((N-1)) --ctl $Q/ctl$TAG.json --log $Q/bots$TAG.log > $Q/bots$TAG.out 2>&1 &)
node run.mjs -e "const t=await b.tab('host'); await t.waitFor(\"document.body.innerText.includes('$N/$N명')\",20000); await sleep(600); await t.click({exact:'준비 완료'}); await sleep(900); await t.click({exact:'게임 시작'}); await sleep(1500); return await store.phase(t)" > /dev/null || echo "START FAILED"
sed "1i var CODE='$CODE', CULPRIT='$CUL', N=$N, TAG='$TAG', TIE_TARGET='$TIE'" play.js > /tmp/play$TAG.js
node run.mjs /tmp/play$TAG.js
