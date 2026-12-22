<template>
  <div ref="wrapRef" class="np-x6-wrap" :class="{ 'np-x6-connect-mode': connectMode }">
    <div ref="containerRef" class="np-x6-canvas"></div>
    <svg v-if="dragLine.active" class="np-x6-dragline">
      <line :x1="dragLine.x1" :y1="dragLine.y1" :x2="dragLine.x2" :y2="dragLine.y2" />
    </svg>
    <div ref="minimapRef" class="np-x6-minimap"></div>
    <div class="np-x6-zoom">
      <button type="button" class="np-x6-ctl" title="放大" @click="zoomIn">+</button>
      <button type="button" class="np-x6-ctl" title="缩小" @click="zoomOut">−</button>
      <button type="button" class="np-x6-ctl np-x6-ctl-text" title="适应画布" @click="fit">适应</button>
      <button type="button" class="np-x6-ctl np-x6-ctl-text" title="重置为 100%" @click="zoomReset">1:1</button>
    </div>
    <div
      v-if="tooltip.visible"
      class="np-x6-tip"
      :style="{ left: tooltip.x + 'px', top: tooltip.y + 'px' }"
    >
      {{ tooltip.text }}
    </div>

    <!-- 右键圆盘菜单：设备 / 链路快捷操作 -->
    <div
      v-if="radial.visible"
      class="np-radial"
      :class="'is-' + radial.kind"
      :style="{ left: radial.x + 'px', top: radial.y + 'px' }"
      @contextmenu.prevent
    >
      <div class="np-radial-core">
        <el-icon :size="15"><Monitor v-if="radial.kind === 'device'" /><Connection v-else /></el-icon>
        <span class="np-radial-core-label">{{ radial.title }}</span>
      </div>
      <button
        v-for="(it, i) in radial.items"
        :key="it.key"
        type="button"
        class="np-radial-item"
        :class="{ danger: it.danger }"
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

