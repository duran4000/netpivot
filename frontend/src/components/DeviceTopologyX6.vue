<template>
  <div class="dt-wrap">
    <div ref="canvasRef" class="dt-canvas"></div>
    <div class="dt-controls">
      <button type="button" class="dt-ctl" title="放大" @click="zoomIn">+</button>
      <button type="button" class="dt-ctl" title="缩小" @click="zoomOut">−</button>
      <button type="button" class="dt-ctl dt-ctl-text" title="适应画布" @click="fit">适应</button>
      <button type="button" class="dt-ctl dt-ctl-text" title="重置为 100%" @click="zoomReset">1:1</button>
    </div>
    <div v-if="showMinimap" ref="minimapRef" class="dt-minimap"></div>
  </div>
</template>

<script setup>
import { onMounted, onBeforeUnmount, watch, ref, nextTick } from 'vue'
import { Graph } from '@antv/x6'
import { Export } from '@antv/x6-plugin-export'
import { MiniMap } from '@antv/x6-plugin-minimap'
import '@antv/x6-plugin-minimap/lib/index.css'
import dagre from '@dagrejs/dagre'
import { ROLE_COLORS, shortPort } from '../api'

const props = defineProps({
  graph: { type: Object, default: () => ({ nodes: [], edges: [] }) },
  layout: { type: String, default: 'TB' },
  search: { type: String, default: '' },
  showUnmanaged: { type: Boolean, default: false },
  showEdgeLabels: { type: Boolean, default: true },
  positions: { type: Object, default: () => ({}) },
  groupByFloor: { type: Boolean, default: false },
  highlights: { type: Object, default: null },
  focus: { type: Boolean, default: false },
  showIds: { type: Array, default: () => [] },
  flow: { type: Boolean, default: false },
  showMinimap: { type: Boolean, default: false },
  // 连线样式：auto=自动混用（折线+曲线），curve=全部纯曲线，orth=全部折线
  edgeStyle: { type: String, default: 'auto' },
})
const emit = defineEmits(['select-node', 'select-edge', 'ready'])

const canvasRef = ref(null)
const minimapRef = ref(null)
let graph = null
let nodeShapeRegistered = false
let selectedNodeId = ''
let selectedEdgeId = ''

const ROLE_FILL = {
  core: '#ffe3e3',
  router: '#fff3bf',
  firewall: '#ffe8e8',
  aggregation: '#e7f5ff',
  server: '#e6fcf5',
  access: '#f1f3f5',
  unknown: '#f8f9fa',
  terminal: '#e0f2fe',
}

function registerNodeShape() {
  if (nodeShapeRegistered) return
  nodeShapeRegistered = true
  Graph.registerNode('np-device-rect', {
    inherit: 'rect',
    width: 150,
    height: 54,
    markup: [
      { tagName: 'rect', selector: 'body' },
      { tagName: 'text', selector: 'nameText' },
      { tagName: 'text', selector: 'ipText' },
    ],
    attrs: {
      body: {
        refWidth: '100%', refHeight: '100%', rx: 8, ry: 8,
        fill: '#f1f3f5', stroke: '#adb5bd', strokeWidth: 2,
      },
      nameText: {
        refX: 0.5, refY: 0.34, textAnchor: 'middle', textVerticalAnchor: 'middle',
        fontSize: 11.5, fontWeight: 600, fill: '#111827',
      },
      ipText: {
        refX: 0.5, refY: 0.68, textAnchor: 'middle', textVerticalAnchor: 'middle',
        fontSize: 10, fill: '#475569',
      },
    },
  })
}

function nodeIpText(n) {
  const ips = [n.ip, ...(n.attachedIps || [])].filter(Boolean)
  return ips.join(' / ') || (n.managed ? '' : '未纳管')
}

function textWidthPx(text) {
  const s = String(text || '')
  let w = 0
  for (const ch of s) w += ch.charCodeAt(0) > 255 ? 11.5 : 6.9
  return w
}

