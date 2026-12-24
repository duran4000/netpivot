<template>
  <div class="cy-container">
    <div ref="container" class="cy-canvas"></div>
    <div v-if="showMinimap" class="cy-minimap" title="缩略图：点击或拖动快速定位">
      <canvas ref="miniCanvas" class="cy-minimap-canvas" @mousedown.prevent="onMiniPointerDown"></canvas>
    </div>
  </div>
</template>

<script setup>
import { onMounted, onBeforeUnmount, watch, ref, nextTick } from 'vue'
import cytoscape from 'cytoscape'
import dagre from 'cytoscape-dagre'
import cytoscapeSvg from 'cytoscape-svg'
import { ROLE_LABELS, ROLE_COLORS, shortPort } from '../api'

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
  // 右下角缩略图（点击/拖动定位）
  showMinimap: { type: Boolean, default: false },
})
const emit = defineEmits(['select-node', 'select-edge', 'ready'])

const container = ref(null)
const miniCanvas = ref(null)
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
  { selector: 'node.root', style: { 'border-width': 4, 'border-color': '#2563eb' } },
  { selector: 'node.has-attached', style: { 'width': 178, 'text-max-width': 164 } },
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
      'text-background-opacity': 0,
      'text-background-padding': '2px',
      'text-rotation': 'autorotate',
      'text-margin-y': -4,
      'control-point-step-size': 55,
      'arrow-scale': 0.75,
    },
  },
  { selector: 'edge.mutual', style: { 'line-color': '#60a5fa', 'target-arrow-color': '#60a5fa' } },
  {
    selector: 'edge.transit',
    style: {
      'line-color': '#8b5cf6', 'target-arrow-color': '#8b5cf6', 'line-style': 'dashed',
      'line-dash-pattern': [8, 5], 'width': 2.6, 'color': '#6d28d9',
    },
  },
  {
    selector: 'edge.manual-link',
    style: {
      'line-color': '#0ea5e9', 'target-arrow-color': '#0ea5e9', 'line-style': 'dashed',
      'line-dash-pattern': [4, 4], 'width': 2.6, 'color': '#0369a1',
    },
  },
  { selector: 'edge.aggregated', style: { 'width': 3 } },
  { selector: 'edge.unmanaged-edge', style: { 'line-style': 'dashed', 'line-color': '#cbd5e1' } },
  { selector: 'edge.hl', style: {
      'line-color': '#16a34a', 'target-arrow-color': '#16a34a', 'width': 4, 'color': '#166534',
      'label': 'data(label)', 'font-size': 11, 'font-weight': 'bold',
      'text-background-color': '#ffffff', 'text-background-opacity': 0, 'text-background-padding': '3px',
      'z-index': 20,
    } },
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
  // 主 IP 后附带附属 IP（不单独成节点）
  const ips = [n.ip, ...(n.attachedIps || [])].filter(Boolean)
  const sub = ips.length ? ips.join(' / ') : role
  const name = `${n.isRoot ? '★ ' : ''}${n.label || n.ip || n.id || ''}`
  return n.managed ? `${name}\n${sub}` : `${name}\n${sub || '未纳管'}`
}

