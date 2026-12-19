<template>
  <div ref="container" class="cy-container"></div>
</template>

<script setup>
import { onMounted, onBeforeUnmount, watch, ref, nextTick } from 'vue'
import cytoscape from 'cytoscape'
import dagre from 'cytoscape-dagre'
import cytoscapeSvg from 'cytoscape-svg'
import { ROLE_LABELS, shortPort } from '../api'

let extRegistered = false
function registerExtensions() {
  if (extRegistered) return
  try { cytoscape.use(dagre) } catch { /* ignore */ }
  try { cytoscape.use(cytoscapeSvg) } catch { /* ignore */ }
  extRegistered = true
}

const props = defineProps({
  graph: { type: Object, default: () => ({ nodes: [], edges: [] }) },
  highlights: { type: Object, default: null },
  focus: { type: Boolean, default: false },
  layout: { type: String, default: 'TB' },
  search: { type: String, default: '' },
  showUnmanaged: { type: Boolean, default: false },
  // 强制显示的节点 id（即使未纳管），用于路径追踪等场景展示未纳管/合成节点
  showIds: { type: Array, default: () => [] },
  showEdgeLabels: { type: Boolean, default: true },
  // 已保存的节点坐标 {nodeId: {x, y}}
  positions: { type: Object, default: () => ({}) },
  // 按主机名中的楼层（如 SW-5F-xxx）自动聚类分组
  groupByFloor: { type: Boolean, default: false },
  // 高亮链路流动动画（路径追踪/终端定位）
  flow: { type: Boolean, default: false },
})
const emit = defineEmits(['select-node', 'select-edge', 'ready'])

const container = ref(null)
let cy = null

const STYLE = [
  {
    selector: 'node',
    style: {
      'shape': 'round-rectangle',
      'width': 132,
      'height': 48,
      'label': 'data(label)',
      'font-size': 11,
      'text-wrap': 'wrap',
      'text-max-width': 118,
      'text-valign': 'center',
      'text-halign': 'center',
      'line-height': 1.25,
      'background-color': '#adb5bd',
      'border-width': 2,
      'border-color': '#495057',
      'color': '#111827',
      'background-opacity': 1,
      'padding': '8px',
    },
  },
  { selector: 'node.role-core', style: { 'background-color': '#ff6b6b', 'border-color': '#c92a2a', 'color': '#ffffff', 'border-width': 3 } },
  { selector: 'node.role-router', style: { 'background-color': '#ffd43b', 'border-color': '#f08c00', 'color': '#111827', 'border-width': 3, 'shape': 'hexagon', 'width': 150, 'height': 60 } },
  { selector: 'node.role-firewall', style: { 'background-color': '#ff8787', 'border-color': '#c92a2a', 'color': '#ffffff', 'border-width': 3, 'shape': 'diamond', 'width': 150, 'height': 70 } },
  { selector: 'node.role-aggregation', style: { 'background-color': '#4dabf7', 'border-color': '#1971c2', 'color': '#ffffff', 'border-width': 3 } },
  { selector: 'node.role-server', style: { 'background-color': '#69db7c', 'border-color': '#2f9e44', 'color': '#111827' } },
  { selector: 'node.role-access', style: { 'background-color': '#adb5bd', 'border-color': '#495057', 'color': '#111827' } },
  { selector: 'node.role-unknown', style: { 'background-color': '#dee2e6', 'border-color': '#868e96', 'color': '#111827' } },
  { selector: 'node.role-terminal', style: { 'background-color': '#0ea5e9', 'border-color': '#0369a1', 'color': '#ffffff', 'border-width': 3, 'width': 140, 'height': 50 } },
  { selector: 'node.unmanaged', style: { 'shape': 'rectangle', 'background-color': '#ffffff', 'border-style': 'dashed', 'border-color': '#868e96', 'color': '#374151', 'width': 126, 'height': 42 } },
  { selector: 'node.search-hit', style: { 'border-color': '#f59e0b', 'border-width': 5, 'border-style': 'solid' } },
  {
    selector: 'edge',
    style: {
      'width': 2,
      'line-color': '#94a3b8',
      'target-arrow-color': '#94a3b8',
      'target-arrow-shape': 'triangle',
      'curve-style': 'bezier',
      'label': 'data(label)',
      'font-size': 9,
      'color': '#475569',
      'text-background-color': '#ffffff',
      'text-background-opacity': 0.88,
      'text-background-padding': '2px',
      'text-rotation': 'autorotate',
      'text-margin-y': -4,
      'control-point-step-size': 55,
      'arrow-scale': 0.75,
    },
  },
  { selector: 'edge.mutual', style: { 'line-color': '#60a5fa', 'target-arrow-color': '#60a5fa' } },
  { selector: 'edge.aggregated', style: { 'width': 3 } },
  { selector: 'edge.unmanaged-edge', style: { 'line-style': 'dashed', 'line-color': '#cbd5e1' } },
  { selector: 'edge.hl', style: { 'line-color': '#16a34a', 'target-arrow-color': '#16a34a', 'width': 4, 'color': '#166534', 'label': 'data(label)' } },
  { selector: 'edge.flow', style: { 'line-style': 'dashed', 'line-dash-pattern': [10, 6], 'width': 5 } },
  { selector: 'node.hl', style: { 'border-width': 5, 'border-style': 'solid', 'border-color': '#16a34a' } },
  { selector: 'node.group-box', style: {
      'shape': 'round-rectangle', 'background-color': '#f8fafc', 'background-opacity': 0.65,
      'border-color': '#cbd5e1', 'border-style': 'dashed', 'border-width': 1.5,
      'padding': '26px', 'label': 'data(label)', 'font-size': 12, 'color': '#64748b',
      'text-valign': 'top', 'text-halign': 'center', 'text-margin-y': -5,
    } },
  { selector: '.dim', style: { 'opacity': 0.12 } },
  { selector: 'edge.hide-label', style: { 'label': '' } },
]