function nodeSize(n) {
  const name = String(n.label || n.ip || n.id || '')
  const ips = nodeIpText(n)
  const width = Math.max(148, Math.min(360, Math.max(textWidthPx(name), textWidthPx(ips)) + 28))
  return { width: Math.round(width), height: 54 }
}

function nodeBaseStroke(n) {
  if (!n.managed) return '#868e96'
  return ROLE_COLORS[n.role] || '#868e96'
}

function nodeBaseFill(n) {
  if (!n.managed) return '#ffffff'
  return ROLE_FILL[n.role] || '#f1f3f5'
}

function visibleNodes() {
  const nodes = props.graph?.nodes || []
  if (props.showUnmanaged) return nodes
  const forced = new Set(props.showIds || [])
  return nodes.filter((n) => n.managed || forced.has(n.id))
}

function floorOf(n) {
  const label = String(n.label || n.id || '')
  const m = label.match(/(?:^|[-_\s])(\d{1,2})F(?:[-_\s]|$)/i) || label.match(/(\d{1,2})楼/)
  return m ? `${parseInt(m[1], 10)}F` : '其他'
}

// 防止节点框重叠：对重叠的节点对沿重叠较小的方向推开，保证最小间距
function resolveOverlaps(nodes, pos, gap = 22) {
  const boxes = () => nodes.map((n) => {
    const s = nodeSize(n)
    const p = pos[n.id] || { x: 0, y: 0 }
    pos[n.id] = p
    return { id: n.id, x: p.x, y: p.y, w: s.width, h: s.height }
  })
  for (let iter = 0; iter < 10; iter += 1) {
    const list = boxes()
    let moved = false
    for (let i = 0; i < list.length; i += 1) {
      for (let j = i + 1; j < list.length; j += 1) {
        const a = list[i]
        const b = list[j]
        const ox = Math.min(a.x + a.w + gap, b.x + b.w + gap) - Math.max(a.x, b.x)
        const oy = Math.min(a.y + a.h + gap, b.y + b.h + gap) - Math.max(a.y, b.y)
        if (ox <= 0 || oy <= 0) continue
        moved = true
        if (ox < oy) {
          const dir = (a.x + a.w / 2 <= b.x + b.w / 2) ? -1 : 1
          a.x += dir * (ox / 2 + 1)
          b.x -= dir * (ox / 2 + 1)
        } else {
          const dir = (a.y + a.h / 2 <= b.y + b.h / 2) ? -1 : 1
          a.y += dir * (oy / 2 + 1)
          b.y -= dir * (oy / 2 + 1)
        }
        pos[a.id] = { x: a.x, y: a.y }
        pos[b.id] = { x: b.x, y: b.y }
      }
    }
    if (!moved) break
  }
  for (const n of nodes) {
    const p = pos[n.id]
    if (p) pos[n.id] = { x: Math.round(p.x), y: Math.round(p.y) }
  }
  return pos
}

