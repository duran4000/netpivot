<template>
  <div class="guide-view">
    <div class="guide-toolbar card card-pad">
      <div class="gt-title">
        <b>导览视图</b>
        <span class="muted">按核心 / 汇聚 / 接入分区聚合展示；滚轮缩放、空白处拖拽平移</span>
      </div>
      <div class="flex1"></div>
      <el-button size="small" :icon="Refresh" :loading="loading" @click="loadData">刷新</el-button>
      <el-button size="small" @click="zoomOut">−</el-button>
      <span class="zoom-val">{{ Math.round(zoom * 100) }}%</span>
      <el-button size="small" @click="zoomIn">+</el-button>
      <el-button size="small" @click="fitView">适应</el-button>
      <el-button size="small" :icon="Download" @click="downloadSvg">导出 SVG</el-button>
      <el-button size="small" :icon="Picture" @click="downloadPng">导出 PNG</el-button>
    </div>

    <div
      v-loading="loading"
      class="guide-stage card"
      ref="stageRef"
      @wheel.prevent="onWheel"
      @mousedown="onStageMouseDown"
    >
      <template v-if="layout">
        <div class="guide-paper" :style="{ width: (layout.width * zoom) + 'px', height: (layout.height * zoom) + 'px' }">
          <svg
            ref="svgRef"
            xmlns="http://www.w3.org/2000/svg"
            :viewBox="`0 0 ${layout.width} ${layout.height}`"
            width="100%"
            height="100%"
            class="guide-svg"
            font-family="'PingFang SC', 'Microsoft YaHei', 'Segoe UI', sans-serif"
          >
            <defs>
              <linearGradient id="tg-bg" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0%" stop-color="#061222" />
                <stop offset="55%" stop-color="#081a2f" />
                <stop offset="100%" stop-color="#0b1628" />
              </linearGradient>
              <radialGradient id="tg-glow" cx="50%" cy="0%" r="80%">
                <stop offset="0%" stop-color="#0e7490" stop-opacity="0.28" />
                <stop offset="100%" stop-color="#0e7490" stop-opacity="0" />
              </radialGradient>
              <filter id="tg-shadow" x="-20%" y="-20%" width="140%" height="140%">
                <feDropShadow dx="0" dy="3" stdDeviation="5" flood-color="#020617" flood-opacity="0.55" />
              </filter>
            </defs>

            <rect x="0" y="0" :width="layout.width" :height="layout.height" rx="10" fill="url(#tg-bg)" @click="onBgClick" />
            <rect x="0" y="0" :width="layout.width" :height="layout.height * 0.55" rx="10" fill="url(#tg-glow)" pointer-events="none" />

            <!-- 标题 -->
            <g>
              <text :x="layout.marginX" y="48" fill="#e6f7ff" font-size="28" font-weight="700" letter-spacing="1">全网拓扑 / 分区导览</text>
              <text :x="layout.marginX" y="80" fill="#8fb8d8" font-size="14">{{ layout.subtitle }}</text>
              <text :x="layout.width - layout.marginX" y="45" fill="#3ee6d8" font-size="17" font-weight="600" text-anchor="end">{{ layout.statsText }}</text>
              <text :x="layout.width - layout.marginX" y="74" fill="#6f95b5" font-size="12" text-anchor="end">点击设备可查看详情 · 小图标代表 1 台设备</text>
              <line :x1="layout.marginX" y1="100" :x2="layout.width - layout.marginX" y2="100" stroke="#1e3a55" stroke-width="1" />
            </g>

            <!-- 核心/汇聚层卡片 -->
            <g
              v-for="c in layout.cores"
              :key="'core-' + c.node.id"
              class="tg-clickable"
              @click.stop="selectNode(c.node)"
            >
              <title>{{ c.node.label || c.node.ip }} {{ c.node.ip }}</title>
              <rect
                :x="c.x" :y="c.y" :width="c.w" :height="c.h" rx="9"
                :fill="selectedId === c.node.id ? '#12324f' : '#0f2438'"
                :stroke="c.color" :stroke-width="selectedId === c.node.id ? 2.2 : 1.4"
                filter="url(#tg-shadow)"
              />
              <g :transform="`translate(${c.x + 16}, ${c.y + 20})`">
                <rect x="0" y="0" width="32" height="22" rx="4" :fill="c.color" fill-opacity="0.2" :stroke="c.color" stroke-width="1.2" />
                <rect v-for="(slot, si) in slots" :key="si" :x="slot.x" :y="slot.y" width="5" height="4" rx="1" :fill="c.color" />
              </g>
              <text
                v-for="(ln, li) in c.nameLines" :key="li"
                :x="c.x + 58" :y="c.y + 29 + li * 18"
                fill="#f1f8ff" font-size="13.5" font-weight="700"
              >{{ ln }}</text>
              <text :x="c.x + 58" :y="c.y + 66" fill="#7dd3fc" font-size="12.5" font-family="ui-monospace, Consolas, monospace">{{ c.node.ip || '-' }}</text>
              <text :x="c.x + c.w - 12" :y="c.y + 66" fill="#7f9db8" font-size="10.5" text-anchor="end">{{ roleLabel(c.node.role) }}</text>
            </g>

            <!-- 顶层设备之间的互联链路 -->
            <g v-for="(l, i) in layout.tierLinks" :key="'tl-' + i">
              <path :d="l.path" fill="none" stroke="#5eead4" stroke-width="1.8" stroke-linecap="round" />
              <text v-if="l.label" :x="l.labelX" :y="l.labelY" fill="#8fb8d8" font-size="11.5" text-anchor="middle">{{ l.label }}</text>
            </g>

            <!-- 核心到汇聚的彩色总线 -->
            <g v-for="(bus, i) in layout.buses" :key="'bus-' + i">
              <path :d="bus.trunk" fill="none" :stroke="bus.color" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" opacity="0.92" />
              <g v-for="(br, bi) in bus.branches" :key="bi">
                <line :x1="br.x1" :y1="br.y" :x2="br.x2" :y2="br.y" :stroke="bus.color" stroke-width="1.8" />
                <circle :cx="br.x1" :cy="br.y" r="3.2" :fill="bus.color" />
                <circle :cx="br.x2" :cy="br.y" r="2.6" :fill="bus.color" />
              </g>
            </g>

            <!-- 汇聚 + 接入设备行 -->
            <g v-for="(row, ri) in layout.rows" :key="'row-' + ri">
              <!-- 汇聚卡片 -->
              <g v-if="row.node" class="tg-clickable" @click.stop="selectNode(row.node)">
                <title>{{ row.node.label || row.node.ip }} {{ row.node.ip }}</title>
                <rect
                  :x="row.x" :y="row.y" :width="row.w" :height="row.h" rx="8"
                  :fill="selectedId === row.node.id ? '#12324f' : '#0f2438'"
                  :stroke="row.color" :stroke-width="selectedId === row.node.id ? 2.2 : 1.3"
                />
                <g :transform="`translate(${row.x + 14}, ${row.y + 20})`">
                  <rect x="0" y="0" width="28" height="20" rx="4" :fill="row.color" fill-opacity="0.18" :stroke="row.color" stroke-width="1.1" />
                  <rect v-for="(slot, si) in slots" :key="si" :x="slot.x * 0.88" :y="slot.y * 0.88" width="4.4" height="3.6" rx="1" :fill="row.color" />
                </g>
                <text :x="row.x + 52" :y="row.y + 26" fill="#f1f8ff" font-size="14.5" font-weight="700">{{ truncatePx(row.node.label || row.node.ip, 148) }}</text>
                <text :x="row.x + 52" :y="row.y + 45" fill="#7dd3fc" font-size="12" font-family="ui-monospace, Consolas, monospace">{{ row.node.ip || '-' }}</text>
              </g>
              <g v-else>
                <rect :x="row.x" :y="row.y" :width="row.w" :height="row.h" rx="8" fill="#0d1f33" stroke="#475569" stroke-width="1.2" stroke-dasharray="5 4" />
                <text :x="row.x + 18" :y="row.y + 27" fill="#cbd5e1" font-size="14.5" font-weight="700">{{ truncatePx(row.groupLabel, 176) }}</text>
                <text :x="row.x + 18" :y="row.y + 46" fill="#7f9db8" font-size="11.5">{{ row.groupSub || '未归属到汇聚的设备' }}</text>
              </g>

              <!-- 汇聚到接入图标的支线 -->
              <g v-if="row.children.length">
                <path :d="row.trunkPath" fill="none" :stroke="row.color" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" opacity="0.9" />
                <g v-for="(ln, li) in row.rails" :key="'ln-' + li">
                  <line :x1="ln.x1" :y1="ln.y" :x2="ln.x2" :y2="ln.y" :stroke="row.color" stroke-width="1.6" />
                  <line
                    v-for="(d, di) in ln.drops" :key="'d-' + di"
                    :x1="d.x" :y1="ln.y" :x2="d.x" :y2="d.y2"
                    :stroke="row.color" stroke-width="1.4"
                  />
                </g>
              </g>

              <!-- 接入设备小图标 -->
              <g
                v-for="ic in row.children"
                :key="ic.node.id"
                class="tg-clickable"
                @click.stop="selectNode(ic.node)"
              >
                <title>{{ ic.node.label || ic.node.ip }} {{ ic.node.ip }}{{ ic.node.managed === false ? '（未纳管）' : '' }}</title>
                <rect
                  :x="ic.x" :y="ic.y" width="30" height="22" rx="4"
                  :fill="ic.fill"
                  :stroke="ic.node.managed === false ? '#64748b' : row.color"
                  :stroke-width="selectedId === ic.node.id ? 2.2 : 1.1"
                  :stroke-dasharray="ic.node.managed === false ? '3 2' : ''"
                />
                <rect
                  v-for="(slot, si) in slots" :key="si"
                  :x="ic.x + slot.x * 0.86 + 1.2" :y="ic.y + slot.y * 0.86 + 1.4"
                  width="4.2" height="3.4" rx="0.8"
                  :fill="ic.node.managed === false ? '#64748b' : row.color"
                />
              </g>

              <!-- 台数 -->
              <text
                :x="row.countX" :y="row.y + 36"
                :fill="row.color" font-size="23" font-weight="700" text-anchor="start"
              >{{ row.children.length }}</text>
              <text :x="row.countX" :y="row.y + 53" fill="#6f95b5" font-size="10.5" text-anchor="start">台</text>
            </g>

            <!-- 页脚图例 -->
            <g>
              <line :x1="layout.marginX" :y1="layout.height - 54" :x2="layout.width - layout.marginX" :y2="layout.height - 54" stroke="#1e3a55" stroke-width="1" />
              <g v-for="(c, i) in layout.cores" :key="'lg-' + i">
                <line :x1="layout.marginX + i * 190" :y1="layout.height - 29" :x2="layout.marginX + 34 + i * 190" :y2="layout.height - 29" :stroke="c.color" stroke-width="2.4" />
                <text :x="layout.marginX + 42 + i * 190" :y="layout.height - 25" fill="#8fb8d8" font-size="11.5">{{ truncate(c.node.label || c.node.ip, 18) }}</text>
              </g>
              <text :x="layout.width - layout.marginX" :y="layout.height - 25" fill="#6f95b5" font-size="11.5" text-anchor="end">小图标代表接入设备，连线颜色对应所属核心/分区</text>
            </g>
          </svg>
        </div>
      </template>
      <el-empty v-else-if="!loading" description="当前网络暂无拓扑数据，请先解析该网络的快照" :image-size="78" />
    </div>

    <div v-if="selectedNode" class="guide-selected card">
      <div class="gs-main">
        <b>{{ selectedNode.label || selectedNode.ip || selectedNode.id }}</b>
        <span class="mono">{{ selectedNode.ip || '-' }}</span>
        <el-tag size="small" effect="plain">{{ roleLabel(selectedNode.role) }}</el-tag>
        <el-tag v-if="selectedNode.managed === false" size="small" type="info" effect="plain">未纳管</el-tag>
      </div>
      <div class="flex1"></div>
      <el-button v-if="selectedNode.ip" size="small" @click="openSnap('text')">查看快照文本</el-button>
      <el-button v-if="selectedNode.ip" size="small" @click="openSnap('parsed')">查看解析信息</el-button>
      <el-button size="small" text @click="selectedId = ''">关闭</el-button>
    </div>

    <DeviceSnapshotDialog
      v-model="snap.visible"
      :network="network"
      :ip="snap.ip"
      :label="snap.label"
      :initial-tab="snap.tab"
    />
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { Refresh, Download, Picture } from '@element-plus/icons-vue'
import DeviceSnapshotDialog from '../components/DeviceSnapshotDialog.vue'
import { get, ROLE_COLORS } from '../api'
import { appState, refreshOverview, setCurrentNetwork } from '../store'