function nodeLabel(n) {
  const role = ROLE_LABELS[n.role] || n.role || ''
  const sub = n.ip || role
  return n.managed ? `${n.label}\n${sub}` : `${n.label}\n${sub || '未纳管'}`
}

function edgeLabel(e) {
  const a = shortPort(e.sourcePort)
  const b = shortPort(e.targetPort)
  if (a && b) return `${a} -- ${b}`
  return a || b || ''
}

function floorOf(n) {
  const label = String(n.label || n.id || '')
  const m = label.match(/(?:^|[-_\s])(\d{1,2})F(?:[-_\s]|$)/i) || label.match(/(\d{1,2})楼/)
  return m ? `${parseInt(m[1], 10)}F` : '其他'
}

function buildElements() {
  const { nodes = [], edges = [] } = props.graph || {}
  const forcedIds = new Set(props.showIds || [])
  const visibleNodes = props.showUnmanaged ? nodes : nodes.filter((n) => n.managed || forcedIds.has(n.id))
  const ids = new Set(visibleNodes.map((n) => n.id))
  const elements = []
  const groupParent = {}
  if (props.groupByFloor) {
    const groups = new Map()
    for (const n of visibleNodes) {
      const g = floorOf(n)
      if (!groups.has(g)) groups.set(g, [])
      groups.get(g).push(n.id)
    }
    for (const [g, members] of groups.entries()) {
      if (!members.length) continue
      const pid = `__group__${g}`
      if (members.length >= 1) {
        elements.push({
          data: { id: pid, label: `${g} 区域（${members.length}）`, isGroup: true },
          classes: 'group-box',
        })
        for (const m of members) groupParent[m] = pid
      }
    }
  }
  for (const n of visibleNodes) {
    const classes = [`role-${n.role || 'unknown'}`]
    if (!n.managed) classes.push('unmanaged')
    const data = {
      id: n.id, label: nodeLabel(n), ip: n.ip || '', role: n.role || 'unknown',
      managed: n.managed, degree: n.degree || 0, raw: n,
    }
    if (groupParent[n.id]) data.parent = groupParent[n.id]
    elements.push({
      data,
      classes: classes.join(' '),
    })
  }
  for (const e of edges) {
    if (!ids.has(e.source) || !ids.has(e.target)) continue
    const classes = []
    if (e.mutual) classes.push('mutual')
    if (e.aggregated) classes.push('aggregated')
    if (!props.showEdgeLabels) classes.push('hide-label')
    const src = nodes.find((n) => n.id === e.source)
    const dst = nodes.find((n) => n.id === e.target)
    if ((src && !src.managed) || (dst && !dst.managed)) classes.push('unmanaged-edge')
    elements.push({
      data: {
        id: e.id, source: e.source, target: e.target, label: edgeLabel(e),
        mutual: e.mutual, aggregated: e.aggregated,
        parallelIndex: e.parallelIndex || 1, parallelCount: e.parallelCount || 1, raw: e,
      },
      classes: classes.join(' '),
    })
  }
  return elements
}

function layoutOptions(name) {
  const base = { fit: true, padding: 36, animate: false }
  if (name === 'TB' || name === 'LR') {
    return { name: 'dagre', rankDir: name, nodeSep: 42, rankSep: 105, edgeSep: 8, ...base }
  }
  if (name === 'circle') return { name: 'circle', ...base }
  if (name === 'grid') return { name: 'grid', ...base }
  if (name === 'concentric') {
    return {
      name: 'concentric', ...base, concentric: (node) => node.degree(),
      levelWidth: () => 3, minNodeSpacing: 60,
    }
  }
  return { name: 'cose', ...base, nodeOverlap: 20, idealEdgeLength: 130, animate: false }
}