function computePositions(nodes, edges, layoutName) {
  const pos = {}
  if (!nodes.length) return pos
  const nodeById = new Map(nodes.map((n) => [n.id, n]))
  const sizeOf = (n) => nodeSize(n)

  if (props.groupByFloor) {
    const groups = new Map()
    for (const n of nodes) {
      const f = floorOf(n)
      if (!groups.has(f)) groups.set(f, [])
      groups.get(f).push(n)
    }
    let y = 0
    for (const [, members] of Array.from(groups.entries()).sort((a, b) => String(a[0]).localeCompare(String(b[0])))) {
      const cols = Math.max(1, Math.min(members.length, 4))
      members.forEach((n, i) => {
        const s = sizeOf(n)
        const col = i % cols
        const row = Math.floor(i / cols)
        pos[n.id] = { x: col * 210, y: y + row * 86 }
        void s
      })
      y += Math.ceil(members.length / cols) * 86 + 36
    }
    return resolveOverlaps(nodes, pos)
  }

  if (layoutName === 'circle') {
    const r = Math.max(180, (nodes.length * 90) / (Math.PI * 2))
    nodes.forEach((n, i) => {
      const a = (Math.PI * 2 * i) / nodes.length
      pos[n.id] = { x: Math.round(r + Math.sin(a) * r), y: Math.round(r - Math.cos(a) * r) }
    })
    return resolveOverlaps(nodes, pos)
  }

  if (layoutName === 'grid') {
    const cols = Math.max(1, Math.ceil(Math.sqrt(nodes.length)))
    nodes.forEach((n, i) => {
      pos[n.id] = { x: (i % cols) * 230, y: Math.floor(i / cols) * 100 }
    })
    return resolveOverlaps(nodes, pos)
  }

  if (layoutName === 'concentric') {
    const sorted = [...nodes].sort((a, b) => (b.degree || 0) - (a.degree || 0))
    let idx = 0
    let ring = 0
    while (idx < sorted.length) {
      const count = Math.min(sorted.length - idx, Math.max(1, ring * 6))
      const r = ring * 220
      for (let k = 0; k < count; k += 1) {
        const n = sorted[idx + k]
        const a = (Math.PI * 2 * k) / count
        pos[n.id] = { x: Math.round(600 + Math.sin(a) * r), y: Math.round(500 - Math.cos(a) * r) }
      }
      idx += count
      ring += 1
    }
    return pos
  }

  // TB / LR / cose 统一使用 dagre 分层布局，正交连线更整齐
  const g = new dagre.graphlib.Graph({ multigraph: false })
  const rankdir = layoutName === 'LR' ? 'LR' : 'TB'
  g.setGraph({
    rankdir,
    // 增大层间距/节点间距，使用 network-simplex 减少长边交叉，降低节点与连线重叠
    nodesep: rankdir === 'LR' ? 46 : 52,
    ranksep: rankdir === 'LR' ? 140 : 112,
    ranker: 'network-simplex',
    acyclicer: 'greedy',
    marginx: 40,
    marginy: 40,
  })
  g.setDefaultEdgeLabel(() => ({}))
  for (const n of nodes) {
    const s = sizeOf(n)
    g.setNode(n.id, { width: s.width, height: s.height })
  }
  const seen = new Set()
  for (const e of edges) {
    if (!nodeById.has(e.source) || !nodeById.has(e.target) || e.source === e.target) continue
    const pair = e.source < e.target ? `${e.source}|${e.target}` : `${e.target}|${e.source}`
    if (seen.has(pair)) continue
    seen.add(pair)
    g.setEdge(e.source, e.target, { minlen: 1, weight: 1 })
  }
  dagre.layout(g)
  for (const n of nodes) {
    const info = g.node(n.id)
    if (!info) continue
    const s = sizeOf(n)
    pos[n.id] = { x: Math.round(info.x - s.width / 2), y: Math.round(info.y - s.height / 2) }
  }
  return resolveOverlaps(nodes, pos)
}

function edgeLabelText(e) {
  if (e.manual) {
    return `${e.linkType === 'manual' ? '手工' : '经传输'} · ${e.transportLabel || e.circuitNo || '补充链路'}`
  }
  const a = shortPort(e.sourcePort)
  const b = shortPort(e.targetPort)
  if (a && b) return `${a} -- ${b}`
  return a || b || ''
}

function edgeBaseStroke(e, sourceNode, targetNode) {
  if (e.manual) return e.linkType === 'manual' || e.kind === 'manual' ? '#0ea5e9' : '#8b5cf6'
  if ((sourceNode && !sourceNode.managed) || (targetNode && !targetNode.managed)) return '#cbd5e1'
  return e.mutual ? '#94a3b8' : '#d97706'
}

function setEdgeLabels(edge, text, opacity = 1) {
  if (!props.showEdgeLabels || !text) {
    edge.setLabels([])
    return
  }
  edge.setLabels([{
    position: 0.5,
    attrs: {
      label: {
        text,
        fontSize: 9,
        fill: '#475569',
        opacity,
        textAnchor: 'middle',
        textVerticalAnchor: 'middle',
      },
    },
  }])
}

