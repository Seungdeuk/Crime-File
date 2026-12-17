// 상주 드라이버: Chrome 을 띄우고 127.0.0.1:9333 에서 스크립트를 받아 실행한다 (콘솔·네트워크 로그가 호출 사이에 유지된다).
// 사용: node driver.mjs [--headed] ; 다른 터미널에서 node run.mjs <script.mjs|-e "코드">
import http from 'node:http'
import fs from 'node:fs'
import path from 'node:path'
import { Browser, sleep } from './cdp.mjs'

const PORT = Number(process.env.DRIVER_PORT || 9333)
const browser = await new Browser().start({ headless: !process.argv.includes('--headed') })
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor
const scope = { b: browser, sleep, fs, path, store: { scriptRoot: import.meta.dirname } }
const srv = http.createServer(async (req, res) => {
  if (req.method === 'POST' && req.url === '/quit') {
    res.end('bye'); await browser.quit(); process.exit(0)
  }
  let body = ''
  for await (const c of req) body += c
  try {
    const fn = new AsyncFunction(...Object.keys(scope), body)
    const out = await fn(...Object.values(scope))
    res.setHeader('content-type', 'application/json')
    res.end(JSON.stringify(out === undefined ? null : out, null, 1))
  } catch (e) {
    res.statusCode = 500
    res.end(String(e.stack || e))
  }
})
srv.listen(PORT, '127.0.0.1', () => console.log('driver ready', PORT, browser.chrome.version.Browser))
process.on('SIGINT', async () => { await browser.quit(); process.exit(0) })
