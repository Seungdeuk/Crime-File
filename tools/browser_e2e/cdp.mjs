// 최소 Chrome DevTools Protocol 클라이언트 (Node 내장 WebSocket 만 사용, 추가 패키지 없음).
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'

export const CHROME = process.env.CHROME_PATH || 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe'
export const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

export class Cdp {
  constructor(url) {
    this.url = url
    this.id = 0
    this.pending = new Map()
    this.handlers = []
  }
  connect() {
    return new Promise((resolve, reject) => {
      this.ws = new WebSocket(this.url)
      this.ws.onopen = () => resolve(this)
      this.ws.onerror = (e) => reject(new Error('cdp ws error'))
      this.ws.onmessage = (ev) => {
        const m = JSON.parse(ev.data)
        if (m.id) {
          const p = this.pending.get(m.id)
          if (p) {
            this.pending.delete(m.id)
            m.error ? p.reject(new Error(`${p.method}: ${m.error.message}`)) : p.resolve(m.result)
          }
        } else for (const h of this.handlers) h(m)
      }
    })
  }
  send(method, params = {}, sessionId) {
    const id = ++this.id
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject, method })
      this.ws.send(JSON.stringify({ id, method, params, sessionId }))
    })
  }
  on(h) { this.handlers.push(h) }
  close() { try { this.ws.close() } catch {} }
}

export async function launchChrome({ port = 9222, profile, headless = true } = {}) {
  const temporary = !profile
  profile = profile || fs.mkdtempSync(path.join(os.tmpdir(), 'cf-qa-chrome-'))
  const args = [
    headless ? '--headless=new' : '', `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`,
    '--no-first-run', '--no-default-browser-check', '--disable-extensions', '--disable-sync', '--disable-background-networking',
    '--mute-audio', 'about:blank',
  ].filter(Boolean)
  const proc = spawn(CHROME, args, { stdio: 'ignore', windowsHide: headless })
  let failed = false
  proc.once('error', () => { failed = true })
  for (let i = 0; i < 100; i++) {
    if (failed || proc.exitCode !== null || proc.signalCode !== null) break
    try {
      const r = await fetch(`http://127.0.0.1:${port}/json/version`, { signal: AbortSignal.timeout(1000) })
      if (r.ok) return { proc, profile, port, version: await r.json() }
    } catch {}
    await sleep(100)
  }
  await stopChild(proc)
  if (temporary) fs.rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 300 })
  throw new Error('chrome did not start')
}

export async function stopChild(proc) {
  if (!proc?.pid || proc.exitCode !== null || proc.signalCode !== null) return
  const done = once(proc, 'exit')
  proc.kill()
  await done
}