// 线缆样式混用：相邻层级的常规链路走直角折线；跨层长链路 / 同层链路改为平滑曲线，减少正交线拥挤
let classifyRaf = 0
function scheduleClassifyRoutes() {
  if (classifyRaf) return
  classifyRaf = requestAnimationFrame(() => {
    classifyRaf = 0
    classifyEdgeRoutes()
  })
}

function classifyEdgeRoutes() {
  if (!graph) return
  const edges = graph.getEdges()
  if (!edges.length) return
  const horizontal = (props.layout || 'TB') === 'LR'
  const mode = props.edgeStyle || 'auto'
  const boxOf = (cell) => {
    if (!cell) return null
    const p = cell.position()
    const s = cell.getSize()
    return {
      cx: p.x + s.width / 2, cy: p.y + s.height / 2,
      left: p.x, top: p.y, right: p.x + s.width, bottom: p.y + s.height,
      width: s.width, height: s.height,
    }
  }
  const boxes = edges.map((e) => ({ a: boxOf(e.getSourceCell()), b: boxOf(e.getTargetCell()) }))
  const rankDist = boxes.map(({ a, b }) => {
    if (!a || !b) return 0
    return Math.abs(horizontal ? b.cx - a.cx : b.cy - a.cy)
  })
  const sorted = rankDist.filter((d) => d > 1).sort((x, y) => x - y)
  const median = sorted.length ? sorted[Math.floor(sorted.length / 2)] : (horizontal ? 140 : 112)
  const longThreshold = Math.max(median * 1.8, horizontal ? 240 : 190)
  const sameRankMax = Math.max(24, median * 0.35)

  const plans = []
  edges.forEach((e, idx) => {
    const { a, b } = boxes[idx]
    if (!a || !b) return
    const d = rankDist[idx]
    const raw = e.getData()?.raw || {}
    let type = 'orth'
    if (mode === 'curve') type = 'curve'
    else if (mode === 'orth') type = 'orth'
    else if (d > longThreshold || (d > 0 && d < sameRankMax) || Boolean(raw.manual)) type = 'curve'
    if (type === 'orth') {
      const goingDownOrRight = horizontal ? b.cx >= a.cx : b.cy >= a.cy
      const gap = horizontal
        ? (goingDownOrRight ? b.left - a.right : a.left - b.right)
        : (goingDownOrRight ? b.top - a.bottom : a.top - b.bottom)
      const base = horizontal
        ? (goingDownOrRight ? (a.right + b.left) / 2 : (b.right + a.left) / 2)
        : (goingDownOrRight ? (a.bottom + b.top) / 2 : (b.bottom + a.top) / 2)
      const bucketKey = `${goingDownOrRight ? '1' : '0'}|${Math.round(base / 32)}`
      plans.push({ e, type, a, b, base, gap: Math.max(0, gap), bucketKey, idx })
    } else {
      plans.push({ e, type, a, b, idx })
    }
  })

  // 按通道桶给折线分配独立车道，避免多条折线挤在一起
  const buckets = new Map()
  for (const p of plans) {
    if (p.type !== 'orth') continue
    if (!buckets.has(p.bucketKey)) buckets.set(p.bucketKey, [])
    buckets.get(p.bucketKey).push(p)
  }
  for (const [key, list] of buckets.entries()) {
    const goingPositive = key.startsWith('1|')
    list.sort((x, y) => (horizontal ? x.a.cy - y.a.cy : x.a.cx - y.a.cx))
    // 自动模式下，同一通道过于拥挤时，多出的线自动改用纯曲线分流
    if (mode === 'auto' && list.length > 6) {
      list.forEach((p, i) => { if (i >= Math.floor(list.length / 2)) p.type = 'curve' })
    }
    const orth = list.filter((p) => p.type === 'orth')
    if (!orth.length) continue
    const minGap = Math.min(...orth.map((p) => p.gap || 0))
    const spacing = Math.max(4, Math.min(12, (minGap > 0 ? (minGap - 16) / Math.max(1, orth.length) : 8)))
    orth.forEach((p, i) => {
      p.lane = p.base + ((i - (orth.length - 1) / 2) * spacing) * 1
      p.goingPositive = goingPositive
    })
  }

  for (const p of plans) {
    const { e, a, b } = p
    if (p.type === 'curve') {
      e.setRouter({ name: 'normal' })
      e.setConnector({ name: 'smooth' })
      e.setVertices([])
      continue
    }
    const lane = p.lane != null ? p.lane : p.base
    let vertices = []
    if (horizontal) {
      vertices = [
        { x: Math.round(lane), y: Math.round(a.cy) },
        { x: Math.round(lane), y: Math.round(b.cy) },
      ]
    } else {
      vertices = [
        { x: Math.round(a.cx), y: Math.round(lane) },
        { x: Math.round(b.cx), y: Math.round(lane) },
      ]
    }
    e.setRouter({ name: 'normal' })
    e.setConnector({ name: 'rounded', args: { radius: 10 } })
    e.setVertices(vertices)
  }
}

