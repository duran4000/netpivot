import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { pathToFileURL, fileURLToPath } from 'node:url'
import { build } from 'esbuild'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
let workDir = ''
let portTopology = null
let portRouting = null

before(async () => {
  workDir = await mkdtemp(path.join(tmpdir(), 'netpivot-port-topology-'))
  const topologyOut = path.join(workDir, 'portTopology.mjs')
  const routingOut = path.join(workDir, 'portRouting.mjs')
  await build({
    entryPoints: [path.resolve(__dirname, '../src/x6/portTopology.ts')],
    bundle: true,
    format: 'esm',
    platform: 'node',
    outfile: topologyOut,
    logLevel: 'silent',
  })
  await build({
    entryPoints: [path.resolve(__dirname, '../src/x6/portRouting.ts')],
    bundle: true,
    format: 'esm',
    platform: 'node',
    outfile: routingOut,
    logLevel: 'silent',
  })
  portTopology = await import(pathToFileURL(topologyOut).href)
  portRouting = await import(pathToFileURL(routingOut).href)
})

after(async () => {
  if (workDir) await rm(workDir, { recursive: true, force: true })
})

function sampleGraph() {
  return {
    network: 'TEST',
    nodes: [
      { id: 'root', label: 'ROOT-CORE', ip: '10.0.0.1', role: 'core', managed: true },
      { id: 'sw-a', label: 'SW-A', ip: '10.0.0.2', role: 'aggregation', managed: true },
      { id: 'sw-b', label: 'SW-B', ip: '10.0.0.3', role: 'aggregation', managed: true },
      { id: 'leaf-1', label: 'LEAF-1', ip: '10.0.0.11', role: 'access', managed: true },
      { id: 'leaf-2', label: 'LEAF-2', ip: '10.0.0.12', role: 'access', managed: true },
      { id: 'leaf-3', label: 'LEAF-3', ip: '10.0.0.13', role: 'access', managed: true },
    ],
    edges: [
      { id: 'e1', source: 'root', target: 'sw-a', sourcePort: 'GE0/0/1', targetPort: 'GE0/0/1' },
      { id: 'e2', source: 'root', target: 'sw-b', sourcePort: 'GE0/0/8', targetPort: 'GE0/0/1' },
      { id: 'e3', source: 'sw-a', target: 'leaf-1', sourcePort: 'GE0/0/2', targetPort: 'GE0/0/1' },
      { id: 'e4', source: 'sw-a', target: 'leaf-2', sourcePort: 'GE0/0/9', targetPort: 'GE0/0/1' },
      { id: 'e5', source: 'sw-b', target: 'leaf-3', sourcePort: 'GE0/0/2', targetPort: 'GE0/0/1' },
    ],
  }
}

async function layoutSample() {
  const model = portTopology.buildTopologyModel(sampleGraph(), null)
  const result = await portTopology.layoutTopology(model.devices, model.links, 'TB')
  return { model, ...result }
}

test('TB layout places the root above its children', async () => {
  const { model, positions } = await layoutSample()
  const root = model.devices.find((d) => d.id === 'root')
  for (const childId of ['sw-a', 'sw-b']) {
    const child = model.devices.find((d) => d.id === childId)
    assert.ok(positions[root.id].y < positions[child.id].y, `${childId} 应在根设备下方`)
  }
})

test('root children keep the same left-right order as root ports', async () => {
  const { model, positions } = await layoutSample()
  const root = model.devices.find((d) => d.id === 'root')
  const children = model.links
    .filter((l) => l.source === 'root' || l.target === 'root')
    .map((l) => {
      const sourceIsRoot = l.source === 'root'
      const childId = sourceIsRoot ? l.target : l.source
      const portKey = sourceIsRoot ? l.sourcePortKey : l.targetPortKey
      const port = root.ports.find((p) => p.key === portKey)
      return { childId, portCol: port?.col ?? 0, x: positions[childId].x }
    })
    .sort((a, b) => a.portCol - b.portCol)
  for (let i = 1; i < children.length; i += 1) {
    assert.ok(
      children[i].x >= children[i - 1].x,
      `根端口顺序与子设备左右顺序不一致：${children[i - 1].childId} -> ${children[i].childId}`,
    )
  }
})

