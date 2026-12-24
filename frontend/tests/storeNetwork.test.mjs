import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { pathToFileURL, fileURLToPath } from 'node:url'
import { build } from 'esbuild'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
let workDir = ''
let store = null

before(async () => {
  workDir = await mkdtemp(path.join(tmpdir(), 'netpivot-store-'))
  const out = path.join(workDir, 'store.mjs')
  await build({
    entryPoints: [path.resolve(__dirname, '../src/store.js')],
    bundle: true,
    format: 'esm',
    platform: 'node',
    outfile: out,
    logLevel: 'silent',
  })

  const storage = new Map()
  globalThis.localStorage = {
    getItem: (k) => (storage.has(k) ? storage.get(k) : null),
    setItem: (k, v) => storage.set(k, String(v)),
    removeItem: (k) => storage.delete(k),
  }
  globalThis.window = { addEventListener: () => {}, dispatchEvent: () => {} }
  localStorage.setItem('netpivot.token', 't')
  localStorage.setItem('netpivot.user', '{"id":1,"username":"admin","role":"admin"}')
  localStorage.setItem('netpivot.network', 'OA')

  store = await import(pathToFileURL(out).href)
})

after(async () => {
  if (workDir) await rm(workDir, { recursive: true, force: true })
})

test('所有网络清空后，当前网络选中状态与本地缓存一并清空', async () => {
  globalThis.fetch = async () =>
    new Response(JSON.stringify({ networks: [], alerts: { active: 0 } }), {
      status: 200,
      headers: { 'content-type': 'application/json' },
    })
  await store.refreshOverview()
  assert.deepEqual(store.appState.networks, [])
  assert.equal(store.appState.currentNetwork, '')
  assert.equal(localStorage.getItem('netpivot.network'), null)
})

test('网络列表恢复后自动选中设备最多的网络', async () => {
  globalThis.fetch = async () =>
    new Response(
      JSON.stringify({
        networks: [
          { network: 'A', devices: 2 },
          { network: 'B', devices: 9 },
        ],
        alerts: { active: 0 },
      }),
      { status: 200, headers: { 'content-type': 'application/json' } },
    )
  await store.refreshOverview()
  assert.equal(store.appState.currentNetwork, 'B')
  assert.equal(localStorage.getItem('netpivot.network'), 'B')
})