const network = ref(appState.currentNetwork || '')
const graph = ref(null)
const loading = ref(false)
const zoom = ref(1)
const stageRef = ref(null)
const svgRef = ref(null)
const selectedId = ref('')
const snap = reactive({ visible: false, ip: '', label: '', tab: 'parsed' })

let loadSeq = 0

const slots = [
  { x: 5, y: 5 }, { x: 12, y: 5 }, { x: 19, y: 5 },
  { x: 5, y: 12 }, { x: 12, y: 12 }, { x: 19, y: 12 },
]

const TIER_ROLES = new Set(['core', 'router', 'firewall'])
const CORE_COLORS = ['#22d3ee', '#60a5fa', '#34d399', '#fbbf24', '#c084fc', '#fb7185']

const ROLE_TEXT = {
  core: '核心', router: '路由', firewall: '防火墙', aggregation: '汇聚',
  server: '服务器', access: '接入', terminal: '终端', unknown: '未知',
}
function roleLabel(role) {
  return ROLE_TEXT[role] || role || '设备'
}

function truncate(text, max = 18) {
  const s = String(text || '')
  if (s.length <= max) return s
  return `${s.slice(0, max - 1)}…`
}

function charPx(ch) {
  return ch.charCodeAt(0) > 255 ? 12.5 : 7
}
function textPx(s) {
  let w = 0
  for (const ch of String(s || '')) w += charPx(ch)
  return w
}
function truncatePx(text, maxPx) {
  const s = String(text || '')
  if (textPx(s) <= maxPx) return s
  let out = ''
  let w = 0
  for (const ch of s) {
    const cw = charPx(ch)
    if (w + cw + 7 > maxPx) break
    out += ch
    w += cw
  }
  return `${out}…`
}
function wrapLinesPx(text, maxPx, maxLines = 2) {
  const s = String(text || '')
  const lines = []
  let cur = ''
  let curW = 0
  let consumed = 0
  for (const ch of s) {
    const cw = charPx(ch)
    if (cur && curW + cw > maxPx) {
      if (lines.length + 1 >= maxLines) break
      lines.push(cur)
      cur = ''
      curW = 0
    }
    cur += ch
    curW += cw
    consumed += ch.length
  }
  if (cur && lines.length < maxLines) lines.push(cur)
  if (consumed < s.length && lines.length) {
    lines[lines.length - 1] = truncatePx(`${lines[lines.length - 1]}…`, maxPx)
  }
  return lines.length ? lines : ['']
}

