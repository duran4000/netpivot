<template>
  <div ref="wrapRef" class="dt-wrap" :class="{ 'dt-fs': fsMode }" @contextmenu.prevent>
    <div ref="canvasRef" class="dt-canvas"></div>
    <div class="dt-controls">
      <button type="button" class="dt-ctl" title="放大" aria-label="放大拓扑" @click="zoomIn">+</button>
      <button type="button" class="dt-ctl" title="缩小" aria-label="缩小拓扑" @click="zoomOut">−</button>
      <button type="button" class="dt-ctl dt-ctl-text" title="适应画布" aria-label="适应画布" @click="fit">适应</button>
      <button type="button" class="dt-ctl dt-ctl-text" title="重置为 100%" aria-label="重置为 100%" @click="zoomReset">1:1</button>
      <button type="button" class="dt-ctl dt-ctl-text" :title="fsMode ? '退出全屏 (Esc)' : '全屏显示拓扑'"
        :aria-label="fsMode ? '退出全屏' : '全屏显示拓扑'" @click="toggleFullscreen">{{ fsMode ? '退出' : '全屏' }}</button>
    </div>
    <div v-if="showMinimap" ref="minimapRef" class="dt-minimap"></div>
    <div
      v-if="radial.visible"
      class="np-radial is-device"
      :style="{ left: radial.x + 'px', top: radial.y + 'px' }"
      @contextmenu.prevent
    >
      <div class="np-radial-core">
        <el-icon :size="15"><Monitor /></el-icon>
        <span class="np-radial-core-label">{{ radial.title }}</span>
      </div>
      <button
        v-for="(it, i) in radial.items"
        :key="it.key"
        type="button"
        class="np-radial-item"
        :style="radialItemStyle(i, radial.items.length)"
        :title="it.title || it.label"
        @click.stop="onRadialItem(it)"
      >
        <el-icon :size="17"><component :is="it.icon" /></el-icon>
        <span class="np-radial-item-label">{{ it.label }}</span>
      </button>
    </div>
  </div>
</template>

<script setup>
import { onMounted, onActivated, onBeforeUnmount, watch, ref, nextTick, reactive } from 'vue'
import { Graph } from '@antv/x6'
import { Export } from '@antv/x6-plugin-export'
import { MiniMap } from '@antv/x6-plugin-minimap'
import { Selection } from '@antv/x6-plugin-selection'
import '@antv/x6-plugin-minimap/lib/index.css'
import {
  Monitor, Document, DataAnalysis, Position, FirstAidKit, CopyDocument,
} from '@element-plus/icons-vue'
import dagre from '@dagrejs/dagre'
import { ROLE_COLORS, shortPort } from '../api'
import '../x6-topology.css'

const props = defineProps({
  graph: { type: Object, default: () => ({ nodes: [], edges: [] }) },
  layout: { type: String, default: 'LR' },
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
  // 连线样式：curve=全部纯曲线（默认），auto=自动混用，orth=全部折线
  edgeStyle: { type: String, default: 'curve' },
})
const emit = defineEmits(['select-node', 'select-edge', 'device-action', 'ready'])

const canvasRef = ref(null)
const minimapRef = ref(null)
const wrapRef = ref(null)
const fsMode = ref(false)
let usingNativeFs = false
let graph = null
let nodeShapeRegistered = false
let selectedNodeId = ''
let selectedEdgeId = ''
let resizeObserver = null
let initRetryTimer = 0
let initRetryCount = 0
let renderToken = 0
let lastCanvasSize = { w: 0, h: 0 }

const radial = reactive({
  visible: false,
  x: 0,
  y: 0,
  title: '',
  items: [],
  payload: null,
})

function hideRadial() {
  radial.visible = false
}

function radialItemStyle(i, n) {
  const angle = -Math.PI / 2 + (Math.PI * 2 * i) / Math.max(1, n)
  const r = 88
  return {
    transform: `translate(-50%, -50%) translate(${Math.round(Math.cos(angle) * r)}px, ${Math.round(Math.sin(angle) * r)}px)`,
  }
}

function radialAnchor(ev) {
  const el = canvasRef.value
  if (!el || !ev) return { x: 0, y: 0 }
  const rect = el.getBoundingClientRect()
  const pad = 130
  return {
    x: Math.min(Math.max((ev.clientX || 0) - rect.left, pad), Math.max(pad, rect.width - pad)),
    y: Math.min(Math.max((ev.clientY || 0) - rect.top, pad), Math.max(pad, rect.height - pad)),
  }
}