<script setup lang="ts">
import { onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { Graph, Shape } from '@antv/x6'
import type { Cell, Edge, Node } from '@antv/x6'
import {
  Monitor, Connection, Position, FirstAidKit, CopyDocument, Delete, Aim, Flag, Document, DataAnalysis,
} from '@element-plus/icons-vue'
import { History } from '@antv/x6-plugin-history'
import { Snapline } from '@antv/x6-plugin-snapline'
import { MiniMap } from '@antv/x6-plugin-minimap'
import { Export } from '@antv/x6-plugin-export'
import '@antv/x6-plugin-minimap/lib/index.css'
import '@antv/x6-plugin-snapline/lib/index.css'
import '../x6-topology.css'
import { shortPort } from '../api'
import {
  DEV_HEADER_H,
  DEV_HEADER_Y,
  buildTopologyModel,
  dagreLayout,
  layoutPositions,
  type DevicePortSpec,
  type DeviceSpec,
  type LinkSpec,
  type PositionMap,
  type PortState,
  type TopoGraph,
  type WallData,
} from '../x6/portTopology'

const props = withDefaults(
  defineProps<{
    graph: TopoGraph
    wall?: WallData | null
    positions?: PositionMap | null
    direction?: 'TB' | 'LR'
    search?: string
    connectMode?: boolean
    pathNodeIds?: string[]
    pathEdgeIds?: string[]
  }>(),
  { wall: null, positions: null, direction: 'TB', search: '', connectMode: false, pathNodeIds: () => [], pathEdgeIds: () => [] },
)

const emit = defineEmits<{
  (e: 'select-node', device: DeviceSpec | null): void
  (e: 'select-edge', link: LinkSpec | null): void
  (e: 'select-cleared'): void
  (e: 'ready'): void
  (e: 'connect-request', payload: {
    source: { id: string; ip: string; label: string; portKey: string; portName: string }
    target: { id: string; ip: string; label: string; portKey: string; portName: string }
  }): void
  (e: 'device-action', payload: { action: string; device: DeviceSpec }): void
  (e: 'edge-action', payload: { action: string; link: LinkSpec }): void
}>()

const wrapRef = ref<HTMLElement | null>(null)
const containerRef = ref<HTMLElement | null>(null)
const minimapRef = ref<HTMLElement | null>(null)

const tooltip = reactive({ visible: false, x: 0, y: 0, text: '' })
const dragLine = reactive({ active: false, x1: 0, y1: 0, x2: 0, y2: 0 })
let connectSource: { nodeId: string; portKey: string; el: HTMLElement } | null = null
let connectHoverEl: HTMLElement | null = null

interface RadialItem {
  key: string
  label: string
  title?: string
  icon: any
  danger?: boolean
}
const radial = reactive({
  visible: false,
  x: 0,
  y: 0,
  kind: 'device' as 'device' | 'edge',
  title: '',
  items: [] as RadialItem[],
  payload: null as DeviceSpec | LinkSpec | null,
})

function hideRadial() {
  radial.visible = false
}

function radialItemStyle(i: number, n: number) {
  const angle = -Math.PI / 2 + (Math.PI * 2 * i) / Math.max(1, n)
  const r = n >= 7 ? 102 : 88
  return {
    transform: `translate(-50%, -50%) translate(${Math.round(Math.cos(angle) * r)}px, ${Math.round(Math.sin(angle) * r)}px)`,
  }
}

function radialAnchor(ev: MouseEvent) {
  if (!wrapRef.value) return { x: 0, y: 0 }
  const rect = wrapRef.value.getBoundingClientRect()
  const pad = 140
  return {
    x: Math.min(Math.max(ev.clientX - rect.left, pad), Math.max(pad, rect.width - pad)),
    y: Math.min(Math.max(ev.clientY - rect.top, pad), Math.max(pad, rect.height - pad)),
  }
}

function showDeviceRadial(node: Node, ev: MouseEvent) {
  const d = node.getData() as DeviceSpec | undefined
  if (!d) return
  const items: RadialItem[] = []
  items.push({ key: 'snapshot', label: '快照文本', title: '查看该设备最新快照文本', icon: Document })
  items.push({ key: 'info', label: '解析信息', title: '查看解析出的主要信息', icon: DataAnalysis })
  if (d.managed && d.ip) items.push({ key: 'ports', label: '端口面板', title: '打开设备端口面板', icon: Monitor })
  if (d.ip) {
    items.push({ key: 'terminal', label: '终端追踪', title: '在终端追踪中查询该 IP', icon: Position })
    items.push({ key: 'diagnose', label: '排障诊断', title: '一键排障诊断', icon: FirstAidKit })
  }
  items.push({ key: 'path-from', label: '设为起点', title: '设为路径查询起点', icon: Aim })
  items.push({ key: 'path-to', label: '设为终点', title: '设为路径查询终点', icon: Flag })
  items.push({ key: 'copy', label: '复制信息', title: '复制设备名称与 IP', icon: CopyDocument })
  const pt = radialAnchor(ev)
  radial.kind = 'device'
  radial.title = d.label || d.ip || '设备'
  radial.items = items
  radial.payload = d
  radial.x = pt.x
  radial.y = pt.y
  radial.visible = true
}

function showEdgeRadial(edge: Edge, ev: MouseEvent) {
  const link = edge.getData() as LinkSpec | undefined
  if (!link) return
  const items: RadialItem[] = [
    { key: 'locate-source', label: '源设备', title: '定位源设备', icon: Aim },
    { key: 'locate-target', label: '目的设备', title: '定位目的设备', icon: Flag },
    { key: 'copy', label: '复制链路', title: '复制链路信息', icon: CopyDocument },
  ]
  if (link.manual && link.manualId) {
    items.push({ key: 'delete', label: '删除链路', title: '删除该手工/补充链路', icon: Delete, danger: true })
  }
  const pt = radialAnchor(ev)
  const sSpec = deviceMap[link.source]
  const tSpec = deviceMap[link.target]
  radial.kind = 'edge'
  radial.title = `${sSpec?.label || link.source} ⇄ ${tSpec?.label || link.target}`
  radial.items = items
  radial.payload = link
  radial.x = pt.x
  radial.y = pt.y
  radial.visible = true
}

function onRadialItem(it: RadialItem) {
  const { kind, payload } = radial
  hideRadial()
  if (!payload) return
  if (kind === 'device') emit('device-action', { action: it.key, device: payload as DeviceSpec })
  else emit('edge-action', { action: it.key, link: payload as LinkSpec })
}

function onDocumentPointerDown(ev: Event) {
  if (!radial.visible) return
  const target = ev.target as Element | null
  if (target?.closest?.('.np-radial')) return
  hideRadial()
}

const ROLE_TEXT: Record<string, string> = {
  core: '核心',
  router: '路由',
  firewall: '防火墙',
  aggregation: '汇聚',
  server: '服务器',
  access: '接入',
  terminal: '终端',
  unknown: '未知',
}

const STATE_TEXT: Record<PortState, string> = {
  up: 'UP',
  down: 'DOWN',
  unknown: '未知',
  blocking: 'STP 阻塞',
  warn: '高负载/错包',
}

const PORT_STATE_COLOR: Record<PortState, string> = {
  up: '#22c55e',
  down: '#94a3b8',
  unknown: '#f59e0b',
  blocking: '#f97316',
  warn: '#ef4444',
}

const PORT_GROUP = {
  position: { name: 'absolute', args: {} },
  markup: [{ tagName: 'circle', selector: 'portBody' }],
  attrs: {
    portBody: {
      r: 4.5,
      magnet: false,
      stroke: '#ffffff',
      strokeWidth: 1.4,
    },
  },
  zIndex: 30,
}

let shapeRegistered = false
let graph: Graph | null = null
let history: History | null = null
let devices: DeviceSpec[] = []
let deviceMap: Record<string, DeviceSpec> = {}
let links: LinkSpec[] = []
let selectedNodeId = ''
let selectedEdgeId = ''
let hoveredEdgeId = ''

function ensureDeviceShape() {
  if (shapeRegistered) return
  Shape.HTML.register({
    shape: 'np-device',
    effect: ['data'],
    html: (cell: Cell) => buildDeviceDom(cell.getData() as DeviceSpec),
  })
  shapeRegistered = true
}

function portTooltip(spec: DeviceSpec, p: DevicePortSpec): string {
  const parts: string[] = [`${spec.label} ${p.name} · ${STATE_TEXT[p.state]}`]
  if (p.speed) parts.push(p.speed)
  if (p.description) parts.push(p.description)
  if (p.neighbor?.device) {
    const remote = p.neighbor.interface ? ` ${shortPort(p.neighbor.interface)}` : ''
    parts.push(`对端 ${p.neighbor.device}${remote}`)
  } else if (p.synthetic) {
    parts.push('端口快照未采集')
  }
  if (p.terminalCount > 0) parts.push(`终端 ${p.terminalCount}`)
  if (p.inErrors || p.outErrors) parts.push(`错包 ${p.inErrors}/${p.outErrors}`)
  if (Math.max(p.inUtil, p.outUtil) >= 80) parts.push(`利用率 ${Math.max(p.inUtil, p.outUtil).toFixed(0)}%`)
  return parts.join(' · ')
}

function splitPortLabel(shortName: string): { prefix: string; num: string } {
  const s = (shortName || '').trim()
  const m = s.match(/^([A-Za-z][A-Za-z\-]*)\s*(.*)$/)
  if (m && m[2]) return { prefix: m[1], num: m[2] }
  return { prefix: '', num: s }
}

function buildDeviceDom(spec: DeviceSpec): HTMLElement {
  const hasPorts = spec.ports.length > 0
  const root = document.createElement('div')
  root.className = [
    'np-device',
    `role-${spec.role || 'unknown'}`,
    spec.managed ? 'is-managed' : 'is-unmanaged',
    hasPorts ? '' : 'is-compact',
  ].filter(Boolean).join(' ')
  root.dataset.nodeId = spec.id

  const head = document.createElement('div')
  head.className = 'np-dev-head'
  if (hasPorts) {
    head.style.top = `${DEV_HEADER_Y}px`
    head.style.height = `${DEV_HEADER_H}px`
  }

  const row1 = document.createElement('div')
  row1.className = 'np-dev-title-row'
  const dot = document.createElement('span')
  dot.className = 'np-dev-dot'
  const name = document.createElement('span')
  name.className = 'np-dev-name'
  name.textContent = spec.label
  name.title = [spec.label, spec.ip].filter(Boolean).join(' · ')
  row1.append(dot, name)

  const row2 = document.createElement('div')
  row2.className = 'np-dev-sub'
  const ip = document.createElement('span')
  ip.className = 'np-dev-ip'
  ip.textContent = spec.ip || '-'
  const role = document.createElement('span')
  role.className = 'np-dev-role'
  role.textContent = ROLE_TEXT[spec.role] || spec.role || '未知'
  row2.append(ip, role)
  if (!spec.managed) {
    const tag = document.createElement('span')
    tag.className = 'np-dev-tag'
    tag.textContent = '未纳管'
    row2.append(tag)
  }
  if (hasPorts && spec.counts.hidden > 0) {
    const hidden = document.createElement('span')
    hidden.className = 'np-dev-hidden'
    hidden.textContent = `+${spec.counts.hidden}口`
    hidden.title = `另有 ${spec.counts.hidden} 个端口未显示，可在右侧详情查看`
    row2.append(hidden)
  }
  head.append(row1, row2)
  root.append(head)

  for (const p of spec.ports) {
    const { prefix, num } = splitPortLabel(p.short)
    const slot = document.createElement('div')
    slot.className = [
      'np-port-slot',
      `state-${p.state}`,
      p.linked ? 'is-linked' : '',
      prefix ? '' : 'no-prefix',
      `row-${p.row}`,
    ].filter(Boolean).join(' ')
    slot.style.left = `${p.cellX}px`
    slot.style.top = `${p.cellY}px`
    slot.dataset.key = p.key
    slot.title = portTooltip(spec, p)
    if (prefix) {
      const pre = document.createElement('span')
      pre.className = 'np-port-prefix'
      pre.textContent = prefix
      slot.append(pre)
    }
    const numEl = document.createElement('span')
    numEl.className = 'np-port-num'
    numEl.textContent = num
    slot.append(numEl)
    root.append(slot)
  }
  return root
}

function buildPorts(spec: DeviceSpec) {
  return {
    groups: { port: PORT_GROUP },
    items: spec.ports.map((p) => ({
      id: p.portId,
      group: 'port',
      args: { x: p.x, y: p.y },
      attrs: {
        portBody: {
          fill: PORT_STATE_COLOR[p.state],
          r: p.linked ? 5.2 : 4.2,
          stroke: p.linked ? '#2563eb' : '#ffffff',
          strokeWidth: p.linked ? 1.8 : 1.3,
          magnet: false,
        },
      },
    })),
  }
}

function buildEdgeAttrs(link: LinkSpec) {
  const stroke = link.manual
    ? (link.linkType === 'manual' ? '#0ea5e9' : '#8b5cf6')
    : (link.mutual ? '#64748b' : '#d97706')
  const line: Record<string, unknown> = {
    fill: 'none',
    stroke,
    strokeWidth: 1.4,
    strokeLinejoin: 'round',
    strokeLinecap: 'round',
    targetMarker: null,
    sourceMarker: null,
  }
  if (!link.mutual || link.manual) line.strokeDasharray = '5 4'
  return {
    // X6 默认边形状通过 groupSelector=lines 的 connection 属性计算 SVG path 的 d
    lines: { connection: true, strokeLinejoin: 'round' },
    wrap: { stroke: 'transparent', strokeWidth: 12, fill: 'none' },
    line,
  }
}

function edgeAnchor(cellId: string, portId: string | null) {
  return portId ? { cell: cellId, port: portId } : { cell: cellId }
}

/** 端口引出短桩长度：连线先从端口垂直离开设备卡片，再走正交折线 */
const EDGE_STUB = 10

interface Pt {
  x: number
  y: number
}

let routerRegistered = false
/** 全局走线规划：按已选链路逐条避让，避免不同端口的链路段重叠成一条线 */
let routePlan: Record<string, Pt[]> = {}
let routeRev = 0
let replanScheduled = false

function scheduleReplan() {
  if (replanScheduled) return
  replanScheduled = true
  requestAnimationFrame(() => {
    replanScheduled = false
    planRoutes(true)
  })
}

function ensureRouter() {
  if (routerRegistered) return
  routerRegistered = true
  Graph.registerRouter(
    'np-orth',
    function npOrthRouter(_vertices: unknown[], _args: unknown, edgeView: any) {
      const planned = routePlan[edgeView.cell.id]
      if (planned && planned.length >= 2) return planned.map((p) => ({ x: p.x, y: p.y }))
      const data = edgeView.cell.getData() as LinkSpec | undefined
      const start: Pt = { x: edgeView.sourceAnchor.x, y: edgeView.sourceAnchor.y }
      const end: Pt = { x: edgeView.targetAnchor.x, y: edgeView.targetAnchor.y }
      const graph: Graph | undefined = edgeView.graph
      const allNodes = graph ? graph.getNodes() : []
      const boxes = allNodes.map((n: Node) => {
        const b = n.getBBox()
        return { x: b.x - 5, y: b.y - 5, w: b.width + 10, h: b.height + 10, id: n.id }
      })

      const seed = data?.routeSeed ?? 0
      // 每条链路在通道内有确定的偏移，避免多条不同端口的链路共用同一条线段
      const sDir = data?.sourceRow === 'top' ? -1 : data?.sourceRow === 'bottom' ? 1 : 0
      const tDir = data?.targetRow === 'top' ? -1 : data?.targetRow === 'bottom' ? 1 : 0
      // 引出长度：上下相对（父底排→子顶排）的链路统一用短桩，其余链路按端口列号错开
      const sNum = parseInt(String(data?.source || '').replace(/\D/g, ''), 10) || 0
      const tNum = parseInt(String(data?.target || '').replace(/\D/g, ''), 10) || 0
      const oriented = sDir !== 0 && tDir !== 0 && sDir !== tDir
      const sStub = oriented ? EDGE_STUB : EDGE_STUB + (data?.sourceCol ?? 0) * 6 + (sNum % 4) * 7
      const tStub = oriented ? EDGE_STUB : EDGE_STUB + (data?.targetCol ?? 0) * 6 + (tNum % 4) * 7
      const S: Pt = sDir ? { x: start.x, y: start.y + sDir * sStub } : { ...start }
      const T: Pt = tDir ? { x: end.x, y: end.y + tDir * tStub } : { ...end }

      const same = (a: Pt, b: Pt) => Math.abs(a.x - b.x) < 0.5 && Math.abs(a.y - b.y) < 0.5
      const simplify = (pts: Pt[]): Pt[] => {
        const out: Pt[] = []
        for (const p of pts) {
          const last = out[out.length - 1]
          if (!last || !same(last, p)) out.push({ x: Math.round(p.x * 10) / 10, y: Math.round(p.y * 10) / 10 })
        }
        const res: Pt[] = []
        for (const p of out) {
          while (res.length >= 2) {
            const a = res[res.length - 2]
            const b = res[res.length - 1]
            const collinearX = Math.abs(a.x - b.x) < 0.5 && Math.abs(b.x - p.x) < 0.5
            const collinearY = Math.abs(a.y - b.y) < 0.5 && Math.abs(b.y - p.y) < 0.5
            if (collinearX || collinearY) res.pop()
            else break
          }
          res.push(p)
        }
        return res
      }
      const hitsBox = (a: Pt, b: Pt, box: { x: number; y: number; w: number; h: number }): boolean => {
        if (Math.abs(a.x - b.x) < 0.5) {
          const lo = Math.min(a.y, b.y)
          const hi = Math.max(a.y, b.y)
          return a.x > box.x && a.x < box.x + box.w && hi > box.y && lo < box.y + box.h
        }
        if (Math.abs(a.y - b.y) < 0.5) {
          const lo = Math.min(a.x, b.x)
          const hi = Math.max(a.x, b.x)
          return a.y > box.y && a.y < box.y + box.h && hi > box.x && lo < box.x + box.w
        }
        return false
      }
      const scorePath = (pts: Pt[]): { score: number; hits: number } => {
        let hits = 0
        let len = 0
        for (let i = 0; i < pts.length - 1; i += 1) {
          const a = pts[i]
          const b = pts[i + 1]
          len += Math.abs(a.x - b.x) + Math.abs(a.y - b.y)
          for (const box of boxes) {
            if (hitsBox(a, b, box)) hits += 1
          }
        }
        const bends = Math.max(0, pts.length - 2)
        return { score: hits * 10000 + bends * 20 + len * 0.02, hits }
      }

      const cands: Pt[][] = []
      const add = (pts: Pt[]) => {
        const simp = simplify(pts)
        if (simp.length < 2) return
        for (let i = 0; i < simp.length - 1; i += 1) {
          const a = simp[i]
          const b = simp[i + 1]
          if (Math.abs(a.x - b.x) > 0.5 && Math.abs(a.y - b.y) > 0.5) return
        }
        cands.push(simp)
      }
      const bxs = boxes.length ? boxes : [{ x: start.x, y: start.y, w: 1, h: 1 }]
      const minX = Math.min(...bxs.map((b) => b.x))
      const maxX = Math.max(...bxs.map((b) => b.x + b.w))
      const minY = Math.min(...bxs.map((b) => b.y))
      const maxY = Math.max(...bxs.map((b) => b.y + b.h))
      const topLane = minY - EDGE_STUB
      const bottomLane = maxY + EDGE_STUB
      const leftLane = minX - EDGE_STUB
      const rightLane = maxX + EDGE_STUB
      const midX = (S.x + T.x) / 2
      const midY = (S.y + T.y) / 2

      // 黄金分割低差异序列：让相邻链路在通道内落点尽量分散，且每次渲染结果稳定
      const fract = (v: number) => v - Math.floor(v)
      const spread = (salt: number) => fract(seed * 0.6180339887 + salt)

      // 计算所有设备卡片之间的空白通道，并按本链路的 seed 在通道内取不同的“子通道”位置
      const gapLanes = (axis: 'x' | 'y', salt: number): number[] => {
        const items = bxs
          .map((b) => (axis === 'x' ? [b.x, b.x + b.w] : [b.y, b.y + b.h]))
          .sort((a, b) => a[0] - b[0])
        const merged: number[][] = []
        for (const iv of items) {
          const last = merged[merged.length - 1]
          if (last && iv[0] <= last[1]) last[1] = Math.max(last[1], iv[1])
          else merged.push([iv[0], iv[1]])
        }
        const lanes: number[] = []
        if (!merged.length) return lanes
        const frac = 0.06 + 0.88 * spread(salt)
        const place = (lo: number, hi: number) => {
          if (Number.isFinite(lo) && Number.isFinite(hi)) {
            const margin = Math.min(5, Math.max(1, (hi - lo) / 5))
            lanes.push(lo + margin + (hi - lo - margin * 2) * frac)
          } else if (!Number.isFinite(lo)) {
            lanes.push(hi - EDGE_STUB - frac * 24)
          } else {
            lanes.push(lo + EDGE_STUB + frac * 24)
          }
        }
        place(-Infinity, merged[0][0])
        for (let i = 0; i < merged.length - 1; i += 1) place(merged[i][1], merged[i + 1][0])
        place(merged[merged.length - 1][1], Infinity)
        return lanes
      }

      add([S, T])
      add([S, { x: T.x, y: S.y }, T])
      add([S, { x: S.x, y: T.y }, T])
      for (const xl of gapLanes('x', 0)) {
        add([S, { x: xl, y: S.y }, { x: xl, y: T.y }, T])
      }
      for (const yl of gapLanes('y', 0.37)) {
        add([S, { x: S.x, y: yl }, { x: T.x, y: yl }, T])
      }

      let best = cands[0] || [S, T]
      let bestScore = Infinity
      for (const c of cands) {
        const { score } = scorePath(c)
        if (score < bestScore - 0.001) {
          bestScore = score
          best = c
        }
      }
      return simplify([start, ...best, end])
    },
    true,
  )
}

function planRoutes(updateExisting: boolean) {
  if (!graph) return
  const nodes = graph.getNodes()
  if (!nodes.length) return

  const boxes = nodes.map((n) => {
    const b = n.getBBox()
    return { x: b.x - 5, y: b.y - 5, w: b.width + 10, h: b.height + 10 }
  })

  const simplify = (pts: Pt[]): Pt[] => {
    const out: Pt[] = []
    for (const p of pts) {
      const last = out[out.length - 1]
      if (!last || Math.abs(last.x - p.x) > 0.5 || Math.abs(last.y - p.y) > 0.5) {
        out.push({ x: Math.round(p.x * 10) / 10, y: Math.round(p.y * 10) / 10 })
      }
    }
    const res: Pt[] = []
    for (const p of out) {
      while (res.length >= 2) {
        const a = res[res.length - 2]
        const b = res[res.length - 1]
        const colX = Math.abs(a.x - b.x) < 0.5 && Math.abs(b.x - p.x) < 0.5
        const colY = Math.abs(a.y - b.y) < 0.5 && Math.abs(b.y - p.y) < 0.5
        if (colX || colY) res.pop()
        else break
      }
      res.push(p)
    }
    return res
  }

  const hitsBox = (a: Pt, b: Pt, box: { x: number; y: number; w: number; h: number }) => {
    if (Math.abs(a.x - b.x) < 0.5) {
      const lo = Math.min(a.y, b.y)
      const hi = Math.max(a.y, b.y)
      return a.x > box.x && a.x < box.x + box.w && hi > box.y && lo < box.y + box.h
    }
    if (Math.abs(a.y - b.y) < 0.5) {
      const lo = Math.min(a.x, b.x)
      const hi = Math.max(a.x, b.x)
      return a.y > box.y && a.y < box.y + box.h && hi > box.x && lo < box.x + box.w
    }
    return false
  }

  // 所有卡片之间的空白通道，每个通道内给出 4 条候选子通道
  const gapTracks = (axis: 'x' | 'y'): number[] => {
    const items = boxes
      .map((b) => (axis === 'x' ? [b.x, b.x + b.w] : [b.y, b.y + b.h]))
      .sort((a, b) => a[0] - b[0])
    const merged: number[][] = []
    for (const iv of items) {
      const last = merged[merged.length - 1]
      if (last && iv[0] <= last[1]) last[1] = Math.max(last[1], iv[1])
      else merged.push([iv[0], iv[1]])
    }
    const tracks: number[] = []
    if (!merged.length) return tracks
    // 通道内可用子通道数量与链路数相关：链路越多，可错开的平行走线越多，避免被迫共用轨道产生交叉
    const gapTrackCount = Math.max(4, Math.min(14, links.length + 2))
    const pushGap = (lo: number, hi: number) => {
      // 通道上下留出比端口短桩更大的边距，保证走线始终落在两端短桩之间（单调向下，不出现回折）
      const margin = Math.min(16, Math.max(11, (hi - lo) / 6))
      const a = lo + margin
      const b = hi - margin
      if (b <= a) {
        tracks.push((lo + hi) / 2)
        return
      }
      for (let k = 0; k < gapTrackCount; k += 1) tracks.push(a + ((b - a) * k) / (gapTrackCount - 1))
    }
    for (let k = 0; k < 4; k += 1) tracks.push(merged[0][0] - EDGE_STUB - 10 - k * 12)
    for (let i = 0; i < merged.length - 1; i += 1) pushGap(merged[i][1], merged[i + 1][0])
    for (let k = 0; k < 4; k += 1) tracks.push(merged[merged.length - 1][1] + EDGE_STUB + 10 + k * 12)
    return tracks
  }

  const xTracks = gapTracks('x')
  const yTracks = gapTracks('y')
  const used: Array<[number, number, number, number]> = []
  const nextPlan: Record<string, Pt[]> = {}

  const overlapPenalty = (pts: Pt[]): number => {
    let pen = 0
    for (let i = 0; i < pts.length - 1; i += 1) {
      const a = pts[i]
      const b = pts[i + 1]
      const horiz = Math.abs(a.y - b.y) < 0.5
      const vert = Math.abs(a.x - b.x) < 0.5
      if (!horiz && !vert) continue
      for (const u of used) {
        const uh = Math.abs(u[1] - u[3]) < 0.5
        const uv = Math.abs(u[0] - u[2]) < 0.5
        if (horiz && uh) {
          const d = Math.abs(a.y - u[1])
          if (d < 12) {
            const lo = Math.max(Math.min(a.x, b.x), Math.min(u[0], u[2]))
            const hi = Math.min(Math.max(a.x, b.x), Math.max(u[0], u[2]))
            if (hi > lo) pen += (hi - lo) * 80 + (12 - d) * 25
          }
        } else if (vert && uv) {
          const d = Math.abs(a.x - u[0])
          if (d < 12) {
            const lo = Math.max(Math.min(a.y, b.y), Math.min(u[1], u[3]))
            const hi = Math.min(Math.max(a.y, b.y), Math.max(u[1], u[3]))
            if (hi > lo) pen += (hi - lo) * 80 + (12 - d) * 25
          }
        }
      }
    }
    return pen
  }

  // 交叉惩罚：正交线段与已有走线相交（而非共线重叠）时扣分，引导走线绕行避免十字交叉
  const crossingPenalty = (pts: Pt[]): number => {
    let pen = 0
    for (let i = 0; i < pts.length - 1; i += 1) {
      const a = pts[i]
      const b = pts[i + 1]
      const horiz = Math.abs(a.y - b.y) < 0.5
      const vert = Math.abs(a.x - b.x) < 0.5
      if (!horiz && !vert) continue
      for (const u of used) {
        const uh = Math.abs(u[1] - u[3]) < 0.5
        const uv = Math.abs(u[0] - u[2]) < 0.5
        if (horiz && uv) {
          const x = u[0]
          const y = a.y
          if (x > Math.min(a.x, b.x) + 1 && x < Math.max(a.x, b.x) - 1
            && y > Math.min(u[1], u[3]) + 1 && y < Math.max(u[1], u[3]) - 1) {
            pen += 5000
          }
        } else if (vert && uh) {
          const x = a.x
          const y = u[1]
          if (x > Math.min(u[0], u[2]) + 1 && x < Math.max(u[0], u[2]) - 1
            && y > Math.min(a.y, b.y) + 1 && y < Math.max(a.y, b.y) - 1) {
            pen += 5000
          }
        }
      }
    }
    return pen
  }

  interface RouteTask {
    link: LinkSpec
    start: Pt
    end: Pt
    S: Pt
    T: Pt
  }
  const tasks: RouteTask[] = []
  for (const l of links) {
    const sSpec = deviceMap[l.source]
    const tSpec = deviceMap[l.target]
    const sCell = graph.getCellById(l.source) as Node | null
    const tCell = graph.getCellById(l.target) as Node | null
    if (!sSpec || !tSpec || !sCell || !tCell) continue
    const sPos = sCell.position()
    const tPos = tCell.position()
    const sPort = l.sourcePortKey ? sSpec.portByKey[l.sourcePortKey] : null
    const tPort = l.targetPortKey ? tSpec.portByKey[l.targetPortKey] : null
    const start: Pt = sPort
      ? { x: sPos.x + sPort.x, y: sPos.y + sPort.y }
      : { x: sPos.x + sSpec.width / 2, y: sPos.y + sSpec.height / 2 }
    const end: Pt = tPort
      ? { x: tPos.x + tPort.x, y: tPos.y + tPort.y }
      : { x: tPos.x + tSpec.width / 2, y: tPos.y + tSpec.height / 2 }
    const sDir = l.sourceRow === 'top' ? -1 : l.sourceRow === 'bottom' ? 1 : 0
    const tDir = l.targetRow === 'top' ? -1 : l.targetRow === 'bottom' ? 1 : 0
    const sNum = parseInt(String(l.source).replace(/\D/g, ''), 10) || 0
    const tNum = parseInt(String(l.target).replace(/\D/g, ''), 10) || 0
    const oriented = sDir !== 0 && tDir !== 0 && sDir !== tDir
    const sStub = oriented ? EDGE_STUB : EDGE_STUB + l.sourceCol * 6 + (sNum % 4) * 7
    const tStub = oriented ? EDGE_STUB : EDGE_STUB + l.targetCol * 6 + (tNum % 4) * 7
    tasks.push({
      link: l,
      start,
      end,
      S: sDir ? { x: start.x, y: start.y + sDir * sStub } : { ...start },
      T: tDir ? { x: end.x, y: end.y + tDir * tStub } : { ...end },
    })
  }
  // 先布设跨度最大（最外侧）的链路，再布设内侧链路：
  // 外侧连线走靠近设备的浅通道，内侧连线走更深通道，形成嵌套而不交叉的扇出
  tasks.sort((a, b) => {
    const da = Math.abs(a.T.x - a.S.x)
    const db = Math.abs(b.T.x - b.S.x)
    if (Math.abs(da - db) > 1) return db - da
    return Math.abs(b.T.y - b.S.y) - Math.abs(a.T.y - a.S.y)
  })
  for (const { link: l, start, end, S, T } of tasks) {
    const cands: Pt[][] = []
    const add = (pts: Pt[]) => {
      const simp = simplify(pts)
      if (simp.length < 2) return
      for (let i = 0; i < simp.length - 1; i += 1) {
        const a = simp[i]
        const b = simp[i + 1]
        if (Math.abs(a.x - b.x) > 0.5 && Math.abs(a.y - b.y) > 0.5) return
      }
      cands.push(simp)
    }
    const sDir2 = l.sourceRow === 'top' ? -1 : l.sourceRow === 'bottom' ? 1 : 0
    const tDir2 = l.targetRow === 'top' ? -1 : l.targetRow === 'bottom' ? 1 : 0
    const verticalFacing = sDir2 !== 0 && tDir2 !== 0 && sDir2 !== tDir2
    add([S, T])
    // 上下相对的树形链路不走单折 L 型（会导致扇出轨道深浅交错而交叉），统一走通道轨道形成嵌套扇出
    if (!verticalFacing) {
      add([S, { x: T.x, y: S.y }, T])
      add([S, { x: S.x, y: T.y }, T])
    }
    // 两端点之间的局部折点候选：即使全局通道被其他行的设备占用，也可就近拐一个必要的弯
    // （避免为找全局空轨道而绕出多余的“几”字/U 形弯）
    for (let k = 1; k <= 5; k += 1) {
      const yl = S.y + ((T.y - S.y) * k) / 6
      add([S, { x: S.x, y: yl }, { x: T.x, y: yl }, T])
      const xl = S.x + ((T.x - S.x) * k) / 6
      add([S, { x: xl, y: S.y }, { x: xl, y: T.y }, T])
    }
    for (const xl of xTracks) add([S, { x: xl, y: S.y }, { x: xl, y: T.y }, T])
    for (const yl of yTracks) add([S, { x: S.x, y: yl }, { x: T.x, y: yl }, T])

    let best = cands[0] || [S, T]
    let bestScore = Infinity
    for (const c of cands) {
      let hits = 0
      let len = 0
      for (let i = 0; i < c.length - 1; i += 1) {
        const a = c[i]
        const b = c[i + 1]
        len += Math.abs(a.x - b.x) + Math.abs(a.y - b.y)
        for (const box of boxes) {
          if (hitsBox(a, b, box)) hits += 1
        }
      }
      const bends = Math.max(0, c.length - 2)
      const score = hits * 1_000_000 + overlapPenalty(c) + crossingPenalty(c) + bends * 20 + len * 0.02
      if (score < bestScore - 0.001) {
        bestScore = score
        best = c
      }
    }
    const route = simplify([start, ...best, end])
    nextPlan[l.id] = route
    for (let i = 0; i < route.length - 1; i += 1) {
      used.push([route[i].x, route[i].y, route[i + 1].x, route[i + 1].y])
    }
  }

  routePlan = nextPlan
  if (updateExisting) {
    routeRev += 1
    for (const edge of graph.getEdges()) {
      edge.setRouter({ name: 'np-orth', args: { rev: routeRev } })
    }
  }
}

function showTip(text: string, e: { clientX: number; clientY: number }) {
  const rect = wrapRef.value?.getBoundingClientRect()
  if (!rect) return
  tooltip.text = text
  tooltip.x = Math.max(8, Math.min(e.clientX - rect.left + 14, rect.width - 220))
  tooltip.y = Math.max(8, e.clientY - rect.top + 16)
  tooltip.visible = true
}

function hideTip() {
  tooltip.visible = false
}

function edgeTipText(link: LinkSpec): string {
  const s = deviceMap[link.source]
  const t = deviceMap[link.target]
  const sp = link.sourcePortName ? shortPort(link.sourcePortName) : '端口未取到'
  const tp = link.targetPortName ? shortPort(link.targetPortName) : '端口未取到'
  const base = `${s?.label || link.source} [${sp}]  ⇄  ${t?.label || link.target} [${tp}]`
  if (!link.manual) return base
  const extra = [link.transportLabel || (link.linkType === 'manual' ? '手工链路' : '经传输链路'), link.circuitNo, link.transportDesc].filter(Boolean).join(' · ')
  return `${base}  | ${link.linkType === 'manual' ? '手工链路' : '补充链路'}：${extra}`
}

function viewClass(cell: Cell, name: string, on: boolean) {
  if (!graph) return
  const view = graph.findViewByCell(cell)
  if (!view) return
  if (on) view.addClass(name)
  else view.removeClass(name)
}

/** 高亮当前悬停/选中链路两端的端口格，便于一眼确认连的是哪两个端口 */
function clearEdgeEndMarks() {
  if (!graph) return
  graph.container.querySelectorAll('.np-port-slot.is-edge-end').forEach((el) => {
    el.classList.remove('is-edge-end')
  })
}

function markEdgeEnds(nodeId: string, portKey: string) {
  if (!graph || !nodeId || !portKey) return
  const nodeEl = graph.container.querySelector(`.x6-node[data-cell-id="${nodeId}"]`)
  if (!nodeEl) return
  nodeEl.querySelectorAll<HTMLElement>('.np-port-slot').forEach((el) => {
    if (el.dataset.key === portKey) el.classList.add('is-edge-end')
  })
}

function refreshEdgeEndMarks() {
  clearEdgeEndMarks()
  if (!graph) return
  const activeId = hoveredEdgeId || selectedEdgeId
  if (!activeId) return
  const link = links.find((l) => l.id === activeId)
  if (!link) return
  markEdgeEnds(link.source, link.sourcePortKey)
  markEdgeEnds(link.target, link.targetPortKey)
}

function clearHighlightClasses() {
  if (!graph) return
  for (const node of graph.getNodes()) {
    const view = graph.findViewByCell(node)
    if (!view) continue
    view.removeClass(['np-dim', 'np-hl', 'np-selected', 'np-neighbor', 'np-search-hit', 'np-path-node', 'np-path-dim'])
  }
  for (const edge of graph.getEdges()) {
    const view = graph.findViewByCell(edge)
    if (!view) continue
    view.removeClass(['np-edge-dim', 'np-edge-hl', 'np-edge-hover', 'np-path-edge', 'np-path-dim'])
  }
  graph.container.querySelectorAll('.np-port-slot.is-search-hit').forEach((el) => el.classList.remove('is-search-hit'))
}

function applyPathClasses() {
  if (!graph) return
  const pn = new Set(props.pathNodeIds || [])
  const pe = new Set(props.pathEdgeIds || [])
  if (!pn.size && !pe.size) return
  for (const node of graph.getNodes()) {
    const view = graph.findViewByCell(node)
    if (!view) continue
    if (pn.has(node.id)) view.addClass('np-path-node')
    else view.addClass('np-path-dim')
  }
  for (const edge of graph.getEdges()) {
    const view = graph.findViewByCell(edge)
    if (!view) continue
    if (pe.has(edge.id)) view.addClass('np-path-edge')
    else view.addClass('np-path-dim')
  }
}

function deviceMatchesQuery(d: DeviceSpec, q: string): boolean {
  const base = `${d.label} ${d.ip} ${d.vendor} ${d.model}`.toLowerCase()
  if (base.includes(q)) return true
  return d.ports.some((p) => {
    const hay = `${p.name} ${p.short} ${p.description} ${p.speed} ${p.neighbor?.device || ''} ${p.neighbor?.interface || ''} ${p.neighbor?.ip || ''}`.toLowerCase()
    return hay.includes(q)
  })
}

function applyHighlights() {
  if (!graph) return
  clearHighlightClasses()
  applyPathClasses()
  const q = (props.search || '').trim().toLowerCase()
  const hits = new Set<string>()
  if (q) {
    for (const d of devices) {
      if (deviceMatchesQuery(d, q)) hits.add(d.id)
    }
  }

  if (selectedNodeId) {
    const related = new Set<string>([selectedNodeId])
    for (const l of links) {
      if (l.source === selectedNodeId) related.add(l.target)
      if (l.target === selectedNodeId) related.add(l.source)
    }
    for (const node of graph.getNodes()) {
      const id = node.id
      const isSel = id === selectedNodeId
      const isRel = related.has(id) && !isSel
      viewClass(node, 'np-selected', isSel)
      viewClass(node, 'np-hl', isSel)
      viewClass(node, 'np-neighbor', isRel)
      viewClass(node, 'np-dim', !related.has(id))
    }
    for (const edge of graph.getEdges()) {
      const data = edge.getData() as LinkSpec | undefined
      const on = Boolean(data && (data.source === selectedNodeId || data.target === selectedNodeId))
      viewClass(edge, 'np-edge-hl', on)
      viewClass(edge, 'np-edge-dim', !on)
    }
    return
  }

  if (selectedEdgeId) {
    const sel = links.find((l) => l.id === selectedEdgeId)
    const ends = new Set<string>(sel ? [sel.source, sel.target] : [])
    for (const node of graph.getNodes()) {
      const id = node.id
      viewClass(node, 'np-hl', ends.has(id))
      viewClass(node, 'np-dim', !ends.has(id))
    }
    for (const edge of graph.getEdges()) {
      const on = edge.id === selectedEdgeId
      viewClass(edge, 'np-edge-hl', on)
      viewClass(edge, 'np-edge-dim', !on)
    }
    return
  }

  if (q) {
    for (const node of graph.getNodes()) {
      const hit = hits.has(node.id)
      viewClass(node, 'np-search-hit', hit)
      viewClass(node, 'np-dim', !hit)
    }
    for (const edge of graph.getEdges()) {
      const data = edge.getData() as LinkSpec | undefined
      const on = Boolean(data && hits.has(data.source) && hits.has(data.target))
      viewClass(edge, 'np-edge-dim', !on)
    }
    // 同时高亮匹配的端口格（支持按端口名 / 描述 / 对端搜索）
    for (const d of devices) {
      if (!hits.has(d.id)) continue
      for (const p of d.ports) {
        const hay = `${p.name} ${p.short} ${p.description} ${p.speed} ${p.neighbor?.device || ''} ${p.neighbor?.interface || ''} ${p.neighbor?.ip || ''}`.toLowerCase()
        if (!hay.includes(q)) continue
        const slot = graph.container.querySelector(
          `.np-device[data-node-id="${CSS.escape(d.id)}"] .np-port-slot[data-key="${CSS.escape(p.key)}"]`,
        )
        slot?.classList.add('is-search-hit')
      }
    }
  }
  refreshEdgeEndMarks()
}

function selectNode(nodeId: string) {
  selectedNodeId = nodeId
  selectedEdgeId = ''
  hoveredEdgeId = ''
  applyHighlights()
  emit('select-node', deviceMap[nodeId] || null)
}

function selectEdge(edgeId: string) {
  selectedEdgeId = edgeId
  selectedNodeId = ''
  applyHighlights()
  emit('select-edge', links.find((l) => l.id === edgeId) || null)
}

function clearSelection(silent = false) {
  selectedNodeId = ''
  selectedEdgeId = ''
  hoveredEdgeId = ''
  applyHighlights()
  if (!silent) {
    emit('select-node', null)
    emit('select-edge', null)
    emit('select-cleared')
  }
}

function bindEvents() {
  if (!graph) return
  graph.on('node:click', ({ node }: { node: Node }) => {
    selectNode(node.id)
  })
  graph.on('edge:click', ({ edge }: { edge: Edge }) => {
    selectEdge(edge.id)
  })
  graph.on('blank:click', () => {
    hideRadial()
    if (selectedNodeId || selectedEdgeId) clearSelection()
  })
  graph.on('node:contextmenu', ({ node, e }: { node: Node; e: MouseEvent }) => {
    if (props.connectMode) return
    e?.preventDefault?.()
    hideTip()
    selectNode(node.id)
    showDeviceRadial(node, e)
  })
  graph.on('edge:contextmenu', ({ edge, e }: { edge: Edge; e: MouseEvent }) => {
    if (props.connectMode) return
    e?.preventDefault?.()
    hideTip()
    selectEdge(edge.id)
    showEdgeRadial(edge, e)
  })
  graph.on('blank:contextmenu', ({ e }: { e: MouseEvent }) => {
    e?.preventDefault?.()
    hideRadial()
  })
  graph.on('blank:mousedown', () => hideRadial())
  graph.on('scale', () => hideRadial())
  graph.on('translate', () => hideRadial())
  graph.on('node:change:position', () => {
    scheduleReplan()
  })
  graph.on('edge:mouseenter', ({ edge, e }: { edge: Edge; e: MouseEvent }) => {
    if (!graph) return
    graph.findViewByCell(edge)?.addClass('np-edge-hover')
    hoveredEdgeId = edge.id
    refreshEdgeEndMarks()
    const data = edge.getData() as LinkSpec | undefined
    if (data) showTip(edgeTipText(data), e)
  })
  graph.on('edge:mousemove', ({ edge, e }: { edge: Edge; e: MouseEvent }) => {
    const data = edge.getData() as LinkSpec | undefined
    if (data) showTip(edgeTipText(data), e)
  })
  graph.on('edge:mouseleave', ({ edge }: { edge: Edge }) => {
    if (!graph) return
    graph.findViewByCell(edge)?.removeClass('np-edge-hover')
    hoveredEdgeId = ''
    refreshEdgeEndMarks()
    hideTip()
  })
}

function onKeydown(e: KeyboardEvent) {
  const target = e.target as HTMLElement | null
  if (target) {
    const tag = target.tagName
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || target.isContentEditable) return
  }
  if (e.key === 'Escape' && radial.visible) {
    hideRadial()
    e.preventDefault()
    return
  }
  if (!(e.ctrlKey || e.metaKey)) return
  const key = e.key.toLowerCase()
  if (key === 'z' && !e.shiftKey) {
    if (history?.canUndo()) {
      e.preventDefault()
      history.undo()
    }
  } else if ((key === 'z' && e.shiftKey) || key === 'y') {
    if (history?.canRedo()) {
      e.preventDefault()
      history.redo()
    }
  }
}