function edgeLabel(e) {
  const a = shortPort(e.sourcePort)
  const b = shortPort(e.targetPort)
  const ports = a && b ? `${a} -- ${b}` : (a || b || '')
  if (e.manual) {
    const base = e.autoInferred
      ? (e.transportLabel || '自推')
      : `${e.linkType === 'manual' || e.kind === 'manual' ? '手工' : '经传输'} · ${e.transportLabel || e.circuitNo || '补充链路'}`
    return ports ? `${base}（${ports}）` : base
  }
  return ports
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
    if (n.isRoot) classes.push('root')
    if (n.attachedIps && n.attachedIps.length) classes.push('has-attached')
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
    if (e.manual) classes.push(e.linkType === 'manual' || e.kind === 'manual' ? 'manual-link' : 'transit')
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

// ---------- 层次化自动布局（树形紧凑排布，减少连线交叉与重叠） ----------
const ROLE_RANK = { core: 5, router: 4, firewall: 4, aggregation: 3, server: 2, access: 1, terminal: 0, unknown: 0 }

function nodeBoxSize(n) {
  const raw = n.data('raw') || {}
  const role = String(raw.role || n.data('role') || '').toLowerCase()
  if (n.hasClass('unmanaged')) return { w: 126, h: 42 }
  if (raw.attachedIps && raw.attachedIps.length) {
    if (role === 'router') return { w: 178, h: 60 }
    if (role === 'firewall') return { w: 178, h: 70 }
    return { w: 178, h: 48 }
  }
  if (role === 'router') return { w: 150, h: 60 }
  if (role === 'firewall') return { w: 150, h: 70 }
  if (role === 'terminal') return { w: 140, h: 50 }
  return { w: 132, h: 48 }
}

function computeTidyLayout(nodes, edges, rootHint = null) {
  const nodeMap = new Map(nodes.map((n) => [n.id(), n]))
  const adj = new Map()
  for (const id of nodeMap.keys()) adj.set(id, new Set())
  for (const e of edges) {
    const s = e.source().id()
    const t = e.target().id()
    if (s === t || !nodeMap.has(s) || !nodeMap.has(t)) continue
    adj.get(s).add(t)
    adj.get(t).add(s)
  }
  // 连通分量
  const seen = new Set()
  const comps = []
  for (const id of nodeMap.keys()) {
    if (seen.has(id)) continue
    const comp = []
    const queue = [id]
    seen.add(id)
    while (queue.length) {
      const cur = queue.shift()
      comp.push(cur)
      for (const nb of adj.get(cur)) {
        if (!seen.has(nb)) {
          seen.add(nb)
          queue.push(nb)
        }
      }
    }
    comps.push(comp)
  }

  const COMP_GAP = 70
  const MAX_ROW_W = 1500
  const sizeOf = (id) => nodeBoxSize(nodeMap.get(id))
  const compLayouts = []

  for (const comp of comps) {
    if (comp.length === 1) {
      compLayouts.push({ positions: new Map([[comp[0], { x: 0, y: 0 }]]), w: sizeOf(comp[0]).w, h: sizeOf(comp[0]).h })
      continue
    }
    // 选根：网络配置的根设备优先；否则已纳管、高层级角色（core/aggregation），其次度数
    let root = null
    if (rootHint && (rootHint.id || rootHint.ip)) {
      root = comp.find((id) => {
        const raw = nodeMap.get(id).data('raw') || {}
        return (rootHint.id && rootHint.id === id) || (rootHint.ip && raw.ip === rootHint.ip)
      }) || null
    }
    if (!root) {
      root = comp[0]
      let best = -Infinity
      for (const id of comp) {
        const n = nodeMap.get(id)
        const raw = n.data('raw') || {}
        const role = String(raw.role || n.data('role') || '').toLowerCase()
        const score = (n.hasClass('unmanaged') ? 0 : 10000) + (ROLE_RANK[role] ?? 0) * 1000 + adj.get(id).size * 10
        if (score > best) {
          best = score
          root = id
        }
      }
    }
    // BFS 生成树（按角色/名称排序，保证确定性）
    const parent = new Map([[root, null]])
    const children = new Map()
    const bfs = [root]
    while (bfs.length) {
      const cur = bfs.shift()
      const kids = []
      const nbs = [...adj.get(cur)].filter((x) => !parent.has(x))
      nbs.sort((a, b) => {
        const ra = ROLE_RANK[(nodeMap.get(a).data('raw')?.role || '')] ?? 0
        const rb = ROLE_RANK[(nodeMap.get(b).data('raw')?.role || '')] ?? 0
        if (ra !== rb) return rb - ra
        const la = String(nodeMap.get(a).data('raw')?.label || a)
        const lb = String(nodeMap.get(b).data('raw')?.label || b)
        return la.localeCompare(lb)
      })
      for (const nb of nbs) {
        parent.set(nb, cur)
        kids.push(nb)
        bfs.push(nb)
      }
      children.set(cur, kids)
    }
    for (const id of parent.keys()) if (!children.has(id)) children.set(id, [])

    // 树形紧凑排布：同一父节点下的叶子节点较多时按网格折叠，避免过宽
    const GAP_X = 20
    const LEAF_GAP_X = 12
    const LEAF_GAP_Y = 12
    const RANK_GAP = 46
    const measureCache = new Map()

    function measure(id) {
      if (measureCache.has(id)) return measureCache.get(id)
      const size = sizeOf(id)
      const kids = children.get(id) || []
      const leafKids = kids.filter((k) => (children.get(k) || []).length === 0)
      const branchKids = kids.filter((k) => (children.get(k) || []).length > 0)
      const blocks = []
      for (const k of branchKids) {
        const m = measure(k)
        blocks.push({ type: 'sub', id: k, w: m.w, h: m.h })
      }
      if (leafKids.length && leafKids.length <= 3) {
        for (const k of leafKids) {
          const sz = sizeOf(k)
          blocks.push({ type: 'leaf', id: k, w: sz.w, h: sz.h })
        }
      } else if (leafKids.length > 3) {
        const sizes = leafKids.map(sizeOf)
        // 以纵向扩展换横向收紧：每组叶子最多约 2-3 列，避免整图过宽导致缩放后看不清
        const cols = Math.min(leafKids.length, Math.max(2, Math.ceil(Math.sqrt(leafKids.length / 2))))
        const cellW = Math.max(...sizes.map((s) => s.w)) + LEAF_GAP_X
        const cellH = Math.max(...sizes.map((s) => s.h)) + LEAF_GAP_Y
        const rows = Math.ceil(leafKids.length / cols)
        blocks.push({
          type: 'grid', ids: leafKids, cols, cellW, cellH,
          w: cols * cellW - LEAF_GAP_X, h: rows * cellH - LEAF_GAP_Y,
        })
      }
      const rowW = blocks.reduce((s, b) => s + b.w, 0) + GAP_X * Math.max(0, blocks.length - 1)
      const rowH = blocks.reduce((m, b) => Math.max(m, b.h), 0)
      const m = {
        id, size, kids, blocks, rowW, rowH,
        w: Math.max(size.w, rowW),
        h: kids.length ? size.h + RANK_GAP + rowH : size.h,
      }
      measureCache.set(id, m)
      return m
    }

    const positions = new Map()
    function place(id, left, top) {
      const m = measure(id)
      const size = m.size
      const cxCenter = left + m.w / 2
      const cyCenter = top + size.h / 2
      positions.set(id, { x: cxCenter, y: cyCenter })
      if (!m.kids.length) return
      const childTop = top + size.h + RANK_GAP
      let cx = left + (m.w - m.rowW) / 2
      for (const b of m.blocks) {
        if (b.type === 'sub') {
          place(b.id, cx, childTop)
        } else if (b.type === 'leaf') {
          positions.set(b.id, { x: cx + b.w / 2, y: childTop + b.h / 2 })
        } else if (b.type === 'grid') {
          b.ids.forEach((kid, i) => {
            const r = Math.floor(i / b.cols)
            const c = i % b.cols
            positions.set(kid, {
              x: cx + c * b.cellW + (b.cellW - LEAF_GAP_X) / 2,
              y: childTop + r * b.cellH + (b.cellH - LEAF_GAP_Y) / 2,
            })
          })
        }
        cx += b.w + GAP_X
      }
    }
    const rootM = measure(root)
    place(root, 0, 0)
    // 归一化到左上角 (0,0)
    let minX = Infinity
    let minY = Infinity
    let maxX = -Infinity
    let maxY = -Infinity
    for (const [id, p] of positions.entries()) {
      const sz = sizeOf(id)
      minX = Math.min(minX, p.x - sz.w / 2)
      maxX = Math.max(maxX, p.x + sz.w / 2)
      minY = Math.min(minY, p.y - sz.h / 2)
      maxY = Math.max(maxY, p.y + sz.h / 2)
    }
    for (const [id, p] of positions.entries()) {
      positions.set(id, { x: p.x - minX, y: p.y - minY })
    }
    compLayouts.push({ positions, w: maxX - minX, h: maxY - minY, rootW: rootM.w })
  }

  // 组件按行紧凑排布
  compLayouts.sort((a, b) => b.w * b.h - a.w * a.h)
  const rows = []
  for (const cl of compLayouts) {
    let row = rows[rows.length - 1]
    if (!row || (row.w + COMP_GAP + cl.w > MAX_ROW_W && row.items.length)) {
      row = { items: [], w: 0, h: 0 }
      rows.push(row)
    }
    row.w += (row.items.length ? COMP_GAP : 0) + cl.w
    row.h = Math.max(row.h, cl.h)
    row.items.push(cl)
  }
  const totalW = Math.max(...rows.map((r) => r.w))
  let y = 0
  const out = new Map()
  for (const row of rows) {
    let x = (totalW - row.w) / 2
    for (const cl of row.items) {
      for (const [id, p] of cl.positions.entries()) {
        out.set(id, { x: x + p.x, y: y + p.y })
      }
      x += cl.w + COMP_GAP
    }
    y += row.h + COMP_GAP
  }
  return out
}

function runLayeredLayout(direction = 'TB') {
  if (!cy) return
  const nodes = cy.nodes().filter((n) => !n.hasClass('group-box'))
  const edges = cy.edges().filter((e) => !e.source().hasClass('group-box') && !e.target().hasClass('group-box'))
  if (!nodes.length) return
  const pos = computeTidyLayout(nodes, edges, props.graph?.root || null)
  const horiz = direction === 'LR'
  cy.batch(() => {
    for (const [id, p] of pos.entries()) {
      const n = cy.getElementById(id)
      if (!n.length) continue
      // LR 横向：层级方向为 X（原 y → x），兄弟方向为 Y（原 x → y）
      n.position({ x: horiz ? p.y : p.x, y: horiz ? p.x : p.y })
    }
  })
  cy.fit(undefined, 10)
  scheduleMiniRender()
}

function layoutOptions(name) {
  const base = { fit: true, padding: 10, animate: false }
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
  // 纵向/横向层次布局使用自研树形紧凑排布（减少连线交叉与重叠）；按楼层分组仍走 dagre 复合图
  if ((name === 'TB' || name === 'LR') && !props.groupByFloor) {
    runLayeredLayout(name)
    return
  }
  cy.layout(layoutOptions(name)).run()
  cy.one('layoutstop', scheduleMiniRender)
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
  cy.fit(undefined, 10)
  scheduleMiniRender()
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
  cy.on('viewport pan zoom layoutstop add remove position', scheduleMiniRender)
  const hasSaved = !props.groupByFloor && Object.keys(props.positions || {}).length > 0
  if (hasSaved) {
    cy.layout(layoutOptions(props.layout)).run()
    applySavedPositions()
  } else {
    runLayout(props.layout)
  }
  applyHighlights()
  scheduleMiniRender()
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
  if (!cy) return { count: 0, label: '' }
  cy.nodes().removeClass('search-hit')
  const text = (props.search || '').trim().toLowerCase()
  if (!text) return { count: 0, label: '' }
  const matched = cy.nodes().filter((n) => {
    const raw = n.data('raw') || {}
    return String(raw.label || '').toLowerCase().includes(text)
      || String(raw.ip || '').toLowerCase().includes(text)
      || (raw.attachedIps || []).some((ip) => String(ip).toLowerCase().includes(text))
      || String(raw.model || '').toLowerCase().includes(text)
  })
  matched.addClass('search-hit')
  let label = ''
  if (matched.length) {
    const first = matched.first()
    label = String(first.data('raw')?.label || first.data('raw')?.ip || '')
    cy.animate({ center: { eles: first }, zoom: Math.max(cy.zoom(), 1.0) }, { duration: 250 })
  }
  return { count: matched.length, label }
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
  scheduleMiniRender()
}

function exportPngDataUrl(scale = 2) {
  if (!cy) return ''
  return cy.png({ full: true, scale, bg: '#ffffff', maxWidth: 8000, maxHeight: 8000 })
}

function exportSvgString() {
  if (!cy) return ''
  return cy.svg({ full: true, scale: 1 })
}

defineExpose({ getCy, fit, runLayout, getPositions, exportPngDataUrl, exportSvgString, searchNow: applySearch })

// ---------- 缩略图 ----------
const MINI_W = 184
const MINI_H = 124
const MINI_PAD = 8
let miniRaf = 0
let miniTransform = { scale: 1, ox: 0, oy: 0 }

function scheduleMiniRender() {
  if (!props.showMinimap || miniRaf) return
  miniRaf = requestAnimationFrame(() => {
    miniRaf = 0
    renderMinimap()
  })
}

function renderMinimap() {
  if (!props.showMinimap || !cy) return
  const cv = miniCanvas.value
  if (!cv) return
  const dpr = window.devicePixelRatio || 1
  const cw = Math.round(MINI_W * dpr)
  const ch = Math.round(MINI_H * dpr)
  if (cv.width !== cw || cv.height !== ch) {
    cv.width = cw
    cv.height = ch
  }
  const ctx = cv.getContext('2d')
  if (!ctx) return
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  ctx.clearRect(0, 0, MINI_W, MINI_H)
  const nodes = cy.nodes().filter((n) => !n.hasClass('group-box'))
  if (!nodes.length) return
  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity
  nodes.forEach((n) => {
    const p = n.position()
    const hw = (n.outerWidth() || 0) / 2 + 24
    const hh = (n.outerHeight() || 0) / 2 + 24
    minX = Math.min(minX, p.x - hw); maxX = Math.max(maxX, p.x + hw)
    minY = Math.min(minY, p.y - hh); maxY = Math.max(maxY, p.y + hh)
  })
  const worldW = Math.max(1, maxX - minX)
  const worldH = Math.max(1, maxY - minY)
  const scale = Math.min((MINI_W - MINI_PAD * 2) / worldW, (MINI_H - MINI_PAD * 2) / worldH)
  const ox = (MINI_W - worldW * scale) / 2 - minX * scale
  const oy = (MINI_H - worldH * scale) / 2 - minY * scale
  miniTransform = { scale, ox, oy }
  const toX = (x) => x * scale + ox
  const toY = (y) => y * scale + oy
  // 链路
  ctx.strokeStyle = 'rgba(148,163,184,0.7)'
  ctx.lineWidth = 1
  cy.edges().forEach((e) => {
    if (e.source().hasClass('group-box') || e.target().hasClass('group-box')) return
    const s = e.source().position()
    const t = e.target().position()
    ctx.beginPath()
    ctx.moveTo(toX(s.x), toY(s.y))
    ctx.lineTo(toX(t.x), toY(t.y))
    ctx.stroke()
  })
  // 节点
  nodes.forEach((n) => {
    const p = n.position()
    const role = String(n.data('role') || 'unknown')
    const unmanaged = n.hasClass('unmanaged')
    ctx.fillStyle = unmanaged ? '#ffffff' : (ROLE_COLORS[role] || '#adb5bd')
    ctx.strokeStyle = unmanaged ? '#868e96' : 'rgba(71,85,105,0.75)'
    ctx.lineWidth = unmanaged ? 0.8 : 1
    const w = Math.max(5, (n.outerWidth() || 60) * scale)
    const h = Math.max(3.5, (n.outerHeight() || 30) * scale)
    ctx.beginPath()
    ctx.rect(toX(p.x) - w / 2, toY(p.y) - h / 2, w, h)
    ctx.fill()
    ctx.stroke()
  })
  // 当前视口范围
  if (container.value) {
    const rect = container.value.getBoundingClientRect()
    const zoom = cy.zoom()
    const pan = cy.pan()
    const vx1 = (0 - pan.x) / zoom
    const vy1 = (0 - pan.y) / zoom
    const vx2 = (rect.width - pan.x) / zoom
    const vy2 = (rect.height - pan.y) / zoom
    const rx = toX(vx1), ry = toY(vy1)
    const rw = Math.max(4, (vx2 - vx1) * scale), rh = Math.max(4, (vy2 - vy1) * scale)
    ctx.fillStyle = 'rgba(37,99,235,0.10)'
    ctx.fillRect(rx, ry, rw, rh)
    ctx.strokeStyle = '#2563eb'
    ctx.lineWidth = 1.2
    ctx.strokeRect(rx, ry, rw, rh)
  }
}

function miniEventToWorld(clientX, clientY) {
  const cv = miniCanvas.value
  if (!cv) return null
  const rect = cv.getBoundingClientRect()
  if (!rect.width || !rect.height) return null
  const x = (clientX - rect.left) * (MINI_W / rect.width)
  const y = (clientY - rect.top) * (MINI_H / rect.height)
  const scale = miniTransform.scale || 1
  return { x: (x - miniTransform.ox) / scale, y: (y - miniTransform.oy) / scale }
}

function centerOnWorld(wx, wy) {
  if (!cy || !container.value) return
  const zoom = cy.zoom()
  const rect = container.value.getBoundingClientRect()
  cy.pan({ x: rect.width / 2 - wx * zoom, y: rect.height / 2 - wy * zoom })
  scheduleMiniRender()
}

function onMiniPointerDown(evt) {
  evt.preventDefault()
  evt.stopPropagation()
  const move = (e) => {
    const w = miniEventToWorld(e.clientX, e.clientY)
    if (w) centerOnWorld(w.x, w.y)
  }
  move(evt)
  const up = () => {
    window.removeEventListener('mousemove', move)
    window.removeEventListener('mouseup', up)
  }
  window.addEventListener('mousemove', move)
  window.addEventListener('mouseup', up)
}

let resizeTimer = null
function onWindowResize() {
  if (resizeTimer) clearTimeout(resizeTimer)
  resizeTimer = setTimeout(() => {
    if (!cy) return
    cy.resize()
    cy.fit(undefined, 36)
    scheduleMiniRender()
  }, 150)
}

// 自定义滚轮缩放：替代 Cytoscape 默认较慢的滚轮灵敏度，兼容鼠标滚轮与触控板，按滚动量平滑缩放
function onWheelZoom(evt) {
  if (!cy) return
  evt.preventDefault()
  evt.stopImmediatePropagation()
  const delta = Number(evt.deltaY) || 0
  if (!delta) return
  const zoom = cy.zoom()
  const factor = Math.max(0.55, Math.min(1.65, Math.exp(-delta * 0.002)))
  const next = Math.max(cy.minZoom(), Math.min(cy.maxZoom(), zoom * factor))
  if (next === zoom) return
  const rect = container.value?.getBoundingClientRect()
  if (!rect) return
  cy.zoom({
    level: next,
    renderedPosition: { x: evt.clientX - rect.left, y: evt.clientY - rect.top },
  })
}

onMounted(() => {
  window.addEventListener('resize', onWindowResize)
  // 在初始化 Cytoscape 之前注册并捕获拦截，避免触发它自带的慢速滚轮缩放
  container.value?.addEventListener('wheel', onWheelZoom, { passive: false, capture: true })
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
  container.value?.removeEventListener('wheel', onWheelZoom, { capture: true })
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

watch(
  () => props.showMinimap,
  (val) => { if (val) scheduleMiniRender() },
)
</script>

<style scoped>
.cy-container {
  position: relative;
  width: 100%;
  height: 100%;
  min-height: 300px;
  background: #fbfcfe;
  border-radius: 8px;
  border: 1px solid #e5e7eb;
  overflow: hidden;
}
.cy-canvas {
  width: 100%;
  height: 100%;
}
.cy-minimap {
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
.cy-minimap-canvas {
  display: block;
  width: 100%;
  height: 100%;
  cursor: pointer;
}
</style>