function showDeviceRadial(node, ev) {
  const d = node.getData()?.raw || {}
  const items = [
    { key: 'snapshot', label: '快照文本', title: '查看该设备最新快照文本', icon: Document },
    { key: 'info', label: '解析信息', title: '查看解析出的主要信息', icon: DataAnalysis },
  ]
  if (d.ip) {
    items.push({ key: 'terminal', label: '终端追踪', title: '在终端追踪中查询该 IP', icon: Position })
  }
  if (d.managed && d.ip) {
    items.push({ key: 'ports', label: '端口面板', title: '打开设备端口面板', icon: Monitor })
  }
  if (d.ip) {
    items.push({ key: 'diagnose', label: '排障诊断', title: '一键排障诊断', icon: FirstAidKit })
  }
  items.push({ key: 'copy', label: '复制信息', title: '复制设备名称与 IP', icon: CopyDocument })
  const pt = radialAnchor(ev)
  radial.title = d.label || d.ip || d.id || '设备'
  radial.items = items
  radial.payload = d
  radial.x = pt.x
  radial.y = pt.y
  radial.visible = true
}

function onRadialItem(it) {
  const payload = radial.payload
  hideRadial()
  if (!payload) return
  emit('device-action', { action: it.key, device: payload })
}

function onDocumentPointerDown(ev) {
  if (!radial.visible) return
  const target = ev.target
  if (target && typeof target.closest === 'function' && target.closest('.np-radial')) return
  hideRadial()
}

function onRadialKeydown(e) {
  if (e.key !== 'Escape') return
  if (fsMode.value && !document.fullscreenElement) {
    exitFullscreen()
    e.preventDefault()
    return
  }
  if (radial.visible) {
    hideRadial()
    e.preventDefault()
  }
}

function refitAfterFullscreen() {
  nextTick(() => setTimeout(() => { if (graph) fit() }, 150))
}

function onFullscreenChange() {
  // 原生全屏被 Esc 或系统退出时，同步退出画布全屏样式
  if (!document.fullscreenElement && fsMode.value && usingNativeFs) {
    usingNativeFs = false
    fsMode.value = false
    refitAfterFullscreen()
  }
}

function enterFullscreen() {
  fsMode.value = true
  usingNativeFs = false
  document.addEventListener('fullscreenchange', onFullscreenChange)
  const el = wrapRef.value
  if (el?.requestFullscreen) {
    el.requestFullscreen().then(() => { usingNativeFs = true }).catch(() => { usingNativeFs = false })
  }
  refitAfterFullscreen()
}

function exitFullscreen() {
  if (document.fullscreenElement) document.exitFullscreen?.().catch(() => {})
  usingNativeFs = false
  fsMode.value = false
  document.removeEventListener('fullscreenchange', onFullscreenChange)
  refitAfterFullscreen()
}

function toggleFullscreen() {
  if (fsMode.value) exitFullscreen()
  else enterFullscreen()
}

function clearInitTimer() {
  if (initRetryTimer) {
    clearTimeout(initRetryTimer)
    initRetryTimer = 0
  }
}

// 页面切换/首次挂载时容器可能尚未完成布局，等容器有实际尺寸后再初始化，避免画布尺寸为 0 导致空白
function scheduleInitGraph() {
  clearInitTimer()
  initRetryCount = 0
  const tryInit = () => {
    const el = canvasRef.value
    if (!el) return
    if (el.clientWidth < 2 || el.clientHeight < 2) {
      initRetryCount += 1
      if (initRetryCount <= 80) {
        initRetryTimer = setTimeout(tryInit, 80)
      }
      return
    }
    initGraph()
  }
  initRetryTimer = setTimeout(tryInit, 0)
}

function setupResizeObserver() {
  if (resizeObserver) {
    resizeObserver.disconnect()
    resizeObserver = null
  }
  const el = canvasRef.value
  if (!el || typeof ResizeObserver === 'undefined') return
  resizeObserver = new ResizeObserver(() => {
    const cur = canvasRef.value
    if (!graph || !cur) return
    const w = cur.clientWidth
    const h = cur.clientHeight
    if (w < 2 || h < 2) return
    const wasEmpty = lastCanvasSize.w < 2 || lastCanvasSize.h < 2
    lastCanvasSize = { w, h }
    graph.resize(w, h)
    if (wasEmpty) {
      requestAnimationFrame(() => { if (graph) fit() })
    } else {
      // 画布尺寸变化（全屏、侧栏折叠等）后重新居中，避免图形偏向一侧
      requestAnimationFrame(() => { if (graph) graph.centerContent() })
    }
  })
  resizeObserver.observe(el)
}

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
  try {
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
  } catch (e) {
    // X6 节点注册表是全局的，页面重新挂载后形状已存在，忽略重复注册错误
    if (!String(e?.message || e).includes('already registered')) {
      nodeShapeRegistered = false
      throw e
    }
  }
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