function fit() {
  if (!graph) return
  graph.zoomToFit({ padding: 36, maxScale: 1.05 })
}

function zoomIn() {
  graph?.zoom(0.12)
}

function zoomOut() {
  graph?.zoom(-0.12)
}

function zoomReset() {
  graph?.zoomTo(1)
}

function getPositions(): PositionMap {
  const out: PositionMap = {}
  if (!graph) return out
  for (const node of graph.getNodes()) {
    const p = node.position()
    out[node.id] = { x: Math.round(p.x * 10) / 10, y: Math.round(p.y * 10) / 10 }
  }
  return out
}

function applyPositions(pos: PositionMap) {
  if (!graph) return
  graph.batchUpdate(() => {
    for (const node of graph!.getNodes()) {
      const p = pos[node.id]
      if (p && typeof p.x === 'number' && typeof p.y === 'number') node.position(p.x, p.y)
    }
  })
}

function autoLayout(direction: 'TB' | 'LR' = props.direction) {
  if (!graph) return
  const pos = layoutPositions(devices, links, direction)
  applyPositions(pos)
  scheduleReplan()
  history?.clean()
  requestAnimationFrame(() => fit())
}

function focusNode(id: string) {
  if (!graph) return
  const cell = graph.getCellById(id)
  if (!cell) return
  if (graph.zoom() < 0.85) graph.zoomTo(0.95)
  graph.centerCell(cell as Node)
}