test('single-port rows face their peer', async () => {
  const { model, positions } = await layoutSample()
  const deviceById = new Map(model.devices.map((d) => [d.id, d]))
  for (const link of model.links) {
    for (const side of ['source', 'target']) {
      const selfId = link[side]
      const peerId = side === 'source' ? link.target : link.source
      const self = deviceById.get(selfId)
      const peer = deviceById.get(peerId)
      const portKey = side === 'source' ? link.sourcePortKey : link.targetPortKey
      const port = self?.ports.find((p) => p.key === portKey)
      if (!port) continue
      const rowPorts = self.ports.filter((p) => p.row === port.row)
      if (rowPorts.length !== 1) continue
      const selfCenter = positions[selfId].x + self.width / 2
      const peerCenter = positions[peerId].x + peer.width / 2
      if (peerCenter > selfCenter + 1) {
        assert.ok(port.x > self.width / 2, `${self.label} 的单端口应朝右`)
      } else if (peerCenter < selfCenter - 1) {
        assert.ok(port.x < self.width / 2, `${self.label} 的单端口应朝左`)
      }
    }
  }
})

function largeGraph(accessCount = 120, aggCount = 6) {
  const nodes = [{ id: 'root', label: 'ROOT-CORE', ip: '10.9.0.1', role: 'core', managed: true }]
  const edges = []
  for (let a = 0; a < aggCount; a += 1) {
    const aggId = `agg-${a}`
    nodes.push({ id: aggId, label: `AGG-${a}`, ip: `10.9.1.${a + 1}`, role: 'aggregation', managed: true })
    edges.push({ id: `e-root-${a}`, source: 'root', target: aggId, sourcePort: `GE0/0/${a + 1}`, targetPort: 'GE0/0/1' })
  }
  const perAgg = Math.ceil(accessCount / aggCount)
  for (let i = 0; i < accessCount; i += 1) {
    const agg = i % aggCount
    const leafId = `leaf-${i}`
    nodes.push({ id: leafId, label: `LEAF-${i}`, ip: `10.9.2.${(i % 250) + 1}`, role: 'access', managed: true })
    edges.push({
      id: `e-leaf-${i}`, source: `agg-${agg}`, target: leafId,
      sourcePort: `GE0/0/${(Math.floor(i / aggCount) % 44) + 2}`, targetPort: 'GE0/0/1',
    })
  }
  assert.ok(perAgg > 0)
  return { network: 'LOAD', nodes, edges }
}

test('large topology layout and routing stay within a bounded time', async () => {
  const started = Date.now()
  const model = portTopology.buildTopologyModel(largeGraph(), null)
  const layout = await portTopology.layoutTopology(model.devices, model.links, 'LR')
  const boxes = model.devices.map((d) => ({
    x: layout.positions[d.id].x - 5,
    y: layout.positions[d.id].y - 5,
    w: d.width + 10,
    h: d.height + 10,
  }))
  const deviceMap = Object.fromEntries(model.devices.map((d) => [d.id, d]))
  const routes = portRouting.planPortRoutes({
    boxes, links: model.links, deviceMap, positions: layout.positions,
  })
  const elapsed = Date.now() - started
  assert.equal(model.devices.length, 127)
  assert.equal(Object.keys(routes).length, model.links.length)
  assert.ok(elapsed < 8000, `大拓扑布局与走线耗时过长：${elapsed}ms`)
})

test('planned routes start and end at their ports and stay orthogonal', async () => {
  const { model, positions } = await layoutSample()
  const boxes = model.devices.map((d) => ({
    x: positions[d.id].x - 5,
    y: positions[d.id].y - 5,
    w: d.width + 10,
    h: d.height + 10,
  }))
  const deviceMap = Object.fromEntries(model.devices.map((d) => [d.id, d]))
  const routes = portRouting.planPortRoutes({ boxes, links: model.links, deviceMap, positions })
  assert.ok(Object.keys(routes).length > 0)
  for (const link of model.links) {
    const route = routes[link.id]
    assert.ok(route && route.length >= 2, `链路 ${link.id} 缺少走线`)
    for (let i = 0; i < route.length - 1; i += 1) {
      const a = route[i]
      const b = route[i + 1]
      const orthogonal = Math.abs(a.x - b.x) < 0.6 || Math.abs(a.y - b.y) < 0.6
      assert.ok(orthogonal, `链路 ${link.id} 第 ${i} 段不是正交线`)
    }
    const self = deviceMap[link.source]
    const peer = deviceMap[link.target]
    const sourcePort = self.ports.find((p) => p.key === link.sourcePortKey)
    const targetPort = peer.ports.find((p) => p.key === link.targetPortKey)
    assert.ok(sourcePort && targetPort, `链路 ${link.id} 的端口不存在`)
    const start = route[0]
    const end = route[route.length - 1]
    assert.ok(Math.abs(start.x - (positions[self.id].x + sourcePort.x)) < 0.6)
    assert.ok(Math.abs(start.y - (positions[self.id].y + sourcePort.y)) < 0.6)
    assert.ok(Math.abs(end.x - (positions[peer.id].x + targetPort.x)) < 0.6)
    assert.ok(Math.abs(end.y - (positions[peer.id].y + targetPort.y)) < 0.6)
  }
})