function nodeNameText(n) {
  return `${n.isRoot ? '★ ' : ''}${n.label || n.ip || n.id || ''}`
}

function nodeSize(n) {
  const name = String(nodeNameText(n))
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

  // 网络根设备：分层布局以根设备为起点，从其向外按 BFS 层级展开（未设置根时保持原有连线方向）
  const rootNode = nodes.find((n) => n.isRoot)
    || (props.graph?.root?.ip ? nodes.find((n) => n.ip === props.graph.root.ip) : null)
    || null
  const bfsDepth = new Map()
  if (rootNode) {
    const rootAdj = new Map(nodes.map((n) => [n.id, []]))
    for (const e of edges) {
      if (!rootAdj.has(e.source) || !rootAdj.has(e.target) || e.source === e.target) continue
      rootAdj.get(e.source).push(e.target)
      rootAdj.get(e.target).push(e.source)
    }
    const queue = [rootNode.id]
    bfsDepth.set(rootNode.id, 0)
    while (queue.length) {
      const cur = queue.shift()
      for (const nb of rootAdj.get(cur) || []) {
        if (!bfsDepth.has(nb)) {
          bfsDepth.set(nb, bfsDepth.get(cur) + 1)
          queue.push(nb)
        }
      }
    }
  }

  // TB / LR 统一使用 dagre 分层布局；根据整图宽高迭代调整层间距与同层间距，尽量让整体接近正方形
  const rankdir = layoutName === 'TB' ? 'TB' : 'LR'
  const dagreEdges = []
  {
    const seen = new Set()
    for (const e of edges) {
      if (!nodeById.has(e.source) || !nodeById.has(e.target) || e.source === e.target) continue
      const pair = e.source < e.target ? `${e.source}|${e.target}` : `${e.target}|${e.source}`
      if (seen.has(pair)) continue
      seen.add(pair)
      let source = e.source
      let target = e.target
      // 把无向链路统一成从根向外的方向，让根设备处于顶层/最左层
      if (rootNode && bfsDepth.has(e.source) && bfsDepth.has(e.target)) {
        if (bfsDepth.get(e.source) > bfsDepth.get(e.target)) {
          source = e.target
          target = e.source
        }
      }
      dagreEdges.push([source, target])
    }
  }

  const runDagre = (ranksep, nodesep) => {
    const g = new dagre.graphlib.Graph({ multigraph: false })
    g.setGraph({
      rankdir,
      nodesep,
      ranksep,
      ranker: 'network-simplex',
      acyclicer: 'greedy',
      marginx: 16,
      marginy: 16,
    })
    g.setDefaultEdgeLabel(() => ({}))
    for (const n of nodes) {
      const s = sizeOf(n)
      g.setNode(n.id, { width: s.width, height: s.height })
    }
    for (const [source, target] of dagreEdges) {
      g.setEdge(source, target, { minlen: 1, weight: 1 })
    }
    dagre.layout(g)
    const out = {}
    let minX = Infinity
    let minY = Infinity
    let maxX = -Infinity
    let maxY = -Infinity
    for (const n of nodes) {
      const info = g.node(n.id)
      if (!info) continue
      const s = sizeOf(n)
      const x = Math.round(info.x - s.width / 2)
      const y = Math.round(info.y - s.height / 2)
      out[n.id] = { x, y }
      minX = Math.min(minX, x)
      minY = Math.min(minY, y)
      maxX = Math.max(maxX, x + s.width)
      maxY = Math.max(maxY, y + s.height)
    }
    return { out, W: Math.max(1, maxX - minX), H: Math.max(1, maxY - minY) }
  }

  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v))
  const isLR = rankdir === 'LR'
  const minRanksep = isLR ? 220 : 200
  const maxRanksep = 1000
  const minNodesep = 84
  const maxNodesep = 720
  let ranksep = isLR ? 640 : 400
  let nodesep = 92
  let result = runDagre(ranksep, nodesep)
  for (let i = 0; i < 6; i += 1) {
    const ratio = result.W / result.H
    if (ratio >= 0.88 && ratio <= 1.14) break
    const factor = Math.sqrt(ratio)
    // 横向布局时 ranksep 控制宽度，纵向布局时 ranksep 控制高度，按方向交换调整
    const nextRanksep = clamp(isLR ? ranksep / factor : ranksep * factor, minRanksep, maxRanksep)
    const nextNodesep = clamp(isLR ? nodesep * factor : nodesep / factor, minNodesep, maxNodesep)
    if (Math.abs(nextRanksep - ranksep) < 1 && Math.abs(nextNodesep - nodesep) < 1) break
    ranksep = nextRanksep
    nodesep = nextNodesep
    result = runDagre(ranksep, nodesep)
  }

  // 每一层设备以整图中心线对齐，避免设备全部偏向一侧，让横向/纵向布局更对称
  const records = nodes.map((n) => {
    const s = sizeOf(n)
    const p = result.out[n.id]
    return p ? { id: n.id, w: s.width, h: s.height, x: p.x, y: p.y } : null
  }).filter(Boolean)
  if (records.length > 1) {
    const primaryOf = (r) => (isLR ? r.x + r.w / 2 : r.y + r.h / 2)
    const crossMinOf = (r) => (isLR ? r.y : r.x)
    const crossMaxOf = (r) => (isLR ? r.y + r.h : r.x + r.w)
    const globalMin = Math.min(...records.map(crossMinOf))
    const globalMax = Math.max(...records.map(crossMaxOf))
    const targetCenter = (globalMin + globalMax) / 2
    const sorted = [...records].sort((a, b) => primaryOf(a) - primaryOf(b))
    const clusters = []
    for (const r of sorted) {
      const last = clusters[clusters.length - 1]
      if (last && Math.abs(primaryOf(r) - primaryOf(last[0])) <= 40) last.push(r)
      else clusters.push([r])
    }
    for (const group of clusters) {
      const lo = Math.min(...group.map(crossMinOf))
      const hi = Math.max(...group.map(crossMaxOf))
      const delta = Math.round(targetCenter - (lo + hi) / 2)
      if (!delta) continue
      for (const r of group) {
        result.out[r.id] = isLR
          ? { x: r.x, y: r.y + delta }
          : { x: r.x + delta, y: r.y }
      }
    }
  }

  for (const [id, p] of Object.entries(result.out)) pos[id] = p
  return resolveOverlaps(nodes, pos)
}