function runLayout(name = props.layout) {
  if (!cy) return
  cy.layout(layoutOptions(name)).run()
}

function applySavedPositions() {
  if (!cy) return
  if (props.groupByFloor) return
  const pos = props.positions || {}
  const keys = Object.keys(pos)
  if (!keys.length) return
  cy.nodes().forEach((n) => {
    const p = pos[n.id()]
    if (p && typeof p.x === 'number' && typeof p.y === 'number') n.position({ x: p.x, y: p.y })
  })
  cy.fit(undefined, 36)
}

function initCy() {
  if (!container.value) return
  registerExtensions()
  if (cy) {
    cy.destroy()
    cy = null
  }
  cy = cytoscape({
    container: container.value,
    elements: buildElements(),
    style: STYLE,
    wheelSensitivity: 0.25,
    minZoom: 0.15,
    maxZoom: 4,
    boxSelectionEnabled: false,
  })
  cy.on('tap', 'node', (evt) => {
    const raw = evt.target.data('raw')
    if (raw) emit('select-node', raw)
  })
  cy.on('tap', 'edge', (evt) => emit('select-edge', evt.target.data('raw')))
  cy.on('tap', (evt) => {
    if (evt.target === cy) {
      emit('select-node', null)
      emit('select-edge', null)
    }
  })
  const hasSaved = !props.groupByFloor && Object.keys(props.positions || {}).length > 0
  if (hasSaved) {
    cy.layout(layoutOptions(props.layout)).run()
    applySavedPositions()
  } else {
    runLayout(props.layout)
  }
  applyHighlights()
  emit('ready', cy)
}

function nodeMatches(n, item) {
  const vals = [item.id, item.name, item.label, item.ip].filter(Boolean).map((v) => String(v).toLowerCase())
  const nodeVals = [n.data('id'), n.data('raw')?.label, n.data('raw')?.ip].filter(Boolean).map((v) => String(v).toLowerCase())
  return vals.some((v) => nodeVals.includes(v))
}

function applyHighlights() {
  if (!cy) return
  cy.elements().removeClass('hl dim flow')
  cy.nodes().removeStyle()
  cy.edges().removeStyle()
  const hl = props.highlights
  if (!hl) return
  const hlNodes = []
  for (const item of hl.nodes || []) {
    const it = typeof item === 'string' ? { name: item } : item
    cy.nodes().forEach((n) => {
      if (nodeMatches(n, it)) hlNodes.push({ node: n, item: it })
    })
  }
  for (const { node, item } of hlNodes) {
    node.addClass('hl')
    if (item.color) {
      node.style({ 'border-color': item.color, 'border-width': 5 })
    }
  }
  const hlNodeIds = new Set(hlNodes.map((x) => x.node.id()))
  const hlEdgeIds = new Set()
  const rejectedEdgeIds = new Set()
  const normPort = (p) => shortPort(String(p || '')).replace(/\s+/g, '').toLowerCase()
  for (const item of hl.links || []) {
    const srcTargets = [item.src].filter(Boolean).map((v) => String(v).toLowerCase())
    const dstTargets = [item.dst].filter(Boolean).map((v) => String(v).toLowerCase())
    const itemSP = normPort(item.srcPort)
    const itemDP = normPort(item.dstPort)
    const candidates = []
    cy.edges().forEach((e) => {
      const s = e.source()
      const t = e.target()
      const sVals = [s.id(), s.data('raw')?.label, s.data('raw')?.ip].filter(Boolean).map((v) => String(v).toLowerCase())
      const tVals = [t.id(), t.data('raw')?.label, t.data('raw')?.ip].filter(Boolean).map((v) => String(v).toLowerCase())
      const forward = srcTargets.some((v) => sVals.includes(v)) && dstTargets.some((v) => tVals.includes(v))
      const backward = item.bidirectional && srcTargets.some((v) => tVals.includes(v)) && dstTargets.some((v) => sVals.includes(v))
      if (!(forward || backward)) return
      // 若给出了端口，则优先匹配对应端口的具体链路，避免并行链路全部被高亮
      const raw = e.data('raw') || {}
      const eSP = normPort(raw.sourcePort)
      const eDP = normPort(raw.targetPort)
      const fwdPorts = (!itemSP || itemSP === eSP) && (!itemDP || itemDP === eDP)
      const revPorts = item.bidirectional && (!itemSP || itemSP === eDP) && (!itemDP || itemDP === eSP)
      const portMatch = (!itemSP && !itemDP) || fwdPorts || revPorts
      candidates.push({ edge: e, portMatch })
    })
    const strict = candidates.filter((c) => c.portMatch)
    const chosen = strict.length ? strict : candidates
    if (strict.length && strict.length < candidates.length) {
      for (const c of candidates) {
        if (!c.portMatch) rejectedEdgeIds.add(c.edge.id())
      }
    }
    for (const { edge: e } of chosen) {
      e.addClass('hl')
      if (item.color) e.style({ 'line-color': item.color, 'target-arrow-color': item.color })
      hlEdgeIds.add(e.id())
    }
  }
  if (props.focus) {
    cy.nodes().forEach((n) => {
      if (n.hasClass('group-box')) return
      if (!hlNodeIds.has(n.id())) n.addClass('dim')
      else n.removeClass('dim')
    })
    cy.edges().forEach((e) => {
      const bothHl = hlNodeIds.has(e.source().id()) && hlNodeIds.has(e.target().id())
      if (rejectedEdgeIds.has(e.id()) || (!hlEdgeIds.has(e.id()) && !bothHl)) e.addClass('dim')
      else e.removeClass('dim')
    })
  }
  if (props.flow) cy.edges('.hl').addClass('flow')
}