function clearSelectionFromOutside() {
  clearSelection(true)
}

function exportPNG(name = 'port-topology.png') {
  if (!graph) return
  const dark = document.documentElement.classList.contains('dark')
  graph.exportPNG(name, {
    backgroundColor: dark ? '#0f172a' : '#f8fafc',
    padding: 24,
    copyStyles: true,
  })
}

function exportSVG(name = 'port-topology.svg') {
  if (!graph) return
  graph.exportSVG(name, { preserveDimensions: true, copyStyles: true })
}

function clearConnectHover() {
  if (connectHoverEl) connectHoverEl.classList.remove('is-connect-target')
  connectHoverEl = null
}

function endConnectDrag() {
  connectSource = null
  dragLine.active = false
  clearConnectHover()
  window.removeEventListener('pointermove', onConnectMove)
  window.removeEventListener('pointerup', onConnectUp)
  window.removeEventListener('mousemove', onConnectMove as any)
  window.removeEventListener('mouseup', onConnectUp as any)
}

interface PortEndpoint {
  nodeId: string
  portKey: string
  el: HTMLElement
  rect: DOMRect
}

function resolveEndpoint(el: Element | null): PortEndpoint | null {
  if (!el) return null
  const slot = (el as HTMLElement).closest?.('.np-port-slot') as HTMLElement | null
  if (slot) {
    const dev = slot.closest('.np-device') as HTMLElement | null
    const nodeId = dev?.dataset.nodeId || ''
    const portKey = slot.dataset.key || ''
    if (!nodeId || !portKey) return null
    return { nodeId, portKey, el: slot, rect: slot.getBoundingClientRect() }
  }
  // X6 端口圆点（SVG）：<g class="x6-port" port="p3"> / <circle class="x6-port-body" port="p3">
  const portNode = el.closest?.('.x6-port-body, .x6-port') as Element | null
  if (portNode) {
    const x6Node = portNode.closest('.x6-node') as HTMLElement | null
    const nodeId = x6Node?.getAttribute('data-cell-id') || ''
    const portId = portNode.getAttribute('port') || (portNode.closest('[port]')?.getAttribute('port') || '')
    const spec = deviceMap[nodeId]
    const p = spec?.ports.find((x) => x.portId === portId)
    if (!spec || !p) return null
    const slotEl = x6Node?.querySelector(`.np-port-slot[data-key="${CSS.escape(p.key)}"]`) as HTMLElement | null
    const target = slotEl || (portNode as HTMLElement)
    return {
      nodeId, portKey: p.key, el: target,
      rect: (portNode.querySelector('.x6-port-body') || portNode).getBoundingClientRect(),
    }
  }
  return null
}