function edgeLabelText(e) {
  const a = shortPort(e.sourcePort)
  const b = shortPort(e.targetPort)
  const ports = a && b ? `${a} -- ${b}` : (a || b || '')
  if (e.manual) {
    const base = e.autoInferred
      ? (e.transportLabel || '自推')
      : `${e.linkType === 'manual' ? '手工' : '经传输'} · ${e.transportLabel || e.circuitNo || '补充链路'}`
    return ports ? `${base}（${ports}）` : base
  }
  return ports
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
  // 横向布局时标签固定在连线正上方；纵向布局沿用沿法线偏移
  const horizontal = (props.layout || 'LR') !== 'TB'
  edge.setLabels([{
    // 标签随连线切线方向旋转（keepGradient），并偏移离开连线、避免文字压在线上
    position: {
      distance: 0.5,
      offset: horizontal ? { x: 0, y: -11 } : 9,
      options: { keepGradient: true, ensureLegibility: true },
    },
    attrs: {
      // X6 默认标签带白色底框，设为透明避免遮挡连线
      body: {
        fill: 'transparent',
        stroke: 'none',
      },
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
  const horizontal = (props.layout || 'LR') !== 'TB'
  const mode = props.edgeStyle || 'curve'
  const boxOf = (cell) => {
    if (!cell) return null
    const p = cell.position()
    const s = cell.getSize()
    return {
      id: cell.id,
      cx: p.x + s.width / 2, cy: p.y + s.height / 2,
      left: p.x, top: p.y, right: p.x + s.width, bottom: p.y + s.height,
      width: s.width, height: s.height,
    }
  }
  const nodeBoxes = graph.getNodes().map((n) => boxOf(n)).filter(Boolean)
  const byId = new Map(nodeBoxes.map((b) => [b.id, b]))
  const gMinLeft = Math.min(...nodeBoxes.map((b) => b.left))
  const gMaxRight = Math.max(...nodeBoxes.map((b) => b.right))
  const gMinTop = Math.min(...nodeBoxes.map((b) => b.top))
  const gMaxBottom = Math.max(...nodeBoxes.map((b) => b.bottom))

  // 按主轴坐标聚类分层（层间距较大，容差 70px）
  const centers = nodeBoxes.map((b) => (horizontal ? b.cx : b.cy)).sort((x, y) => x - y)
  const layers = []
  for (const v of centers) {
    const last = layers[layers.length - 1]
    if (last && v - last.max <= 70) {
      last.max = v
      last.sum += v
      last.count += 1
      last.avg = last.sum / last.count
    } else {
      layers.push({ min: v, max: v, sum: v, count: 1, avg: v })
    }
  }
  const rankOf = (b) => {
    const v = horizontal ? b.cx : b.cy
    let best = 0
    let bd = Infinity
    layers.forEach((l, i) => {
      const d = Math.abs(v - l.avg)
      if (d < bd) { bd = d; best = i }
    })
    return best
  }
  const rankByNode = new Map(nodeBoxes.map((b) => [b.id, rankOf(b)]))
  const rankBounds = layers.map(() => ({ minTop: Infinity, maxBottom: -Infinity, minLeft: Infinity, maxRight: -Infinity }))
  for (const b of nodeBoxes) {
    const rb = rankBounds[rankByNode.get(b.id)]
    rb.minTop = Math.min(rb.minTop, b.top)
    rb.maxBottom = Math.max(rb.maxBottom, b.bottom)
    rb.minLeft = Math.min(rb.minLeft, b.left)
    rb.maxRight = Math.max(rb.maxRight, b.right)
  }

  const curveSafe = (a, b) => {
    const ignore = new Set([a.id, b.id])
    for (let s = 1; s <= 9; s += 1) {
      const t = 0.12 + (s / 10) * 0.76
      const x = a.cx + (b.cx - a.cx) * t
      const y = a.cy + (b.cy - a.cy) * t
      for (const n of nodeBoxes) {
        if (ignore.has(n.id)) continue
        if (x > n.left - 10 && x < n.right + 10 && y > n.top - 10 && y < n.bottom + 10) return false
      }
    }
    return true
  }

  const plans = []
  edges.forEach((e, idx) => {
    const a = byId.get(e.getSourceCell()?.id)
    const b = byId.get(e.getTargetCell()?.id)
    if (!a || !b) return
    const raw = e.getData()?.raw || {}
    const ra = rankByNode.get(a.id) ?? 0
    const rb = rankByNode.get(b.id) ?? 0
    const dr = rb - ra
    let plan
    if (mode === 'curve') {
      plan = { type: 'curve', ra, rb, a, b, idx }
    } else if (mode === 'auto' && Math.abs(dr) <= 1 && curveSafe(a, b)) {
      // 自动模式：不遮挡设备的相邻/同层链路使用平滑曲线
      plan = { type: 'curve', ra, rb, a, b, idx }
    } else if (ra === rb) {
      plan = { type: 'orth', kind: 'same', ra, rb, a, b, idx }
    } else if (Math.abs(dr) === 1) {
      plan = { type: 'orth', kind: 'adj', ra, rb, a, b, idx }
    } else {
      plan = { type: 'orth', kind: 'skip', ra, rb, a, b, idx }
    }
    // 手工/补充长链路用曲线也需避开中间设备
    if (mode === 'auto' && raw.manual && plan.type === 'orth' && plan.kind === 'adj' && curveSafe(a, b)) {
      plan = { type: 'curve', ra, rb, a, b, idx }
    }
    plans.push({ e, ...plan })
  })

  // 固定连接边并为每条边分配在设备边上的相对位置：多条边按对端方向均匀排布，避免连接点随意
  const endpointGroups = new Map()
  const registerEndpoint = (p, role) => {
    const side = role === 'src' ? p.srcSide : p.tgtSide
    const node = role === 'src' ? p.a : p.b
    const other = role === 'src' ? p.b : p.a
    if (!side || !node) return
    const key = `${node.id}|${side}`
    if (!endpointGroups.has(key)) endpointGroups.set(key, [])
    endpointGroups.get(key).push({ p, role, other })
  }
  for (const p of plans) {
    const sameRank = p.ra === p.rb
    if (p.type === 'curve') {
      if (horizontal) {
        if (sameRank) {
          p.srcSide = p.b.cy >= p.a.cy ? 'bottom' : 'top'
          p.tgtSide = p.b.cy >= p.a.cy ? 'top' : 'bottom'
        } else {
          p.srcSide = p.b.cx >= p.a.cx ? 'right' : 'left'
          p.tgtSide = p.b.cx >= p.a.cx ? 'left' : 'right'
        }
      } else {
        if (sameRank) {
          p.srcSide = p.b.cx >= p.a.cx ? 'right' : 'left'
          p.tgtSide = p.b.cx >= p.a.cx ? 'left' : 'right'
        } else {
          p.srcSide = p.b.cy >= p.a.cy ? 'bottom' : 'top'
          p.tgtSide = p.b.cy >= p.a.cy ? 'top' : 'bottom'
        }
      }
    } else if (p.kind === 'same') {
      p.srcSide = horizontal ? 'left' : 'top'
      p.tgtSide = horizontal ? 'left' : 'top'
    } else {
      const positive = horizontal ? p.b.cx >= p.a.cx : p.b.cy >= p.a.cy
      if (horizontal) {
        p.srcSide = positive ? 'right' : 'left'
        p.tgtSide = positive ? 'left' : 'right'
      } else {
        p.srcSide = positive ? 'bottom' : 'top'
        p.tgtSide = positive ? 'top' : 'bottom'
      }
    }
    registerEndpoint(p, 'src')
    registerEndpoint(p, 'tgt')
  }
  for (const [key, list] of endpointGroups.entries()) {
    const side = key.split('|')[1]
    const alongX = side === 'top' || side === 'bottom'
    list.sort((m, n) => (alongX ? m.other.cx - n.other.cx : m.other.cy - n.other.cy))
    const count = list.length
    list.forEach((item, i) => {
      const frac = count <= 1 ? 0 : -0.32 + (0.64 * i) / (count - 1)
      if (item.role === 'src') item.p.srcFrac = frac
      else item.p.tgtFrac = frac
    })
  }

  // 为同层与相邻层的折线分配独立车道（平行走线，避免挤在一起）
  const groups = new Map()
  for (const p of plans) {
    if (p.type !== 'orth' || p.kind === 'skip') continue
    const key = p.kind === 'same' ? `same|${p.ra}` : `adj|${Math.min(p.ra, p.rb)}|${Math.max(p.ra, p.rb)}`
    if (!groups.has(key)) groups.set(key, [])
    groups.get(key).push(p)
  }
  for (const [key, list] of groups.entries()) {
    if (key.startsWith('same|')) {
      const r = list[0].ra
      list.sort((x, y) => (horizontal ? x.a.cy - y.a.cy : x.a.cx - y.a.cx))
      let low
      let high
      if (horizontal) {
        const prevRight = r > 0 ? rankBounds[r - 1].maxRight : rankBounds[r].minLeft - 130
        low = prevRight + 16
        high = rankBounds[r].minLeft - 22
      } else {
        const prevBottom = r > 0 ? rankBounds[r - 1].maxBottom : rankBounds[r].minTop - 130
        low = prevBottom + 16
        high = rankBounds[r].minTop - 22
      }
      const span = Math.max(8, high - low)
      const step = span / Math.max(1, list.length)
      list.forEach((p, i) => {
        p.lane = high - i * step
      })
    } else {
      const [, ra, rb] = key.split('|').map(Number)
      const down = rb > ra
      list.sort((x, y) => (horizontal ? x.a.cy - y.a.cy : x.a.cx - y.a.cx))
      let low
      let high
      if (horizontal) {
        const gapStart = down ? rankBounds[ra].maxRight : rankBounds[rb].maxRight
        const gapEnd = down ? rankBounds[rb].minLeft : rankBounds[ra].minLeft
        low = gapStart + 14
        high = gapEnd - 14
      } else {
        const gapStart = down ? rankBounds[ra].maxBottom : rankBounds[rb].maxBottom
        const gapEnd = down ? rankBounds[rb].minTop : rankBounds[ra].minTop
        low = gapStart + 14
        high = gapEnd - 14
      }
      const span = Math.max(8, high - low)
      const count = list.length
      list.forEach((p, i) => {
        const ratio = count === 1 ? 0.5 : i / (count - 1)
        p.lane = low + ratio * span
      })
    }
  }

  const anchorObj = (side, frac) => {
    const val = `${Math.round((frac || 0) * 100)}%`
    return side === 'top' || side === 'bottom'
      ? { name: side, args: { dx: val } }
      : { name: side, args: { dy: val } }
  }
  const anchorPoint = (box, side, frac) => {
    const f = frac || 0
    if (side === 'top') return { x: box.cx + f * box.width, y: box.top }
    if (side === 'bottom') return { x: box.cx + f * box.width, y: box.bottom }
    if (side === 'left') return { x: box.left, y: box.cy + f * box.height }
    return { x: box.right, y: box.cy + f * box.height }
  }
  const setAnchors = (e, p) => {
    e.setSource({ cell: p.a.id, anchor: anchorObj(p.srcSide, p.srcFrac) })
    e.setTarget({ cell: p.b.id, anchor: anchorObj(p.tgtSide, p.tgtFrac) })
  }

  for (const p of plans) {
    const { e, a, b, idx } = p
    setAnchors(e, p)
    const sa = anchorPoint(a, p.srcSide, p.srcFrac)
    const ta = anchorPoint(b, p.tgtSide, p.tgtFrac)
    if (p.type === 'curve') {
      // 纯曲线方向由出入边决定：上下边出入走垂直 S 曲线，左右边出入走水平 S 曲线
      const curveDir = (p.srcSide === 'left' || p.srcSide === 'right') ? 'H' : 'V'
      e.setRouter({ name: 'normal' })
      e.setConnector({ name: 'smooth', args: { direction: curveDir } })
      e.setVertices([])
      continue
    }
    let vertices = []
    if (p.kind === 'skip') {
      if (horizontal) {
        const right = p.rb > p.ra
        const outX = right ? rankBounds[p.ra].maxRight + 26 : rankBounds[p.ra].minLeft - 26
        const inX = right ? rankBounds[p.rb].minLeft - 26 : rankBounds[p.rb].maxRight + 26
        const useTop = (a.cy + b.cy) / 2 < (gMinTop + gMaxBottom) / 2
        const stagger = 22 + (idx % 6) * 14
        const gy = useTop ? gMinTop - stagger : gMaxBottom + stagger
        vertices = [
          { x: Math.round(outX), y: Math.round(sa.y) },
          { x: Math.round(outX), y: Math.round(gy) },
          { x: Math.round(inX), y: Math.round(gy) },
          { x: Math.round(inX), y: Math.round(ta.y) },
        ]
      } else {
        const down = p.rb > p.ra
        const outY = down ? rankBounds[p.ra].maxBottom + 26 : rankBounds[p.ra].minTop - 26
        const inY = down ? rankBounds[p.rb].minTop - 26 : rankBounds[p.rb].maxBottom + 26
        const useLeft = (a.cx + b.cx) / 2 < (gMinLeft + gMaxRight) / 2
        const stagger = 22 + (idx % 6) * 14
        const gx = useLeft ? gMinLeft - stagger : gMaxRight + stagger
        vertices = [
          { x: Math.round(sa.x), y: Math.round(outY) },
          { x: Math.round(gx), y: Math.round(outY) },
          { x: Math.round(gx), y: Math.round(inY) },
          { x: Math.round(ta.x), y: Math.round(inY) },
        ]
      }
    } else if (p.kind === 'same') {
      const lane = p.lane != null ? p.lane : (horizontal ? rankBounds[p.ra].minLeft - 24 : rankBounds[p.ra].minTop - 24)
      if (horizontal) {
        vertices = [
          { x: Math.round(lane), y: Math.round(sa.y) },
          { x: Math.round(lane), y: Math.round(ta.y) },
        ]
      } else {
        vertices = [
          { x: Math.round(sa.x), y: Math.round(lane) },
          { x: Math.round(ta.x), y: Math.round(lane) },
        ]
      }
    } else {
      // 相邻层：在两层之间的空白通道走折线
      const lane = p.lane
      const down = p.rb > p.ra
      if (horizontal) {
        if (lane != null) {
          vertices = [
            { x: Math.round(lane), y: Math.round(sa.y) },
            { x: Math.round(lane), y: Math.round(ta.y) },
          ]
        } else {
          const laneX = down ? (a.right + b.left) / 2 : (b.right + a.left) / 2
          vertices = [
            { x: Math.round(laneX), y: Math.round(sa.y) },
            { x: Math.round(laneX), y: Math.round(ta.y) },
          ]
        }
      } else {
        if (lane != null) {
          vertices = [
            { x: Math.round(sa.x), y: Math.round(lane) },
            { x: Math.round(ta.x), y: Math.round(lane) },
          ]
        } else {
          const laneY = down ? (a.bottom + b.top) / 2 : (b.bottom + a.top) / 2
          vertices = [
            { x: Math.round(sa.x), y: Math.round(laneY) },
            { x: Math.round(ta.x), y: Math.round(laneY) },
          ]
        }
      }
    }
    e.setRouter({ name: 'normal' })
    e.setConnector({ name: 'rounded', args: { radius: 10 } })
    e.setVertices(vertices)
  }
}

function disposeGraph() {
  clearInitTimer()
  renderToken += 1
  if (resizeObserver) {
    resizeObserver.disconnect()
    resizeObserver = null
  }
  lastCanvasSize = { w: 0, h: 0 }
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
  const canvasEl = canvasRef.value
  if (!canvasEl || canvasEl.clientWidth < 2 || canvasEl.clientHeight < 2) {
    scheduleInitGraph()
    return
  }
  const token = ++renderToken
  lastCanvasSize = { w: canvasEl.clientWidth, h: canvasEl.clientHeight }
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
    // 空白处左键/中键拖动平移画布；框选设备使用 Shift+左键拖动
    panning: { enabled: true, modifiers: null, eventTypes: ['leftMouseDown', 'mouseWheelDown'] },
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
  graph.use(new Selection({
    enabled: true,
    rubberband: true,
    modifiers: 'shift',
    multiple: true,
    movable: true,
    showNodeSelectionBox: false,
    rubberEdge: false,
    eventTypes: ['leftMouseDown'],
  }))

  const computedPos = computePositions(allNodes, edges, props.layout || 'LR')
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
          nameText: { text: nodeNameText(n) },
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
    hideRadial()
    selectedNodeId = node.id
    selectedEdgeId = ''
    applyVisualState()
    emit('select-node', node.getData()?.raw || null)
  })
  graph.on('node:contextmenu', ({ node, e }) => {
    e?.preventDefault?.()
    selectedNodeId = node.id
    selectedEdgeId = ''
    applyVisualState()
    emit('select-node', node.getData()?.raw || null)
    showDeviceRadial(node, e)
  })
  graph.on('blank:contextmenu', ({ e }) => {
    e?.preventDefault?.()
    hideRadial()
  })
  graph.on('blank:mousedown', () => hideRadial())
  graph.on('scale', () => hideRadial())
  graph.on('translate', () => hideRadial())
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
  setupResizeObserver()
  requestAnimationFrame(() => {
    if (token !== renderToken || !graph) return
    const el = canvasRef.value
    if (!el) return
    if (el.clientWidth < 2 || el.clientHeight < 2) {
      scheduleInitGraph()
      return
    }
    graph.resize(el.clientWidth, el.clientHeight)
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
    n.attr('body/stroke', isSel ? '#2563eb' : isSearch ? '#f59e0b' : isHl ? nodeColor.get(n.id)
      : raw.isRoot ? '#2563eb' : nodeBaseStroke(raw))
    n.attr('body/strokeWidth', isSel || isSearch || isHl ? 4 : raw.isRoot ? 3.2 : (raw.managed ? 2 : 1.5))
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
  const pos = computePositions(rawNodes, rawEdges, name || props.layout || 'LR')
  graph.batchUpdate(() => {
    for (const n of nodes) {
      const p = pos[n.id]
      if (p) n.position(p.x, p.y)
    }
  })
  applyVisualState()
  requestAnimationFrame(() => {
    classifyEdgeRoutes()
    fit()
  })
}

function fit() {
  if (!graph) return
  graph.zoomToFit({ padding: 8, maxScale: 1.15 })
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
  if (!graph) return
  const el = canvasRef.value
  if (el && el.clientWidth >= 2 && el.clientHeight >= 2) {
    graph.resize(el.clientWidth, el.clientHeight)
  }
}

onMounted(() => {
  window.addEventListener('resize', onWindowResize)
  document.addEventListener('pointerdown', onDocumentPointerDown, true)
  document.addEventListener('keydown', onRadialKeydown)
  scheduleInitGraph()
})

onActivated(() => {
  // 若组件被缓存后返回，主动校正尺寸并重绘
  nextTick(() => {
    const el = canvasRef.value
    if (!graph) {
      scheduleInitGraph()
      return
    }
    if (el && el.clientWidth >= 2 && el.clientHeight >= 2) {
      graph.resize(el.clientWidth, el.clientHeight)
      requestAnimationFrame(() => { if (graph) fit() })
    }
  })
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', onWindowResize)
  document.removeEventListener('pointerdown', onDocumentPointerDown, true)
  document.removeEventListener('keydown', onRadialKeydown)
  document.removeEventListener('fullscreenchange', onFullscreenChange)
  if (document.fullscreenElement) document.exitFullscreen?.().catch(() => {})
  hideRadial()
  disposeGraph()
})

watch(
  () => [props.graph, props.showUnmanaged, props.groupByFloor, props.showEdgeLabels, props.showMinimap, (props.showIds || []).join('|')],
  () => scheduleInitGraph(),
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
/* 画布全屏：铺满整个视口（浏览器不支持原生全屏时也可用） */
.dt-wrap.dt-fs {
  position: fixed;
  inset: 0;
  z-index: 2100;
  border-radius: 0;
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
/* 多选（框选）选中态与框选矩形 */
.dt-wrap :deep(.x6-node.x6-node-selected) {
  filter: drop-shadow(0 0 5px rgba(37, 99, 235, 0.75));
}
.dt-wrap :deep(.x6-node.x6-node-selected rect) {
  stroke: #2563eb;
  stroke-width: 2.6px;
}
.dt-wrap :deep(.x6-widget-selection-rubberband) {
  opacity: 0.9;
  background-color: rgba(37, 99, 235, 0.12);
  border: 1px dashed #2563eb;
}
</style>
