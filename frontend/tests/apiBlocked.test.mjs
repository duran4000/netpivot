import assert from 'node:assert/strict'
import { test } from 'node:test'

// 最小浏览器环境模拟：localStorage / window / CustomEvent
const storage = new Map()
globalThis.localStorage = {
  getItem: (k) => (storage.has(k) ? storage.get(k) : null),
  setItem: (k, v) => storage.set(k, String(v)),
  removeItem: (k) => storage.delete(k),
}
const dispatched = []
globalThis.window = {
  location: { hash: '#/dashboard' },
  dispatchEvent: (event) => dispatched.push(event),
}
globalThis.CustomEvent = class {
  constructor(type, opts = {}) {
    this.type = type
    this.detail = opts.detail
  }
}

const { api } = await import('../src/api.js')

function reset() {
  storage.clear()
  dispatched.length = 0
  globalThis.window.location.hash = '#/dashboard'
  localStorage.setItem('netpivot.token', 't')
  localStorage.setItem('netpivot.user', '{"role":"admin","username":"admin"}')
}

test('白名单拦截 403：先清空登录态、跳登录页并抛出 blocked 错误', async () => {
  reset()
  globalThis.fetch = async () =>
    new Response(JSON.stringify({ detail: '来源 IP 不在允许访问的网段内' }), {
      status: 403,
      headers: { 'content-type': 'application/json' },
    })
  await assert.rejects(
    () => api('/api/overview'),
    (err) => err.status === 403 && err.blocked === true,
  )
  assert.equal(localStorage.getItem('netpivot.token'), null)
  assert.equal(localStorage.getItem('netpivot.user'), null)
  assert.equal(globalThis.window.location.hash, '#/login')
  assert.ok(dispatched.some((e) => e.type === 'netpivot:unauthorized'), '应触发退出登录事件')
  assert.ok(dispatched.some((e) => e.type === 'netpivot:blocked'), '应触发拦截提示事件')
})

test('IP 临时封禁 403 同样退出登录', async () => {
  reset()
  globalThis.fetch = async () =>
    new Response(JSON.stringify({ detail: '来源 IP 已被临时封禁，请 600 秒后再试' }), {
      status: 403,
      headers: { 'content-type': 'application/json' },
    })
  await assert.rejects(() => api('/api/alerts'), (err) => err.blocked === true)
  assert.equal(localStorage.getItem('netpivot.token'), null)
  assert.equal(globalThis.window.location.hash, '#/login')
})

test('普通权限不足 403 不清除登录态', async () => {
  reset()
  globalThis.fetch = async () =>
    new Response(JSON.stringify({ detail: '无权限执行此操作' }), {
      status: 403,
      headers: { 'content-type': 'application/json' },
    })
  await assert.rejects(() => api('/api/audit'), (err) => err.status === 403 && !err.blocked)
  assert.equal(localStorage.getItem('netpivot.token'), 't')
  assert.equal(globalThis.window.location.hash, '#/dashboard')
  assert.equal(dispatched.length, 0)
})