export class Tab {
  constructor(browser, targetId, sessionId, name, ctxName) {
    Object.assign(this, { browser, targetId, sessionId, name, ctxName })
    this.cdp = browser.cdp
    this.console = [] // {type,text}
    this.errors = [] // uncaught exceptions
    this.net = [] // {id,method,url,status,type,failed,body?}
    this.ws = [] // websocket frames (received) {url,data}
    this.reqs = new Map()
    this.captureBodies = true
    this.t0 = Date.now()
    browser.cdp.on((m) => m.sessionId === sessionId && this._event(m))
  }
  send(method, params) { return this.cdp.send(method, params, this.sessionId) }
  async init() {
    await Promise.all(['Page', 'Runtime', 'Network', 'DOM', 'Log'].map((d) => this.send(`${d}.enable`)))
    await this.send('Emulation.setFocusEmulationEnabled', { enabled: true }).catch(() => {})
  }
  _event(m) {
    const p = m.params
    switch (m.method) {
      case 'Runtime.consoleAPICalled':
        this.console.push({ t: Date.now() - this.t0, type: p.type, text: p.args.map((a) => a.value ?? a.description ?? '').join(' ') })
        break
      case 'Runtime.exceptionThrown':
        this.errors.push({ t: Date.now() - this.t0, text: p.exceptionDetails.exception?.description || p.exceptionDetails.text })
        break
      case 'Log.entryAdded':
        this.console.push({ t: Date.now() - this.t0, type: 'log-' + p.entry.level, text: p.entry.text + ' ' + (p.entry.url || '') })
        break
      case 'Network.requestWillBeSent':
        this.reqs.set(p.requestId, { id: p.requestId, t: Date.now() - this.t0, method: p.request.method, url: p.request.url, type: p.type, reqBody: p.request.postData })
        break
      case 'Network.responseReceived': {
        const r = this.reqs.get(p.requestId)
        if (r) { r.status = p.response.status; r.mime = p.response.mimeType; this.net.push(r) }
        break
      }
      case 'Network.loadingFinished': {
        const r = this.reqs.get(p.requestId)
        if (r && this.captureBodies && /json|text/.test(r.mime || '') && !/\.(js|css)(\?|$)/.test(r.url) && !r.url.includes('/@') && !r.url.includes('/src/') && !r.url.includes('/node_modules/')) {
          this.send('Network.getResponseBody', { requestId: p.requestId }).then((b) => {
            r.body = b.base64Encoded ? Buffer.from(b.body, 'base64').toString('utf8') : b.body
          }).catch(() => { r.bodyError = true })
        }
        break
      }
      case 'Network.loadingFailed': {
        const r = this.reqs.get(p.requestId)
        if (r) { r.failed = p.errorText; if (!this.net.includes(r)) this.net.push(r) }
        break
      }
      case 'Network.webSocketCreated': this.ws.push({ url: p.url, event: 'created', t: Date.now() - this.t0 }); break
      case 'Network.webSocketFrameReceived': this.ws.push({ event: 'frame', data: p.response.payloadData, t: Date.now() - this.t0 }); break
      case 'Network.webSocketClosed': this.ws.push({ event: 'closed', t: Date.now() - this.t0 }); break
      case 'Network.webSocketFrameError': this.ws.push({ event: 'error', data: p.errorMessage, t: Date.now() - this.t0 }); break
    }
  }
  clearLogs() { this.console.length = 0; this.errors.length = 0; this.net.length = 0; this.ws.length = 0; this.reqs.clear() }
  async goto(url, wait = 'load') {
    await this.send('Page.navigate', { url })
    await this.waitFor(`document.readyState==='complete'`, 20000).catch(() => {})
    await sleep(300)
  }
  async reload() { await this.send('Page.reload'); await sleep(400); await this.waitFor(`document.readyState==='complete'`, 20000).catch(() => {}); await sleep(300) }
  async eval(expr, opts = {}) {
    const r = await this.send('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true, userGesture: true, ...opts })
    if (r.exceptionDetails) throw new Error('eval: ' + (r.exceptionDetails.exception?.description || r.exceptionDetails.text))
    return r.result.value
  }
  // 함수를 페이지에서 실행: t.fn((a,b)=>..., a, b)
  fn(f, ...args) { return this.eval(`(${f.toString()})(...${JSON.stringify(args)})`) }
  async waitFor(expr, timeout = 10000, interval = 100) {
    const end = Date.now() + timeout
    let last
    while (Date.now() < end) {
      try { last = await this.eval(expr); if (last) return last } catch (e) { last = e.message }
      await sleep(interval)
    }
    throw new Error(`waitFor timeout (${timeout}ms): ${expr.slice(0, 120)} last=${String(last).slice(0, 100)}`)
  }
  async text() { return this.eval('document.body.innerText') }
  async html() { return this.eval('document.documentElement.outerHTML') }
  async viewport(w, h, { mobile, dpr = 1 } = {}) {
    const m = mobile ?? w < 768
    await this.send('Emulation.setDeviceMetricsOverride', { width: w, height: h, deviceScaleFactor: dpr, mobile: m })
    await this.send('Emulation.setTouchEmulationEnabled', { enabled: m, maxTouchPoints: m ? 5 : 0 }).catch(() => {})
    await sleep(250)
  }
  async shot(file, { full = false } = {}) {
    fs.mkdirSync(path.dirname(file), { recursive: true })
    const r = await this.send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: full, fromSurface: true })
    fs.writeFileSync(file, Buffer.from(r.data, 'base64'))
    return file
  }
  // 요소 중심 좌표 (selector 또는 {text, role}); 화면에 스크롤해 넣는다.
  async rect(sel) {
    const expr = typeof sel === 'string' ? `document.querySelector(${JSON.stringify(sel)})` : `__find(${JSON.stringify(sel)})`
    await this.eval(FIND_HELPER)
    return this.eval(`(()=>{const el=${expr};if(!el)return null;el.scrollIntoView({block:'center',inline:'center'});const r=el.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2,w:r.width,h:r.height,disabled:!!el.disabled}})()`)
  }
  async click(sel, { dom = false } = {}) {
    const r = await this.rect(sel)
    if (!r) throw new Error('click: not found ' + JSON.stringify(sel))
    if (dom) { await this.eval(`(${typeof sel === 'string' ? `document.querySelector(${JSON.stringify(sel)})` : `__find(${JSON.stringify(sel)})`}).click()`); return r }
    await this.send('Input.dispatchMouseEvent', { type: 'mouseMoved', x: r.x, y: r.y })
    await this.send('Input.dispatchMouseEvent', { type: 'mousePressed', x: r.x, y: r.y, button: 'left', clickCount: 1 })
    await this.send('Input.dispatchMouseEvent', { type: 'mouseReleased', x: r.x, y: r.y, button: 'left', clickCount: 1 })
    await sleep(150)
    return r
  }
  async tap(sel) {
    const r = await this.rect(sel)
    if (!r) throw new Error('tap: not found ' + JSON.stringify(sel))
    await this.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x: r.x, y: r.y }] })
    await this.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
    await sleep(150)
  }
  async focus(sel) { await this.click(sel); }
  async type(sel, text, { clear = true } = {}) {
    await this.click(sel)
    if (clear) await this.eval(`(()=>{const e=document.activeElement;if(e&&'value' in e){const proto=e.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:HTMLInputElement.prototype;Object.getOwnPropertyDescriptor(proto,'value').set.call(e,'');e.dispatchEvent(new Event('input',{bubbles:true}))}})()`)
    await this.send('Input.insertText', { text })
    await sleep(100)
  }
  async key(key, { modifiers = 0 } = {}) {
    const map = { Enter: [13, 'Enter', '\r'], Escape: [27, 'Escape'], Tab: [9, 'Tab'], '+': [187, 'Equal', '+'], '-': [189, 'Minus', '-'], ArrowLeft: [37, 'ArrowLeft'], ArrowRight: [39, 'ArrowRight'], ArrowUp: [38, 'ArrowUp'], ArrowDown: [40, 'ArrowDown'], ' ': [32, 'Space', ' '], '0': [48, 'Digit0', '0'], '=': [187, 'Equal', '='] }
    const [vk, code, text] = map[key] || [key.toUpperCase().charCodeAt(0), 'Key' + key.toUpperCase(), key]
    const base = { key, code, windowsVirtualKeyCode: vk, nativeVirtualKeyCode: vk, modifiers }
    await this.send('Input.dispatchKeyEvent', { type: text ? 'keyDown' : 'rawKeyDown', ...base, text })
    await this.send('Input.dispatchKeyEvent', { type: 'keyUp', ...base })
    await sleep(120)
  }
  // 이 탭의 새 문서마다 WebSocket 을 막는다 (폴링 폴백 시험). 실제 차단처럼 생성은 되지만 곧 error/close 가 난다. mode='throw' 면 생성자가 예외를 던진다.
  async blockWebSocket(mode = 'fail') {
    const src = mode === 'throw' ? `window.WebSocket = function(){ throw new Error('WebSocket disabled by QA') }` :
      `window.WebSocket = class { constructor(u){ this.url=u; this.readyState=0; this.listeners={}; setTimeout(()=>{ this.readyState=3; const e=new Event('error'); this.onerror&&this.onerror(e); const c=new Event('close'); c.code=1006; this.onclose&&this.onclose(c) }, 30) } send(){} close(){} addEventListener(){} removeEventListener(){} }; window.WebSocket.CONNECTING=0;window.WebSocket.OPEN=1;window.WebSocket.CLOSING=2;window.WebSocket.CLOSED=3;`
    await this.send('Page.addScriptToEvaluateOnNewDocument', { source: src })
  }
  async offline(on) {
    await this.send('Network.emulateNetworkConditions', { offline: !!on, latency: 0, downloadThroughput: -1, uploadThroughput: -1 })
  }
  async reducedMotion(on) {
    await this.send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-reduced-motion', value: on ? 'reduce' : 'no-preference' }] })
  }
  ls() { return this.eval(`JSON.stringify(Object.fromEntries(Object.entries(localStorage)))`).then(JSON.parse) }
  async close() { await this.cdp.send('Target.closeTarget', { targetId: this.targetId }).catch(() => {}) }
}