function endpointAt(clientX: number, clientY: number): PortEndpoint | null {
  return resolveEndpoint(document.elementFromPoint(clientX, clientY))
}

function onConnectMove(ev: PointerEvent) {
  if (!connectSource || !wrapRef.value) return
  ev.preventDefault()
  const rect = wrapRef.value.getBoundingClientRect()
  dragLine.x2 = ev.clientX - rect.left
  dragLine.y2 = ev.clientY - rect.top
  const ep = endpointAt(ev.clientX, ev.clientY)
  const valid = ep && ep.el !== connectSource.el && ep.nodeId !== connectSource.nodeId
  clearConnectHover()
  if (valid && ep) {
    connectHoverEl = ep.el
    ep.el.classList.add('is-connect-target')
  }
}

function onConnectUp(ev: PointerEvent) {
  if (!connectSource) return
  ev.preventDefault()
  const src = connectSource
  const ep = endpointAt(ev.clientX, ev.clientY)
  endConnectDrag()
  if (!ep || ep.el === src.el) return
  if (ep.nodeId === src.nodeId) {
    emit('connect-request', { source: { id: '', ip: '', label: '', portKey: '__same__', portName: '' }, target: { id: '', ip: '', label: '', portKey: '', portName: '' } })
    return
  }
  const sSpec = deviceMap[src.nodeId]
  const tSpec = deviceMap[ep.nodeId]
  const sPort = sSpec?.portByKey[src.portKey]
  const tPort = tSpec?.portByKey[ep.portKey]
  if (!sSpec || !tSpec || !sPort || !tPort) return
  emit('connect-request', {
    source: { id: src.nodeId, ip: sSpec.ip, label: sSpec.label, portKey: src.portKey, portName: sPort.name },
    target: { id: ep.nodeId, ip: tSpec.ip, label: tSpec.label, portKey: ep.portKey, portName: tPort.name },
  })
}