function hasHl() {
  return Boolean(cy && cy.edges('.hl').length)
}

function applySearch() {
  if (!cy) return
  cy.nodes().removeClass('search-hit')
  const text = (props.search || '').trim().toLowerCase()
  if (!text) return
  const matched = cy.nodes().filter((n) => {
    const raw = n.data('raw') || {}
    return String(raw.label || '').toLowerCase().includes(text)
      || String(raw.ip || '').toLowerCase().includes(text)
      || String(raw.model || '').toLowerCase().includes(text)
  })
  matched.addClass('search-hit')
  if (matched.length) {
    const first = matched.first()
    cy.animate({ center: { eles: first }, zoom: Math.max(cy.zoom(), 1.0) }, { duration: 250 })
  }
}

function getCy() {
  return cy
}

function getPositions() {
  const out = {}
  if (!cy) return out
  cy.nodes().forEach((n) => {
    if (n.hasClass('group-box')) return
    const p = n.position()
    out[n.id()] = { x: Math.round(p.x * 10) / 10, y: Math.round(p.y * 10) / 10 }
  })
  return out
}

function fit() {
  if (cy) cy.fit(undefined, 36)
}

function exportPngDataUrl(scale = 2) {
  if (!cy) return ''
  return cy.png({ full: true, scale, bg: '#ffffff', maxWidth: 8000, maxHeight: 8000 })
}

function exportSvgString() {
  if (!cy) return ''
  return cy.svg({ full: true, scale: 1 })
}

defineExpose({ getCy, fit, runLayout, getPositions, exportPngDataUrl, exportSvgString })

let resizeTimer = null
function onWindowResize() {
  if (resizeTimer) clearTimeout(resizeTimer)
  resizeTimer = setTimeout(() => {
    if (!cy) return
    cy.resize()
    cy.fit(undefined, 36)
  }, 150)
}

onMounted(() => {
  window.addEventListener('resize', onWindowResize)
  nextTick(() => initCy())
})

let flowTimer = null
let dashOffset = 0

function ensureFlowTimer() {
  if (flowTimer) return
  flowTimer = setInterval(() => {
    if (!cy || !props.flow) return
    const edges = cy.edges('.hl')
    if (!edges.length) return
    dashOffset = (dashOffset + 1) % 16
    edges.style('line-dash-offset', dashOffset)
  }, 70)
}

onBeforeUnmount(() => {
  window.removeEventListener('resize', onWindowResize)
  if (resizeTimer) clearTimeout(resizeTimer)
  if (flowTimer) {
    clearInterval(flowTimer)
    flowTimer = null
  }
  if (cy) {
    cy.destroy()
    cy = null
  }
})

watch(
  () => [
    props.graph, props.showUnmanaged, (props.showIds || []).join('|'),
    props.groupByFloor, Object.keys(props.positions || {}).length,
  ],
  () => {
    initCy()
  },
  { deep: false },
)

watch(
  () => props.flow,
  (val) => {
    if (!cy) return
    if (val) {
      cy.edges('.hl').addClass('flow')
      ensureFlowTimer()
    } else {
      cy.edges().removeClass('flow').style('line-dash-offset', 0)
    }
  },
)

watch(
  () => [props.highlights, props.focus],
  () => {
    applyHighlights()
    if (props.highlights) runLayout(props.layout)
  },
  { deep: true },
)

watch(
  () => props.layout,
  (val) => runLayout(val),
)

watch(
  () => props.showEdgeLabels,
  (val) => {
    if (!cy) return
    if (val) cy.edges().removeClass('hide-label')
    else cy.edges().addClass('hide-label')
  },
)

watch(
  () => props.search,
  () => applySearch(),
)
</script>

<style scoped>
.cy-container {
  width: 100%;
  height: 100%;
  min-height: 300px;
  background: #fbfcfe;
  border-radius: 8px;
  border: 1px solid #e5e7eb;
}
</style>