function disposeGraph() {
  if (graph) {
    graph.dispose()
    graph = null
  }
  if (minimapRef.value) minimapRef.value.innerHTML = ''
}

function initGraph() {
  if (!canvasRef.value) return
  registerNodeShape()
  disposeGraph()
  selectedNodeId = ''
  selectedEdgeId = ''
  const allNodes = visibleNodes()
  const visibleIds = new Set(allNodes.map((n) => n.id))
  const edges = (props.graph?.edges || []).filter((e) => visibleIds.has(e.source) && visibleIds.has(e.target))
  const nodeById = new Map(allNodes.map((n) => [n.id, n]))

  graph = new Graph({
    container: canvasRef.value,
    autoResize: true,
    background: { color: 'transparent' },
    grid: { visible: true, size: 16, type: 'dot', args: { color: 'rgba(148,163,184,0.35)', thickness: 1 } },
    panning: { enabled: true, modifiers: null, eventTypes: ['leftMouseDown'] },
    mousewheel: { enabled: true, modifiers: null, zoomAtMousePosition: true, factor: 1.15, minScale: 0.15, maxScale: 4 },
    interacting: {
      nodeMovable: true,
      edgeMovable: false,
      edgeLabelMovable: false,
      arrowheadMovable: false,
      vertexMovable: false,
      vertexAddable: false,
      vertexDeletable: false,
      edgeRemovable: false,
      nodeRemovable: false,
      magnetConnectable: false,
    },
  })
  graph.use(new Export())

  const computedPos = computePositions(allNodes, edges, props.layout || 'TB')
  const saved = props.positions || {}
  graph.batchUpdate(() => {
    for (const n of allNodes) {
      const s = nodeSize(n)
      const p = saved[n.id] && typeof saved[n.id].x === 'number'
        ? saved[n.id]
        : (computedPos[n.id] || { x: 0, y: 0 })
      graph.addNode({
        id: n.id,
        shape: 'np-device-rect',
        x: p.x,
        y: p.y,
        width: s.width,
        height: s.height,
        zIndex: 10,
        data: { raw: n },
        attrs: {
          body: {
            fill: nodeBaseFill(n),
            stroke: nodeBaseStroke(n),
            strokeWidth: n.managed ? 2 : 1.5,
            strokeDasharray: n.managed ? '' : '5 3',
          },
          nameText: { text: n.label || n.ip || n.id },
          ipText: { text: nodeIpText(n) },
        },
      })
    }
    for (const e of edges) {
      const sn = nodeById.get(e.source)
      const tn = nodeById.get(e.target)
      const stroke = edgeBaseStroke(e, sn, tn)
      graph.addEdge({
        id: e.id,
        source: e.source,
        target: e.target,
        zIndex: 1,
        data: { raw: e },
        router: { name: 'manhattan', args: { padding: 18 } },
        connector: { name: 'rounded', args: { radius: 6 } },
        attrs: {
          line: {
            stroke,
            strokeWidth: 1.7,
            strokeDasharray: (e.mutual && !e.manual) ? '' : '5 4',
            targetMarker: { name: 'classic', size: 5 },
            sourceMarker: null,
          },
        },
      })
      const edge = graph.getCellById(e.id)
      if (edge) setEdgeLabels(edge, edgeLabelText(e))
    }
  })
  classifyEdgeRoutes()
  graph.on('node:change:position', scheduleClassifyRoutes)

  graph.on('node:click', ({ node }) => {
    selectedNodeId = node.id
    selectedEdgeId = ''
    applyVisualState()
    emit('select-node', node.getData()?.raw || null)
  })
  graph.on('edge:click', ({ edge }) => {
    selectedEdgeId = edge.id
    selectedNodeId = ''
    applyVisualState()
    emit('select-edge', edge.getData()?.raw || null)
  })
  graph.on('blank:click', () => {
    selectedNodeId = ''
    selectedEdgeId = ''
    applyVisualState()
    emit('select-node', null)
    emit('select-edge', null)
  })

  applyVisualState()
  requestAnimationFrame(() => {
    fit()
    installMinimap()
    emit('ready')
  })
}