const selectedNode = computed(() => {
  if (!selectedId.value || !graph.value) return null
  return (graph.value.nodes || []).find((n) => n.id === selectedId.value) || null
})

function selectNode(node) {
  selectedId.value = node?.id || ''
}

function openSnap(tab) {
  const n = selectedNode.value
  if (!n?.ip) return
  snap.ip = n.ip
  snap.label = n.label || n.ip
  snap.tab = tab === 'text' ? 'text' : 'parsed'
  snap.visible = true
}

function computeLayout(data, netName = '') {
  if (!data) return null
  const allNodes = data.nodes || []
  const allEdges = data.edges || []
  if (!allNodes.length) return null

  const nodeById = new Map(allNodes.map((n) => [n.id, n]))
  const adj = new Map()
  const addAdj = (a, b) => {
    if (!adj.has(a)) adj.set(a, [])
    adj.get(a).push(b)
  }
  for (const e of allEdges) {
    if (nodeById.has(e.source) && nodeById.has(e.target)) {
      addAdj(e.source, e.target)
      addAdj(e.target, e.source)
    }
  }

  let cores = allNodes.filter((n) => TIER_ROLES.has(n.role))
  if (!cores.length) {
    cores = [...allNodes]
      .sort((a, b) => (adj.get(b.id)?.length || 0) - (adj.get(a.id)?.length || 0))
      .slice(0, Math.min(2, allNodes.length))
  }
  cores = cores.slice(0, 6)
  const coreIds = new Set(cores.map((n) => n.id))
  const colorOfCore = new Map(cores.map((n, i) => [n.id, CORE_COLORS[i % CORE_COLORS.length]]))

  let aggs = allNodes.filter((n) => n.role === 'aggregation' && !coreIds.has(n.id))
  const aggIds = new Set(aggs.map((n) => n.id))

  // 其余设备按 LLDP 邻接归属到汇聚；没有汇聚邻居的归入未分组
  const assigned = new Map() // aggId -> node[]
  for (const a of aggs) assigned.set(a.id, [])
  const leftovers = []
  const otherNodes = allNodes.filter((n) => !coreIds.has(n.id) && !aggIds.has(n.id))
  for (const n of otherNodes) {
    const neighbors = adj.get(n.id) || []
    const aggN = neighbors.find((id) => aggIds.has(id))
    if (aggN) {
      assigned.get(aggN).push(n)
    } else {
      const coreN = neighbors.find((id) => coreIds.has(id))
      if (coreN) {
        // 直连核心但没有汇聚的设备，归入对应核心的直属分组，用伪分汇聚展示
        leftovers.push({ node: n, coreId: coreN })
      } else {
        leftovers.push({ node: n, coreId: '' })
      }
    }
  }

  const ungrouped = leftovers.filter((x) => !x.coreId).map((x) => x.node)
  const directByCore = new Map()
  for (const x of leftovers) {
    if (!x.coreId) continue
    if (!directByCore.has(x.coreId)) directByCore.set(x.coreId, [])
    directByCore.get(x.coreId).push(x.node)
  }
  const directGroups = [...directByCore.entries()].map(([cid, nodes], idx, arr) => ({
    coreId: cid,
    label: arr.length > 1 ? `核心直连设备 ${idx + 1}` : '核心直连设备',
    sub: '仅直连核心、未经过汇聚的设备',
    nodes,
  }))

  // 汇聚分组按名称自然排序，直连/未分组放在最后，避免顺序看起来随机
  const rowsRaw = aggs
    .map((a) => {
      const neighbors = adj.get(a.id) || []
      const coreId = cores.find((c) => neighbors.includes(c.id))?.id || cores[0]?.id || ''
      return { node: a, groupLabel: '', groupSub: '', coreId, color: colorOfCore.get(coreId) || '#22d3ee', children: assigned.get(a.id) || [] }
    })
    .sort((a, b) => String(a.node.label || a.node.ip || '').localeCompare(String(b.node.label || b.node.ip || ''), 'zh', { numeric: true }))
  for (const g of directGroups) {
    rowsRaw.push({
      node: null, groupLabel: g.label, groupSub: g.sub, coreId: g.coreId,
      color: colorOfCore.get(g.coreId) || '#22d3ee', children: g.nodes,
    })
  }
  if (ungrouped.length) {
    rowsRaw.push({
      node: null, groupLabel: '未分组设备', groupSub: '未识别到核心/汇聚归属的设备',
      coreId: cores[0]?.id || '', color: '#94a3b8', children: ungrouped,
    })
  }

  const maxChildren = Math.max(1, ...rowsRaw.map((r) => r.children.length))
  const maxCols = Math.min(16, maxChildren)
  const iconW = 30
  const iconH = 22
  const minGapX = 16
  const marginX = 48
  const aggX = 64
  const aggW = 220
  const aggH = 62
  const accessStartX = aggX + aggW + 50
  const baseCountX = accessStartX + maxCols * (iconW + minGapX) - minGapX + 22
  let width = Math.max(1080, baseCountX + 78 + marginX)
  const tierCardW = 250
  const tierCardH = 78
  const tierGap = 24
  const tierTotalW = cores.length * tierCardW + Math.max(0, cores.length - 1) * tierGap
  width = Math.max(width, tierTotalW + marginX * 2)
  const tierY = 120
  const tierStartX = Math.max(marginX, (width - tierTotalW) / 2)
  const coreCards = cores.map((n, i) => ({
    node: n,
    x: tierStartX + i * (tierCardW + tierGap),
    y: tierY,
    w: tierCardW,
    h: tierCardH,
    color: colorOfCore.get(n.id),
    nameLines: wrapLinesPx(n.label || n.ip || n.id, 170, 2),
  }))
  const coreBox = new Map(coreCards.map((c) => [c.node.id, c]))

  // 接入图标在可用宽度内均匀铺开，右侧台数对齐到画布右缘
  const countX = width - marginX - 46
  const iconSpan = Math.max(0, countX - 22 - accessStartX - iconW)
  const iconStep = maxCols > 1
    ? Math.max(iconW + minGapX, Math.min(76, Math.floor(iconSpan / (maxCols - 1))))
    : iconW + minGapX

  // 顶层设备之间的连线
  const tierLinks = []
  const seenTierPairs = new Set()
  for (const e of allEdges) {
    if (!coreIds.has(e.source) || !coreIds.has(e.target)) continue
    const a = coreBox.get(e.source)
    const b = coreBox.get(e.target)
    if (!a || !b) continue
    const [left, right] = a.x <= b.x ? [a, b] : [b, a]
    const key = `${left.node.id}|${right.node.id}`
    if (seenTierPairs.has(key)) continue
    seenTierPairs.add(key)
    const x1 = left.x + left.w
    const y1 = left.y + left.h / 2
    const x2 = right.x
    const y2 = right.y + right.h / 2
    const midX = (x1 + x2) / 2
    tierLinks.push({
      path: `M ${x1} ${y1} C ${midX} ${y1 - 46}, ${midX} ${y2 - 46}, ${x2} ${y2}`,
      label: '互联',
      labelX: midX,
      labelY: tierY - 8,
    })
  }

  // 汇聚行布局
  const railBase = tierY + tierCardH + 26 + Math.max(1, cores.length) * 9 + 14
  let cursorY = railBase
  const rows = rowsRaw.map((r) => {
    const count = r.children.length
    const lines = Math.max(1, Math.ceil(count / maxCols))
    const rowH = Math.max(78, 22 + lines * iconH + (lines - 1) * 16 + 18)
    const y = cursorY
    cursorY += rowH + 14

    const trunkX = aggX + aggW + 18
    const rails = []
    const children = []
    for (let line = 0; line < lines; line += 1) {
      const chunk = r.children.slice(line * maxCols, (line + 1) * maxCols)
      const railY = y + 8 + line * (iconH + 16)
      const iconTop = railY + 14
      const firstX = accessStartX
      const lastCenter = firstX + Math.max(0, chunk.length - 1) * iconStep + iconW / 2
      rails.push({
        x1: trunkX,
        x2: lastCenter,
        y: railY,
        drops: chunk.map((_, idx) => ({
          x: firstX + idx * iconStep + iconW / 2,
          y2: iconTop,
        })),
      })
      chunk.forEach((n, idx) => {
        children.push({
          node: n,
          x: firstX + idx * iconStep,
          y: iconTop,
          fill: '#0a2436',
        })
      })
    }
    const trunkPath = count
      ? `M ${aggX + aggW} ${y + aggH / 2} H ${trunkX} V ${rails[rails.length - 1].y}`
      : ''
    return {
      ...r,
      x: aggX,
      y,
      w: aggW,
      h: aggH,
      countX,
      trunkPath,
      rails,
      children,
    }
  })

  // 核心到汇聚的彩色总线
  const aggRowByCore = new Map()
  for (const r of rows) {
    if (!r.node) continue
    const cid = r.coreId || cores[0]?.id
    if (!aggRowByCore.has(cid)) aggRowByCore.set(cid, [])
    aggRowByCore.get(cid).push(r)
  }
  const buses = []
  cores.forEach((c, i) => {
    const related = aggRowByCore.get(c.id) || []
    if (!related.length) return
    const card = coreBox.get(c.id)
    const busX = 16 + i * 11
    const railY = tierY + tierCardH + 22 + i * 8
    const lastY = Math.max(...related.map((r) => r.y + r.h / 2))
    const startX = card ? card.x + card.w / 2 : marginX
    const startY = tierY + tierCardH
    const color = colorOfCore.get(c.id) || '#22d3ee'
    buses.push({
      color,
      trunk: `M ${startX} ${startY} V ${railY} H ${busX} V ${lastY}`,
      branches: related.map((r) => ({
        x1: busX,
        x2: r.x,
        y: r.y + r.h / 2,
      })),
    })
  })

  const aggCount = aggs.length
  const accessCount = allNodes.filter((n) => !coreIds.has(n.id) && !aggIds.has(n.id)).length
  const subtitleParts = [
    netName ? `网络：${netName}` : '',
    `核心层 ${cores.length} 台`,
    `汇聚层 ${aggCount} 台`,
    `接入/其他 ${accessCount} 台`,
  ].filter(Boolean)
  const height = cursorY + 78

  return {
    width,
    height,
    marginX,
    cores: coreCards,
    tierLinks,
    buses,
    rows,
    subtitle: subtitleParts.join(' · '),
    statsText: `${allNodes.length} 台 · ${allEdges.length} 条链路`,
  }
}