function onConnectDown(ev: Event) {
  if (!props.connectMode || !wrapRef.value) return
  hideRadial()
  const target = ev.target as Element | null
  const ep = resolveEndpoint(target)
  if (!ep) return
  ev.preventDefault()
  ev.stopPropagation()
  if (typeof (ev as Event).stopImmediatePropagation === 'function') ev.stopImmediatePropagation()
  const rect = wrapRef.value.getBoundingClientRect()
  const sr = ep.rect
  connectSource = { nodeId: ep.nodeId, portKey: ep.portKey, el: ep.el }
  dragLine.x1 = sr.left + sr.width / 2 - rect.left
  dragLine.y1 = sr.top + sr.height / 2 - rect.top
  dragLine.x2 = dragLine.x1
  dragLine.y2 = dragLine.y1
  dragLine.active = true
  // 同时阻止 X6 把端口上的按压缩成设备拖拽
  window.addEventListener('pointermove', onConnectMove)
  window.addEventListener('pointerup', onConnectUp)
  window.addEventListener('mousemove', onConnectMove as any)
  window.addEventListener('mouseup', onConnectUp as any)
}

function disposeGraph() {
  endConnectDrag()
  hideRadial()
  hideTip()
  hoveredEdgeId = ''
  routePlan = {}
  if (graph) {
    graph.dispose()
    graph = null
  }
  if (minimapRef.value) minimapRef.value.innerHTML = ''
  history = null
}

