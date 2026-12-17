// 드라이버에 코드를 보낸다. node run.mjs file.js   |   node run.mjs -e "return await (await b.tab('a')).text()"   |   node run.mjs --quit
import fs from 'node:fs'
const PORT = process.env.DRIVER_PORT || 9333
const a = process.argv.slice(2)
let url = `http://127.0.0.1:${PORT}/run`, body = ''
if (a[0] === '--quit') url = `http://127.0.0.1:${PORT}/quit`
else body = a[0] === '-e' ? a[1] : fs.readFileSync(a[0], 'utf8')
const r = await fetch(url, { method: 'POST', body })
const t = await r.text()
console.log(t)
process.exit(r.ok ? 0 : 1)