const layout = computed(() => computeLayout(graph.value, network.value))

async function loadData() {
  if (!network.value) return
  const seq = ++loadSeq
  loading.value = true
  try {
    const data = await get(`/api/topology/${encodeURIComponent(network.value)}`)
    if (seq !== loadSeq) return
    graph.value = data
    selectedId.value = ''
    await nextTick()
    setTimeout(() => fitView(), 80)
  } catch (e) {
    if (seq !== loadSeq) return
    ElMessage.error(e.message || '加载拓扑失败')
    graph.value = null
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

function fitView() {
  const stage = stageRef.value
  const l = layout.value
  if (!stage || !l) return
  const availW = Math.max(320, stage.clientWidth - 28)
  const availH = Math.max(260, stage.clientHeight - 28)
  const scale = Math.min(availW / l.width, availH / l.height)
  zoom.value = Math.max(0.35, Math.min(1.35, Math.round(scale * 100) / 100))
}

function zoomIn() {
  zoom.value = Math.min(2.4, Math.round((zoom.value + 0.1) * 100) / 100)
}
function zoomOut() {
  zoom.value = Math.max(0.3, Math.round((zoom.value - 0.1) * 100) / 100)
}

function onWheel(e) {
  const stage = stageRef.value
  if (!stage) return
  const old = zoom.value
  const factor = e.deltaY > 0 ? 0.9 : 1.1
  const next = Math.max(0.3, Math.min(2.4, Math.round(old * factor * 100) / 100))
  if (next === old) return
  const rect = stage.getBoundingClientRect()
  const px = e.clientX - rect.left
  const py = e.clientY - rect.top
  const contentX = stage.scrollLeft + px
  const contentY = stage.scrollTop + py
  const ratio = next / old
  zoom.value = next
  nextTick(() => {
    stage.scrollLeft = Math.max(0, contentX * ratio - px)
    stage.scrollTop = Math.max(0, contentY * ratio - py)
  })
}

let panDrag = null
let panMoved = false

function onStageMouseDown(e) {
  if (e.button !== 0) return
  const stage = stageRef.value
  if (!stage) return
  const target = e.target
  if (target && typeof target.closest === 'function' && target.closest('.tg-clickable')) return
  panDrag = { x: e.clientX, y: e.clientY, left: stage.scrollLeft, top: stage.scrollTop }
  panMoved = false
  window.addEventListener('mousemove', onStageMouseMove)
  window.addEventListener('mouseup', onStageMouseUp)
}

function onStageMouseMove(e) {
  if (!panDrag || !stageRef.value) return
  const dx = e.clientX - panDrag.x
  const dy = e.clientY - panDrag.y
  if (!panMoved && (Math.abs(dx) > 3 || Math.abs(dy) > 3)) {
    panMoved = true
    stageRef.value.style.cursor = 'grabbing'
  }
  if (!panMoved) return
  stageRef.value.scrollLeft = panDrag.left - dx
  stageRef.value.scrollTop = panDrag.top - dy
}

function onStageMouseUp() {
  if (panDrag && stageRef.value) stageRef.value.style.cursor = ''
  panDrag = null
  window.removeEventListener('mousemove', onStageMouseMove)
  window.removeEventListener('mouseup', onStageMouseUp)
  setTimeout(() => { panMoved = false }, 0)
}

function onBgClick() {
  if (panMoved) return
  selectedId.value = ''
}

function serializeSvg() {
  if (!svgRef.value || !layout.value) return ''
  const clone = svgRef.value.cloneNode(true)
  clone.setAttribute('xmlns', 'http://www.w3.org/2000/svg')
  clone.setAttribute('width', String(layout.value.width))
  clone.setAttribute('height', String(layout.value.height))
  clone.setAttribute('viewBox', `0 0 ${layout.value.width} ${layout.value.height}`)
  return new XMLSerializer().serializeToString(clone)
}

function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

function safeName() {
  return String(network.value || 'network').replace(/[\\/:*?"<>|]/g, '_')
}

function downloadSvg() {
  const svg = serializeSvg()
  if (!svg) return
  downloadBlob(new Blob([svg], { type: 'image/svg+xml;charset=utf-8' }), `${safeName()}_导览拓扑.svg`)
}

async function downloadPng() {
  const svg = serializeSvg()
  const l = layout.value
  if (!svg || !l) return
  try {
    const img = new Image()
    const svgBlob = new Blob([svg], { type: 'image/svg+xml;charset=utf-8' })
    const url = URL.createObjectURL(svgBlob)
    await new Promise((resolve, reject) => {
      img.onload = resolve
      img.onerror = reject
      img.src = url
    })
    const scale = 2
    const canvas = document.createElement('canvas')
    canvas.width = Math.round(l.width * scale)
    canvas.height = Math.round(l.height * scale)
    const ctx = canvas.getContext('2d')
    ctx.scale(scale, scale)
    ctx.drawImage(img, 0, 0, l.width, l.height)
    URL.revokeObjectURL(url)
    canvas.toBlob((blob) => {
      if (blob) downloadBlob(blob, `${safeName()}_导览拓扑.png`)
      else ElMessage.warning('PNG 导出失败')
    }, 'image/png')
  } catch (e) {
    ElMessage.error(`PNG 导出失败：${e.message || e}`)
  }
}

watch(
  () => appState.currentNetwork,
  (val) => {
    if (val && val !== network.value) {
      network.value = val
      loadData()
    }
  },
)

watch(layout, () => {
  nextTick(() => setTimeout(() => fitView(), 80))
})

onMounted(async () => {
  if (!appState.networks.length) {
    try { await refreshOverview() } catch { /* ignore */ }
  }
  if (!network.value) network.value = appState.currentNetwork || appState.networks[0]?.network || ''
  if (!appState.currentNetwork && network.value) setCurrentNetwork(network.value)
  await loadData()
})

onBeforeUnmount(() => {
  window.removeEventListener('mousemove', onStageMouseMove)
  window.removeEventListener('mouseup', onStageMouseUp)
})

defineExpose({ refresh: loadData })
</script>

<style scoped>
.guide-view {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: 10px;
  overflow: hidden;
}
.guide-toolbar {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding-top: 10px;
  padding-bottom: 10px;
}
.gt-title {
  display: flex;
  align-items: baseline;
  gap: 10px;
  flex-wrap: wrap;
}
.gt-title b {
  font-size: 15px;
  color: #111827;
}
.gt-title .muted {
  font-size: 12px;
  color: #6b7280;
}
.zoom-val {
  min-width: 44px;
  text-align: center;
  font-size: 12px;
  color: #475569;
  font-variant-numeric: tabular-nums;
}
.flex1 {
  flex: 1;
}
.guide-stage {
  flex: 1;
  min-height: 420px;
  overflow: auto;
  padding: 12px;
  background: #071320;
  border-color: #17314a;
  cursor: grab;
}
.guide-paper {
  margin: 0 auto;
}
.guide-svg {
  display: block;
  border-radius: 10px;
  user-select: none;
}
.tg-clickable {
  cursor: pointer;
}
.guide-selected {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  flex-wrap: wrap;
}
.gs-main {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.gs-main b {
  font-size: 14px;
  color: #111827;
}
.mono {
  font-family: ui-monospace, Consolas, monospace;
  font-size: 12px;
  color: #475569;
}
</style>