function installMinimap() {
  if (!graph || !props.showMinimap || !minimapRef.value) return
  if (minimapRef.value.childElementCount > 0) return
  graph.use(new MiniMap({
    container: minimapRef.value,
    width: 184,
    height: 124,
    padding: 8,
    scalable: true,
  }))
}

function applyVisualState() {
  if (!graph) return
  const searchText = String(props.search || '').trim().toLowerCase()
  const hlNodes = props.highlights?.nodes || []
  const hlLinks = props.highlights?.links || []
  const hasHls = hlNodes.length > 0 || hlLinks.length > 0
  const rawOfNode = (cell) => cell.getData()?.raw || {}
  const nodeVals = (cell) => {
    const raw = rawOfNode(cell)
    return [cell.id, raw.id, raw.label, raw.ip, raw.alias].filter(Boolean).map((v) => String(v).toLowerCase())
  }
  const nodeMatches = (cell, item) => {
    const it = typeof item === 'string' ? { name: item } : (item || {})
    const vals = nodeVals(cell)
    return [it.id, it.name, it.label, it.ip].filter(Boolean).map((v) => String(v).toLowerCase()).some((v) => vals.includes(v))
  }
  const nodeColor = new Map()
  for (const item of hlNodes) {
    graph.getNodes().forEach((n) => { if (nodeMatches(n, item)) nodeColor.set(n.id, item.color || '#f97316') })
  }
  const edgeColor = new Map()
  const normPort = (p) => shortPort(String(p || '')).replace(/\s+/g, '').toLowerCase()
  for (const item of hlLinks) {
    const srcT = [item.src].filter(Boolean).map((v) => String(v).toLowerCase())
    const dstT = [item.dst].filter(Boolean).map((v) => String(v).toLowerCase())
    const itemSP = normPort(item.srcPort)
    const itemDP = normPort(item.dstPort)
    const candidates = []
    graph.getEdges().forEach((e) => {
      const sV = nodeVals(e.getSourceCell())
      const tV = nodeVals(e.getTargetCell())
      const fwd = srcT.some((v) => sV.includes(v)) && dstT.some((v) => tV.includes(v))
      const rev = item.bidirectional && srcT.some((v) => tV.includes(v)) && dstT.some((v) => sV.includes(v))
      if (!fwd && !rev) return
      const raw = e.getData()?.raw || {}
      const eSP = normPort(raw.sourcePort)
      const eDP = normPort(raw.targetPort)
      const fwdPorts = (!itemSP || itemSP === eSP) && (!itemDP || itemDP === eDP)
      const revPorts = item.bidirectional && (!itemSP || itemSP === eDP) && (!itemDP || itemDP === eSP)
      const portMatch = (!itemSP && !itemDP) || fwdPorts || revPorts
      candidates.push({ edge: e, portMatch })
    })
    const strict = candidates.filter((c) => c.portMatch)
    const chosen = strict.length ? strict : candidates
    for (const { edge } of chosen) edgeColor.set(edge.id, item.color || '#f97316')
  }
  const searchHits = new Set()
  if (searchText) {
    for (const n of graph.getNodes()) {
      const raw = rawOfNode(n)
      const hay = [raw.label, raw.name, raw.ip, raw.model, ...(raw.attachedIps || [])].filter(Boolean).join(' ').toLowerCase()
      if (hay.includes(searchText)) searchHits.add(n.id)
    }
  }
  for (const n of graph.getNodes()) {
    const raw = rawOfNode(n)
    const isHl = nodeColor.has(n.id)
    const isSearch = searchHits.has(n.id)
    const isSel = n.id === selectedNodeId
    const dim = (props.focus && hasHls && !isHl) || (Boolean(searchText) && !isSearch)
    n.attr('body/fill', nodeBaseFill(raw))
    n.attr('body/stroke', isSel ? '#2563eb' : isSearch ? '#f59e0b' : isHl ? nodeColor.get(n.id) : nodeBaseStroke(raw))
    n.attr('body/strokeWidth', isSel || isSearch || isHl ? 4 : (raw.managed ? 2 : 1.5))
    n.attr('body/strokeDasharray', raw.managed ? '' : '5 3')
    n.attr('body/opacity', dim ? 0.22 : 1)
    n.attr('nameText/opacity', dim ? 0.25 : 1)
    n.attr('ipText/opacity', dim ? 0.25 : 1)
  }
  for (const e of graph.getEdges()) {
    const raw = e.getData()?.raw || {}
    const sn = rawOfNode(e.getSourceCell())
    const tn = rawOfNode(e.getTargetCell())
    const isHl = edgeColor.has(e.id)
    const isSel = e.id === selectedEdgeId
    const touchesSearch = Boolean(searchText) && (searchHits.has(e.getSourceCell()?.id) && searchHits.has(e.getTargetCell()?.id))
    const dim = (props.focus && hasHls && !isHl) || (Boolean(searchText) && !touchesSearch)
    const stroke = isSel ? '#2563eb' : isHl ? edgeColor.get(e.id) : edgeBaseStroke(raw, sn, tn)
    e.attr('line/stroke', stroke)
    e.attr('line/strokeWidth', isSel || isHl ? 3.4 : 1.7)
    e.attr('line/opacity', dim ? 0.16 : 1)
    setEdgeLabels(e, edgeLabelText(raw), dim ? 0.22 : 1)
  }
}