// 텍스트/aria-label/role 로 요소를 찾는 도우미 (페이지에 주입).
const FIND_HELPER = `if(!window.__find){window.__find=function(q){
  const vis=(e)=>{const r=e.getBoundingClientRect();const cs=getComputedStyle(e);return r.width>0&&r.height>0&&cs.visibility!=='hidden'&&cs.display!=='none'};
  const all=[...document.querySelectorAll(q.tag||'button,a,[role=button],[role=tab],input,textarea,select,summary,[tabindex]')].filter(vis);
  const pre=q.within?document.querySelector(q.within):null;
  const pool=pre?all.filter(e=>pre.contains(e)):all;
  const n=(s)=>(s||'').replace(/\\s+/g,' ').trim();
  const hit=pool.filter(e=>{
    const t=n(e.innerText||e.value), a=n(e.getAttribute('aria-label'));
    if(q.exact!==undefined) return t===q.exact||a===q.exact;
    if(q.text!==undefined) return t.includes(q.text)||a.includes(q.text);
    if(q.label!==undefined) return a.includes(q.label);
    if(q.placeholder!==undefined) return (e.getAttribute('placeholder')||'').includes(q.placeholder);
    return false});
  return hit[q.nth||0]||null}}`

export class Browser {
  constructor() { this.tabs = new Map(); this.contexts = new Map() }
  async start(opts) {
    this.chrome = await launchChrome(opts)
    this.cdp = await new Cdp(this.chrome.version.webSocketDebuggerUrl).connect()
    return this
  }
  async context(name = 'default') {
    if (!this.contexts.has(name)) {
      const r = await this.cdp.send('Target.createBrowserContext', { disposeOnDetach: false })
      this.contexts.set(name, r.browserContextId)
    }
    return this.contexts.get(name)
  }
  // 이름이 같은 탭은 재사용. 컨텍스트마다 localStorage 가 분리된다 (다른 사람 시뮬레이션).
  async tab(name, { context = name } = {}) {
    if (this.tabs.has(name)) return this.tabs.get(name)
    const browserContextId = await this.context(context)
    const { targetId } = await this.cdp.send('Target.createTarget', { url: 'about:blank', browserContextId })
    const { sessionId } = await this.cdp.send('Target.attachToTarget', { targetId, flatten: true })
    const t = new Tab(this, targetId, sessionId, name, context)
    await t.init()
    this.tabs.set(name, t)
    return t
  }
  // 같은 컨텍스트(같은 localStorage)에서 탭 닫고 다시 열기 시험용
  async closeTab(name) { const t = this.tabs.get(name); if (t) { await t.close(); this.tabs.delete(name) } }
  async quit() {
    try { await this.cdp.send('Browser.close') } catch {}
    this.cdp.close()
    await stopChild(this.chrome.proc)
    await sleep(800)
    try { fs.rmSync(this.chrome.profile, { recursive: true, force: true, maxRetries: 10, retryDelay: 300 }) } catch (e) { console.error('profile cleanup failed', e.message) }
  }
}