function initGraph() {
  if (!containerRef.value) return
  ensureDeviceShape()
  ensureRouter()
  disposeGraph()

  const model = buildTopologyModel(props.graph, props.wall)
  devices = model.devices
  deviceMap = model.deviceMap
  links = model.links

  const positions = layoutPositions(devices, links, props.direction)
  const saved = props.positions || {}
  for (const d of devices) {
    const p = saved[d.id]
    if (p && typeof p.x === 'number' && typeof p.y === 'number') positions[d.id] = { x: p.x, y: p.y }
  }

  graph = new Graph({
    container: containerRef.value,
    autoResize: true,
    background: { color: 'transparent' },
    grid: { visible: true, size: 16, type: 'dot', args: { color: 'rgba(148,163,184,0.38)', thickness: 1 } },
    panning: { enabled: true, modifiers: null, eventTypes: ['leftMouseDown'] },
    mousewheel: { enabled: true, modifiers: null, zoomAtMousePosition: true, factor: 1.1, minScale: 0.2, maxScale: 2.5 },
    interacting: {
      // 手工连线模式下禁用节点拖拽，避免在端口上按下时拖动整台设备
      nodeMovable: !props.connectMode,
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

  history = new History({ enabled: true })
  graph.use(history)
  graph.use(new Snapline({ enabled: true }))
  graph.use(new Export())
  graph.batchUpdate(() => {
    for (const d of devices) {
      const p = positions[d.id] || { x: 0, y: 0 }
      graph!.addNode({
        id: d.id,
        shape: 'np-device',
        x: p.x,
        y: p.y,
        width: d.width,
        height: d.height,
        data: d,
        ports: buildPorts(d),
        zIndex: 10,
      })
    }
  })
  // 先对全部链路做一次全局走线规划，再创建边，保证不同链路的线段在通道内自动错开
  planRoutes(false)
  for (const l of links) {
    try {
      graph.addEdge({
        id: l.id,
        source: edgeAnchor(l.source, l.sourcePortId),
        target: edgeAnchor(l.target, l.targetPortId),
        router: { name: 'np-orth' },
        connector: { name: 'rounded', args: { radius: 6 } },
        zIndex: 1,
        attrs: buildEdgeAttrs(l),
        data: l,
      })
    } catch (err) {
      console.warn('[x6] 创建链路失败', l.id, l.source, l.sourcePortId, l.target, l.targetPortId, err)
    }
  }

  history.clean()
  bindEvents()
  applyHighlights()
  requestAnimationFrame(() => {
    fit()
    installMinimap()
    emit('ready')
  })
}

// 内容渲染完成后再挂载缩略图，确保缩略图能拿到完整的节点/链路模型
function installMinimap() {
  if (!graph || !minimapRef.value || minimapRef.value.childElementCount > 0) return
  graph.use(new MiniMap({
    container: minimapRef.value,
    width: 184,
    height: 124,
    padding: 8,
    scalable: true,
  }))
}

function searchNow() {
  const text = (props.search || '').trim().toLowerCase()
  if (selectedNodeId || selectedEdgeId) clearSelection()
  applyHighlights()
  if (!graph || !text) return { count: 0, label: '' }
  const hits = devices.filter((d) => deviceMatchesQuery(d, text))
  if (hits.length) focusNode(hits[0].id)
  return { count: hits.length, label: hits[0]?.label || '' }
}

watch(
  () => props.search,
  (q) => {
    const text = (q || '').trim().toLowerCase()
    if (text && (selectedNodeId || selectedEdgeId)) clearSelection()
    applyHighlights()
    if (!graph || !text) return
    const hit = devices.find((d) => deviceMatchesQuery(d, text))
    if (hit) focusNode(hit.id)
  },
)

watch(
  () => [props.pathNodeIds, props.pathEdgeIds],
  () => applyHighlights(),
  { deep: true },
)

function onWrapContextMenu(e: Event) {
  e.preventDefault()
}

onMounted(() => {
  window.addEventListener('keydown', onKeydown)
  window.addEventListener('pointerdown', onDocumentPointerDown, true)
  wrapRef.value?.addEventListener('contextmenu', onWrapContextMenu)
  wrapRef.value?.addEventListener('pointerdown', onConnectDown, true)
  wrapRef.value?.addEventListener('mousedown', onConnectDown, true)
  initGraph()
})

watch(
  () => props.connectMode,
  (val) => {
    if (!val) endConnectDrag()
    if (graph) {
      const interacting = (graph.options as any).interacting
      if (interacting) interacting.nodeMovable = !val
    }
  },
)

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
  window.removeEventListener('pointerdown', onDocumentPointerDown, true)
  wrapRef.value?.removeEventListener('contextmenu', onWrapContextMenu)
  wrapRef.value?.removeEventListener('pointerdown', onConnectDown, true)
  wrapRef.value?.removeEventListener('mousedown', onConnectDown, true)
  endConnectDrag()
  disposeGraph()
})

function selectEdgeById(edgeId: string) {
  if (!graph || !edgeId) return
  if (!graph.getCellById(edgeId)) return
  selectEdge(edgeId)
}

function undo() {
  if (history?.canUndo()) {
    history.undo()
    scheduleReplan()
  }
}

function redo() {
  if (history?.canRedo()) {
    history.redo()
    scheduleReplan()
  }
}

defineExpose({
  fit,
  zoomIn,
  zoomOut,
  zoomReset,
  autoLayout,
  searchNow,
  getPositions,
  clearSelection: clearSelectionFromOutside,
  focusNode,
  selectNodeById: selectNode,
  selectEdgeById,
  undo,
  redo,
  exportPNG,
  exportSVG,
})
</script>