function applyLayout(name) {
  if (!graph) return
  const nodes = graph.getNodes()
  const edges = graph.getEdges()
  const rawNodes = nodes.map((n) => n.getData()?.raw).filter(Boolean)
  const rawEdges = edges.map((e) => e.getData()?.raw).filter(Boolean)
  const pos = computePositions(rawNodes, rawEdges, name || props.layout || 'TB')
  graph.batchUpdate(() => {
    for (const n of nodes) {
      const p = pos[n.id]
      if (p) n.position(p.x, p.y)
    }
  })
  requestAnimationFrame(() => {
    classifyEdgeRoutes()
    fit()
  })
}

function fit() {
  if (!graph) return
  graph.zoomToFit({ padding: 36, maxScale: 1.05 })
}

function zoomIn() {
  graph?.zoom(0.15)
}

function zoomOut() {
  graph?.zoom(-0.15)
}

function zoomReset() {
  graph?.zoomTo(1)
}

function getPositions() {
  const out = {}
  if (!graph) return out
  for (const n of graph.getNodes()) {
    const p = n.position()
    out[n.id] = { x: Math.round(p.x * 10) / 10, y: Math.round(p.y * 10) / 10 }
  }
  return out
}

function searchNow() {
  const text = String(props.search || '').trim().toLowerCase()
  applyVisualState()
  if (!graph || !text) return { count: 0, label: '' }
  const hits = graph.getNodes().filter((n) => {
    const raw = n.getData()?.raw || {}
    const hay = [raw.label, raw.name, raw.ip, raw.model, ...(raw.attachedIps || [])].filter(Boolean).join(' ').toLowerCase()
    return hay.includes(text)
  })
  if (hits.length) {
    if (graph.zoom() < 0.85) graph.zoomTo(0.95)
    graph.centerCell(hits[0])
  }
  return { count: hits.length, label: hits[0]?.getData()?.raw?.label || hits[0]?.getData()?.raw?.ip || '' }
}

function exportPngDataUrl(scale = 2) {
  return new Promise((resolve) => {
    if (!graph) { resolve(''); return }
    try {
      graph.toPNG((dataUri) => resolve(dataUri || ''), {
        backgroundColor: '#ffffff', padding: 24, ratio: String(scale),
      })
    } catch {
      resolve('')
    }
  })
}

function exportSvgString() {
  return new Promise((resolve) => {
    if (!graph) { resolve(''); return }
    try {
      graph.toSVG((dataUri) => {
        try {
          const raw = String(dataUri || '').split(',')[1] || ''
          if (String(dataUri).includes(';base64')) resolve(decodeURIComponent(escape(atob(raw))))
          else resolve(decodeURIComponent(raw))
        } catch {
          resolve('')
        }
      }, { preserveDimensions: true, copyStyles: true })
    } catch {
      resolve('')
    }
  })
}

function onWindowResize() {
  if (graph) graph.resize()
}

onMounted(() => {
  window.addEventListener('resize', onWindowResize)
  nextTick(() => initGraph())
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', onWindowResize)
  disposeGraph()
})

watch(
  () => [props.graph, props.showUnmanaged, props.groupByFloor, props.showEdgeLabels, props.showMinimap, (props.showIds || []).join('|')],
  () => nextTick(() => initGraph()),
  { deep: false },
)

watch(
  () => props.layout,
  (val) => applyLayout(val),
)

watch(
  () => props.edgeStyle,
  () => classifyEdgeRoutes(),
)

watch(
  () => props.positions,
  () => {
    if (!graph) return
    const saved = props.positions || {}
    const keys = Object.keys(saved)
    if (!keys.length) return
    graph.batchUpdate(() => {
      for (const n of graph.getNodes()) {
        const p = saved[n.id]
        if (p && typeof p.x === 'number' && typeof p.y === 'number') n.position(p.x, p.y)
      }
    })
    requestAnimationFrame(() => {
      classifyEdgeRoutes()
      fit()
    })
  },
  { deep: true },
)

watch(
  () => [props.highlights, props.focus, props.search],
  () => applyVisualState(),
  { deep: true },
)

defineExpose({
  getCy: () => graph,
  fit,
  runLayout: applyLayout,
  getPositions,
  searchNow,
  exportPngDataUrl,
  exportSvgString,
})
</script>

<style scoped>
.dt-wrap {
  position: relative;
  width: 100%;
  height: 100%;
  min-height: 300px;
  overflow: hidden;
  background: #fbfcfe;
  border-radius: 8px;
}
.dt-canvas {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
}
.dt-controls {
  position: absolute;
  left: 10px;
  top: 10px;
  z-index: 5;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.dt-ctl {
  min-width: 34px;
  height: 28px;
  border: 1px solid #dbe3ee;
  border-radius: 6px;
  background: rgba(255, 255, 255, 0.95);
  color: #334155;
  font-size: 13px;
  cursor: pointer;
  box-shadow: 0 2px 6px rgba(15, 23, 42, 0.08);
}
.dt-ctl:hover {
  background: #eff6ff;
  color: #1d4ed8;
}
.dt-ctl-text {
  font-size: 11px;
  padding: 0 6px;
}
.dt-minimap {
  position: absolute;
  right: 10px;
  bottom: 10px;
  z-index: 5;
  width: 184px;
  height: 124px;
  border: 1px solid #dbe3ee;
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.94);
  box-shadow: 0 2px 10px rgba(15, 23, 42, 0.12);
  overflow: hidden;
}
.dt-minimap :deep(.x6-widget-minimap) {
  background: transparent;
}
</style>
