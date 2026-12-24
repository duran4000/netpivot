<template>
  <div ref="fsRoot" class="guide-view" :class="{ 'fs-mode': fsMode }" @contextmenu.prevent>
    <div class="guide-toolbar card card-pad">
      <div class="gt-title">
        <b>导览视图</b>
        <span class="muted">按核心 / 汇聚 / 末端分区聚合展示；自动按结构与宽高比排布，滚轮缩放、空白处拖拽平移</span>
      </div>
      <div class="flex1"></div>
      <el-button size="small" :icon="Refresh" :loading="loading" @click="loadData">刷新</el-button>
      <el-button size="small" @click="zoomOut">−</el-button>
      <span class="zoom-val">{{ Math.round(zoom * 100) }}%</span>
      <el-button size="small" @click="zoomIn">+</el-button>
      <el-button size="small" title="缩放到完整显示整张导览图" @click="fitView">适应</el-button>
      <el-button size="small" title="按可视宽度缩放，纵向滚动查看" @click="fitWidth">适宽</el-button>
      <el-button size="small" :icon="Download" @click="downloadSvg">导出 SVG</el-button>
      <el-button size="small" :icon="Picture" @click="downloadPng">导出 PNG</el-button>
      <el-button size="small" :icon="FullScreen" :title="fsMode ? '退出全屏 (Esc)' : '全屏显示导览视图'"
        @click="toggleFullscreen">{{ fsMode ? '退出全屏' : '全屏' }}</el-button>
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

            <!-- 生成树之外的额外互联（环形 / 双上联 / 汇聚互联），细虚线置于卡片下方 -->
            <g v-for="(el, i) in layout.extraLinks" :key="'xl-' + i">
              <path :d="el.path" fill="none" stroke="#7dd3fc" stroke-width="1.1" stroke-dasharray="3 4" opacity="0.4" stroke-linecap="round" />
            </g>

            <!-- 核心/汇聚层卡片 -->
            <g
              v-for="c in layout.cores"
              :key="'core-' + c.node.id"
              class="tg-clickable"
              @click.stop="selectNode(c.node)"
              @contextmenu.prevent.stop="showDeviceRadial(c.node, $event)"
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

            <!-- 顶层设备之间的互联链路（卡片上方走线） -->
            <g :transform="`translate(${layout.topShift || 0}, 0)`">
              <g v-for="(l, i) in layout.tierLinks" :key="'tl-' + i">
                <path :d="l.path" fill="none" stroke="#5eead4" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" opacity="0.85" />
                <circle :cx="l.ax" :cy="l.y" r="2.6" fill="#5eead4" />
                <circle :cx="l.bx" :cy="l.y" r="2.6" fill="#5eead4" />
              </g>
            </g>

            <!-- 核心到汇聚的彩色总线 -->
            <g v-for="(bus, i) in layout.buses" :key="'bus-' + i">
              <path :d="bus.trunk" fill="none" :stroke="bus.color" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" opacity="0.92" :stroke-dasharray="bus.inferred ? '6 4' : ''" />
              <g v-for="(br, bi) in bus.branches" :key="bi">
                <line :x1="br.x1" :y1="br.y" :x2="br.x2" :y2="br.y" :stroke="bus.color" stroke-width="1.8" :stroke-dasharray="br.inferred ? '5 4' : ''" />
                <circle :cx="br.x1" :cy="br.y" r="3.2" :fill="bus.color" />
                <circle :cx="br.x2" :cy="br.y" r="2.6" :fill="bus.color" />
              </g>
            </g>

            <!-- 核心直连设备：直接挂在所属核心卡片下方 -->
            <g v-for="blk in layout.directBlocks" :key="'direct-' + blk.coreId">
              <text :x="blk.labelX" :y="blk.labelY" fill="#7f9db8" font-size="10.5" text-anchor="end">{{ blk.label }}</text>
              <line :x1="blk.spineX" :y1="blk.spineTop" :x2="blk.spineX" :y2="blk.spineBottom" :stroke="blk.color" stroke-width="1.7" />
              <g v-for="(ln, li) in blk.rails" :key="'dr-' + li">
                <line :x1="ln.x1" :y1="ln.y" :x2="ln.x2" :y2="ln.y" :stroke="blk.color" stroke-width="1.6" />
                <line
                  v-for="(d, di) in ln.drops" :key="'dd-' + di"
                  :x1="d.x" :y1="ln.y" :x2="d.x" :y2="d.y2"
                  :stroke="blk.color" stroke-width="1.4"
                />
              </g>
              <g
                v-for="ic in blk.icons"
                :key="ic.node.id"
                class="tg-clickable"
                @click.stop="selectNode(ic.node)"
                @contextmenu.prevent.stop="showDeviceRadial(ic.node, $event)"
              >
                <title>{{ ic.node.label || ic.node.ip }} {{ ic.node.ip }}{{ ic.node.managed === false ? '（未纳管）' : '' }}</title>
                <rect
                  :x="ic.x" :y="ic.y" width="30" height="22" rx="4"
                  :fill="ic.fill"
                  :stroke="ic.node.managed === false ? '#64748b' : blk.color"
                  :stroke-width="selectedId === ic.node.id ? 2.2 : 1.1"
                  :stroke-dasharray="ic.node.managed === false ? '3 2' : ''"
                />
                <rect
                  v-for="(slot, si) in slots" :key="si"
                  :x="ic.x + slot.x * 0.86 + 1.2" :y="ic.y + slot.y * 0.86 + 1.4"
                  width="4.2" height="3.4" rx="0.8"
                  :fill="ic.node.managed === false ? '#64748b' : blk.color"
                />
                <text :x="ic.cx" :y="ic.y + 34" fill="#dbeafe" font-size="10.5" text-anchor="middle">{{ ic.nameText }}</text>
                <text
                  v-if="ic.ipText" :x="ic.cx" :y="ic.y + 46"
                  fill="#7dd3fc" font-size="9.5" text-anchor="middle"
                  font-family="ui-monospace, Consolas, monospace"
                >{{ ic.ipText }}</text>
              </g>
            </g>

            <!-- 汇聚/分组行（按真实层级缩进） -->
            <g v-for="(row, ri) in layout.rows" :key="'row-' + ri">
              <!-- 父分组到子分组的层级连线 -->
              <path v-if="row.guide" :d="row.guide" fill="none" :stroke="row.color" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" opacity="0.75" />
              <!-- 分组卡片 -->
              <g
                v-if="row.node"
                class="tg-clickable"
                @click.stop="selectNode(row.node)"
                @contextmenu.prevent.stop="showDeviceRadial(row.node, $event)"
              >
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
                <text :x="row.x + 52" :y="row.y + 26" fill="#f1f8ff" font-size="14.5" font-weight="700">{{ truncatePx(row.node.label || row.node.ip, 150, 14.5, true) }}</text>
                <text :x="row.x + 52" :y="row.y + 45" fill="#7dd3fc" font-size="12" font-family="ui-monospace, Consolas, monospace">{{ row.node.ip || '-' }}</text>
              </g>
              <g v-else>
                <rect :x="row.x" :y="row.y" :width="row.w" :height="row.h" rx="8" fill="#0d1f33" stroke="#475569" stroke-width="1.2" stroke-dasharray="5 4" />
                <text :x="row.x + 18" :y="row.y + 27" fill="#cbd5e1" font-size="14.5" font-weight="700">{{ truncatePx(row.groupLabel, 180, 14.5, true) }}</text>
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
                @contextmenu.prevent.stop="showDeviceRadial(ic.node, $event)"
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
                <text :x="ic.cx" :y="ic.y + 34" fill="#dbeafe" font-size="10.5" text-anchor="middle">{{ ic.nameText }}</text>
                <text
                  v-if="ic.ipText" :x="ic.cx" :y="ic.y + 46"
                  fill="#7dd3fc" font-size="9.5" text-anchor="middle"
                  font-family="ui-monospace, Consolas, monospace"
                >{{ ic.ipText }}</text>

                <!-- 下挂设备/终端（如 D38 挂在 172.31.9.65 下方），缩进展示 -->
                <g v-for="(sn, ni) in (ic.nested || [])" :key="'nested-' + sn.node.id + '-' + ni">
                  <path :d="sn.conn" fill="none" :stroke="row.color" stroke-width="1.2" stroke-dasharray="3 2" opacity="0.85" />
                  <g
                    class="tg-clickable"
                    @click.stop="selectNode(sn.node)"
                    @contextmenu.prevent.stop="showDeviceRadial(sn.node, $event)"
                  >
                    <title>{{ sn.node.label || sn.node.ip || sn.node.id }}{{ sn.node.managed === false ? '（未纳管）' : '' }}</title>
                    <rect
                      :x="sn.x" :y="sn.y" width="30" height="22" rx="4"
                      :fill="sn.fill"
                      :stroke="sn.node.managed === false ? '#64748b' : row.color"
                      :stroke-width="selectedId === sn.node.id ? 2.2 : 1.1"
                      :stroke-dasharray="sn.node.managed === false ? '3 2' : ''"
                    />
                    <rect
                      v-for="(slot, si) in slots" :key="si"
                      :x="sn.x + slot.x * 0.86 + 1.2" :y="sn.y + slot.y * 0.86 + 1.4"
                      width="4.2" height="3.4" rx="0.8"
                      :fill="sn.node.managed === false ? '#64748b' : row.color"
                    />
                    <text :x="sn.cx" :y="sn.y + 34" fill="#dbeafe" font-size="10" text-anchor="middle">{{ sn.nameText }}</text>
                    <text
                      v-if="sn.ipText" :x="sn.cx" :y="sn.y + 45"
                      fill="#7dd3fc" font-size="9" text-anchor="middle"
                      font-family="ui-monospace, Consolas, monospace"
                    >{{ sn.ipText }}</text>
                  </g>
                </g>
              </g>

              <!-- 台数 -->
              <text
                :x="row.countX" :y="row.y + 36"
                :fill="row.color" font-size="23" font-weight="700" text-anchor="start"
              >{{ row.deviceCount ?? row.children.length }}</text>
              <text :x="row.countX" :y="row.y + 53" fill="#6f95b5" font-size="10.5" text-anchor="start">台</text>
            </g>

            <!-- 页脚图例 -->
            <g>
              <line :x1="layout.marginX" :y1="layout.height - 54" :x2="layout.width - layout.marginX" :y2="layout.height - 54" stroke="#1e3a55" stroke-width="1" />
              <g v-for="(lg, i) in layout.legend" :key="'lg-' + i">
                <line :x1="lg.x" :y1="layout.height - 29" :x2="lg.x + 34" :y2="layout.height - 29" :stroke="lg.color" stroke-width="2.4" />
                <text :x="lg.x + 42" :y="layout.height - 25" fill="#8fb8d8" font-size="11.5">{{ lg.label }}</text>
              </g>
              <text :x="layout.width - layout.marginX" :y="layout.height - 25" fill="#6f95b5" font-size="11.5" text-anchor="end">缩进连线为下级分组，小图标代表末端设备，虚线为推断上联或环形/双上联等额外链路</text>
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

    <div
      v-if="radial.visible"
      class="np-radial is-device guide-radial"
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
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  Refresh, Download, Picture, FullScreen, Monitor, Document, DataAnalysis, Position, FirstAidKit, CopyDocument,
} from '@element-plus/icons-vue'
import DeviceSnapshotDialog from '../components/DeviceSnapshotDialog.vue'
import { get, ROLE_COLORS } from '../api'
import { appState, refreshOverview, setCurrentNetwork } from '../store'
import '../x6-topology.css'

const router = useRouter()

const network = ref(appState.currentNetwork || '')
const graph = ref(null)
const loading = ref(false)
const zoom = ref(1)
const stageRef = ref(null)
const svgRef = ref(null)
const fsRoot = ref(null)
const fsMode = ref(false)
let usingNativeFs = false
const selectedId = ref('')
const snap = reactive({ visible: false, ip: '', label: '', tab: 'parsed' })
const radial = reactive({ visible: false, x: 0, y: 0, title: '', items: [], payload: null })

function radialItemStyle(i, n) {
  const angle = -Math.PI / 2 + (Math.PI * 2 * i) / Math.max(1, n)
  const r = 88
  return {
    transform: `translate(-50%, -50%) translate(${Math.round(Math.cos(angle) * r)}px, ${Math.round(Math.sin(angle) * r)}px)`,
  }
}

function hideRadial() {
  radial.visible = false
}

function showDeviceRadial(node, ev) {
  const d = node || {}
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
  const pad = 130
  radial.x = Math.min(Math.max(ev.clientX || 0, pad), Math.max(pad, window.innerWidth - pad))
  radial.y = Math.min(Math.max(ev.clientY || 0, pad), Math.max(pad, window.innerHeight - pad))
  radial.title = d.label || d.ip || d.id || '设备'
  radial.items = items
  radial.payload = d
  radial.visible = true
}

async function onRadialItem(it) {
  const d = radial.payload
  hideRadial()
  if (!d) return
  if (it.key === 'snapshot') openSnapFor(d, 'text')
  else if (it.key === 'info') openSnapFor(d, 'parsed')
  else if (it.key === 'terminal') {
    if (d.ip) router.push({ path: '/terminal', query: { q: d.ip, ...(network.value ? { network: network.value } : {}) } })
  } else if (it.key === 'ports') {
    if (d.managed && d.ip) router.push({ path: '/ports', query: { network: network.value, device: d.ip } })
  } else if (it.key === 'diagnose') {
    if (d.ip) router.push({ path: '/diagnose', query: { q: d.ip, ...(network.value ? { network: network.value } : {}) } })
  } else if (it.key === 'copy') {
    const text = [d.label, d.ip].filter(Boolean).join(' ')
    try {
      await navigator.clipboard.writeText(text)
      ElMessage.success('已复制设备信息')
    } catch {
      ElMessage.warning('复制失败，请手动复制')
    }
  }
}

function onDocumentPointerDown(ev) {
  if (!radial.visible) return
  const target = ev.target
  if (target && typeof target.closest === 'function' && target.closest('.np-radial')) return
  hideRadial()
}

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

const NARROW_CHARS = new Set(['i', 'l', 'I', 'j', 't', 'f', 'r', '1', '|', '!', '.', ',', ':', ';', "'", ' '])
// 按字号/字重估算字符宽度（SVG 文本不会自动缩小，宁保守勿溢出）
function charPx(ch, fontSize = 12, bold = false) {
  if (ch.charCodeAt(0) > 255) return fontSize * (bold ? 1.04 : 1)
  if (NARROW_CHARS.has(ch)) return fontSize * 0.36
  if (ch === '-' || ch === '_') return fontSize * 0.46
  if (/[A-Z0-9&@%#]/.test(ch)) return fontSize * (bold ? 0.7 : 0.66)
  if (/[a-z]/.test(ch)) return fontSize * (bold ? 0.6 : 0.56)
  return fontSize * 0.62
}
function textPx(s, fontSize = 12, bold = false) {
  let w = 0
  for (const ch of String(s || '')) w += charPx(ch, fontSize, bold)
  return w
}
function truncatePx(text, maxPx, fontSize = 12, bold = false) {
  const s = String(text || '')
  if (textPx(s, fontSize, bold) <= maxPx) return s
  let out = ''
  let w = 0
  for (const ch of s) {
    const cw = charPx(ch, fontSize, bold)
    if (w + cw + fontSize * 0.8 > maxPx) break
    out += ch
    w += cw
  }
  return `${out}…`
}
function wrapLinesPx(text, maxPx, maxLines = 2, fontSize = 12, bold = false) {
  const s = String(text || '')
  const lines = []
  let cur = ''
  let curW = 0
  let consumed = 0
  for (const ch of s) {
    const cw = charPx(ch, fontSize, bold)
    if (cur && curW + cw > maxPx) {
      if (lines.length + 1 >= maxLines) break
      // 设备名多为连字符分段，优先在最近的连字符后换行，避免单词被截断
      const hy = cur.lastIndexOf('-')
      if (hy > 0 && hy < cur.length - 1) {
        const rest = cur.slice(hy + 1)
        const restW = textPx(rest + ch, fontSize, bold)
        if (restW <= maxPx) {
          lines.push(cur.slice(0, hy + 1))
          cur = rest + ch
          curW = restW
          consumed += ch.length
          continue
        }
      }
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
    lines[lines.length - 1] = truncatePx(`${lines[lines.length - 1]}…`, maxPx, fontSize, bold)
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
  openSnapFor(n, tab)
}

function openSnapFor(node, tab) {
  const n = node || {}
  if (!n.ip) {
    ElMessage.warning('该设备没有 IP 地址，无法查看快照')
    return
  }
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
    const list = adj.get(a)
    if (!list.includes(b)) list.push(b)
  }
  for (const e of allEdges) {
    if (nodeById.has(e.source) && nodeById.has(e.target) && e.source !== e.target) {
      addAdj(e.source, e.target)
      addAdj(e.target, e.source)
    }
  }

  const byName = (a, b) => String(a.label || a.ip || '').localeCompare(String(b.label || b.ip || ''), 'zh', { numeric: true })
  const rankOf = (n) => (TIER_ROLES.has(n.role) ? 0 : n.role === 'aggregation' ? 1 : 2)
  const degreeOf = (id) => (adj.get(id) || []).length

  let cores = allNodes.filter((n) => TIER_ROLES.has(n.role))
  if (!cores.length) {
    // 没有角色信息时用拓扑中心（偏心度最小）识别核心，而不是简单取度数最高，避免把汇聚误当核心
    const eccCache = new Map()
    const eccOf = (startId) => {
      if (eccCache.has(startId)) return eccCache.get(startId)
      const dist = new Map([[startId, 0]])
      const q = [startId]
      let far = 0
      while (q.length) {
        const cur = q.shift()
        const d = dist.get(cur)
        if (d > far) far = d
        for (const nb of adj.get(cur) || []) {
          if (!dist.has(nb)) {
            dist.set(nb, d + 1)
            q.push(nb)
          }
        }
      }
      const val = far + (allNodes.length - dist.size)
      eccCache.set(startId, val)
      return val
    }
    const ranked = [...allNodes].sort((a, b) => eccOf(a.id) - eccOf(b.id) || degreeOf(b.id) - degreeOf(a.id) || byName(a, b))
    const minEcc = eccOf(ranked[0].id)
    cores = ranked.filter((n) => eccOf(n.id) === minEcc).slice(0, 2)
    if (!cores.length) cores = ranked.slice(0, Math.min(2, allNodes.length))
  }
  // 根设备优先排在顶层首位；核心数量不再截断，超出时在几何阶段自动折行
  const rootHint = data.root || {}
  const rootNode = allNodes.find((n) => n.id === rootHint.id) || allNodes.find((n) => n.ip && n.ip === rootHint.ip) || null
  if (rootNode) cores = [...cores].sort((a, b) => Number(b.id === rootNode.id) - Number(a.id === rootNode.id))
  const coreIds = new Set(cores.map((n) => n.id))
  const colorOfCore = new Map(cores.map((n, i) => [n.id, CORE_COLORS[i % CORE_COLORS.length]]))
  const fallbackCoreId = (rootNode && coreIds.has(rootNode.id) ? rootNode.id : cores[0]?.id) || ''

  // 连通分量：没有核心的分量（LLDP 未采到上联）单独选一个上游设备作为根
  const compOf = new Map()
  const comps = []
  for (const n of allNodes) {
    if (compOf.has(n.id)) continue
    const comp = { id: comps.length, nodes: [] }
    const stack = [n.id]
    compOf.set(n.id, comp.id)
    while (stack.length) {
      const cur = stack.pop()
      comp.nodes.push(cur)
      for (const nb of adj.get(cur) || []) {
        if (!compOf.has(nb)) {
          compOf.set(nb, comp.id)
          stack.push(nb)
        }
      }
    }
    comps.push(comp)
  }

  // 每个分量从核心（或分量内角色更高、度数更大的设备）出发做 BFS，得到层级深度
  const depthOf = new Map()
  const rootIds = new Set()
  for (const comp of comps) {
    let roots = comp.nodes.filter((id) => coreIds.has(id))
    if (!roots.length) {
      const sorted = comp.nodes
        .map((id) => nodeById.get(id))
        .sort((a, b) => Number(b.id === rootNode?.id) - Number(a.id === rootNode?.id)
          || rankOf(a) - rankOf(b)
          || degreeOf(b.id) - degreeOf(a.id)
          || byName(a, b))
      roots = [sorted[0].id]
    }
    const queue = []
    for (const r of roots) {
      depthOf.set(r, 0)
      rootIds.add(r)
      queue.push(r)
    }
    while (queue.length) {
      const cur = queue.shift()
      const d = depthOf.get(cur)
      for (const nb of adj.get(cur) || []) {
        if (depthOf.has(nb)) continue
        depthOf.set(nb, d + 1)
        queue.push(nb)
      }
    }
  }

  // 父节点只在深度更小的邻居里选，优先角色更高、度数更大的上游设备，避免出现“接入当父节点”
  const parentOf = new Map()
  for (const n of allNodes) {
    if (rootIds.has(n.id)) continue
    const myDepth = depthOf.get(n.id)
    if (myDepth === undefined) continue
    const cands = (adj.get(n.id) || []).filter((nb) => depthOf.has(nb) && depthOf.get(nb) < myDepth)
    if (!cands.length) continue
    cands.sort((a, b) => rankOf(nodeById.get(a)) - rankOf(nodeById.get(b))
      || degreeOf(b) - degreeOf(a)
      || byName(nodeById.get(a), nodeById.get(b)))
    parentOf.set(n.id, cands[0])
  }

  // 汇聚角色始终作为分组卡片；接入交换机/AP 仍留在所属分组行（按名称排序，如 .64、.65、.66），
  // 其下挂终端（如 D38 挂在 172.31.9.65 下）保留直接父子关系，在对应图标下方缩进展示
  const isGroup = (id) => !coreIds.has(id) && nodeById.get(id)?.role === 'aggregation'
  const displayParent = new Map()
  for (const n of allNodes) {
    if (coreIds.has(n.id)) continue
    let p = parentOf.get(n.id)
    while (p && !coreIds.has(p) && !isGroup(p)) {
      const pNode = nodeById.get(p)
      // 父节点是未分组的纳管接入设备时保留直接父子关系，稍后渲染为其下挂设备
      if (pNode && pNode.managed !== false && pNode.role !== 'terminal' && pNode.role !== 'aggregation') break
      p = parentOf.get(p)
    }
    if (p) displayParent.set(n.id, p)
  }
  const displayChildrenOf = new Map()
  for (const [id, pid] of displayParent) {
    if (!displayChildrenOf.has(pid)) displayChildrenOf.set(pid, [])
    displayChildrenOf.get(pid).push(id)
  }
  // 每个叶子设备下挂的非分组子节点（如接入交换机下挂的终端），渲染在该设备图标下方
  const nestedOfLeaf = new Map()
  const collectNested = (pid, depth, out, seen) => {
    const kids = (displayChildrenOf.get(pid) || [])
      .filter((k) => !coreIds.has(k) && !isGroup(k) && !seen.has(k))
      .sort((a, b) => byName(nodeById.get(a), nodeById.get(b)))
    for (const k of kids) {
      seen.add(k)
      out.push({ node: nodeById.get(k), depth })
      collectNested(k, depth + 1, out, seen)
    }
  }
  for (const n of allNodes) {
    if (coreIds.has(n.id) || isGroup(n.id)) continue
    if (!(displayChildrenOf.get(n.id) || []).length) continue
    const out = []
    collectNested(n.id, 1, out, new Set([n.id]))
    if (out.length) nestedOfLeaf.set(n.id, out)
  }

  const topGroupIds = []
  const directByCore = new Map()
  const ungrouped = []
  for (const n of allNodes) {
    if (coreIds.has(n.id)) continue
    const pid = displayParent.get(n.id)
    if (isGroup(n.id)) {
      if (!pid || coreIds.has(pid)) topGroupIds.push(n.id)
      continue
    }
    if (pid && coreIds.has(pid)) {
      if (!directByCore.has(pid)) directByCore.set(pid, [])
      directByCore.get(pid).push(n)
    } else if (!pid) {
      ungrouped.push(n)
    }
  }

  // 按真实层级递归生成分组行：父分组 → 子分组行 → 末端图标
  const rowDefs = []
  const emit = (groupId, depth, parentRowId, attachCoreId, inferred, topId) => {
    const kids = displayChildrenOf.get(groupId) || []
    const leaves = kids.filter((k) => !isGroup(k)).map((k) => nodeById.get(k)).sort(byName)
    const subs = kids.filter((k) => isGroup(k)).map((k) => nodeById.get(k)).sort(byName)
    const def = {
      id: groupId,
      node: nodeById.get(groupId),
      groupLabel: '',
      groupSub: '',
      depth,
      parentRowId,
      topId: topId || groupId,
      leaves,
      attachCoreId,
      inferred,
      color: colorOfCore.get(attachCoreId) || '#22d3ee',
      subs: subs.map((s) => s.id),
    }
    rowDefs.push(def)
    for (const s of def.subs) emit(s, depth + 1, def.id, '', false, def.topId)
  }
  for (const g of topGroupIds.map((id) => nodeById.get(id)).sort(byName)) {
    const pid = displayParent.get(g.id)
    const directCore = pid && coreIds.has(pid) ? pid : ''
    emit(g.id, 0, null, directCore || fallbackCoreId, !directCore, g.id)
  }

  const iconW = 30
  const iconH = 22
  // 末端设备每个占用更宽的横向空间，用于在图标下方展示名称与 IP
  const cellW = 152
  const labelMaxW = cellW - 8
  const lineStride = iconH + 40
  const marginX = 48
  const aggX = 64
  const aggW = 220
  const aggH = 62
  const indent = 40
  const tierCardW = 250
  const tierCardH = 78
  const tierGap = 24
  const tierGapY = 18
  const tierY = 164
  // 每组末端设备按数量自适应列数：少量保持单行，大量自动折行避免画布超宽
  const colsFor = (count) => {
    if (count <= 10) return Math.max(1, count)
    return Math.min(16, Math.max(2, Math.ceil(Math.sqrt(count * 1.3))))
  }
  const maxDepth = Math.max(0, ...rowDefs.map((r) => r.depth))
  const cardX = (d) => aggX + Math.min(d, 8) * indent
  const leafStartX = (d) => cardX(d) + aggW + 50
  const rowCols = rowDefs.map((r) => colsFor(r.leaves.length))
  let width = Math.max(
    1180,
    ...rowDefs.map((r, i) => leafStartX(r.depth) + (rowCols[i] || 1) * cellW + 68 + marginX),
  )
  // 核心卡片超过 6 台时自动折成多行
  const coreCols = Math.min(6, Math.max(1, cores.length))
  const coreRows = Math.max(1, Math.ceil(cores.length / coreCols))
  const coreRowW = Math.min(cores.length, coreCols) * tierCardW + Math.max(0, Math.min(cores.length, coreCols) - 1) * tierGap
  width = Math.max(width, coreRowW + marginX * 2)
  const coreCards = cores.map((n, i) => {
    const rowIdx = Math.floor(i / coreCols)
    const colIdx = i % coreCols
    const rowCount = Math.min(coreCols, cores.length - rowIdx * coreCols)
    const rowW = rowCount * tierCardW + Math.max(0, rowCount - 1) * tierGap
    const startX = Math.max(marginX, (width - rowW) / 2)
    return {
      node: n,
      x: startX + colIdx * (tierCardW + tierGap),
      y: tierY + rowIdx * (tierCardH + tierGapY),
      w: tierCardW,
      h: tierCardH,
      rowIdx,
      color: colorOfCore.get(n.id),
      nameLines: wrapLinesPx(n.label || n.ip || n.id, 166, 2, 13.5, true),
    }
  })
  const coreBox = new Map(coreCards.map((c) => [c.node.id, c]))
  const tierBottom = tierY + (coreRows - 1) * (tierCardH + tierGapY) + tierCardH

  // 核心折行时，直连核心的末端设备改为独立分组行，避免与下一排核心卡片重叠
  if (coreRows > 1) {
    for (const c of coreCards) {
      const nodes = directByCore.get(c.node.id) || []
      if (!nodes.length) continue
      rowDefs.push({
        id: `direct-${c.node.id}`,
        node: null,
        groupLabel: `${c.node.label || c.node.ip} 直连设备`,
        groupSub: '直连核心 / 未归属汇聚的设备',
        depth: 0,
        parentRowId: null,
        topId: `direct-${c.node.id}`,
        leaves: [...nodes].sort(byName),
        attachCoreId: c.node.id,
        inferred: false,
        color: c.color,
        subs: [],
      })
      rowCols.push(colsFor(nodes.length))
    }
    width = Math.max(width, ...rowDefs.map((r, i) => leafStartX(r.depth) + (rowCols[i] || 1) * cellW + 68 + marginX))
  }
  if (ungrouped.length) {
    rowDefs.push({
      id: 'ungrouped',
      node: null,
      groupLabel: '未分组设备',
      groupSub: '未识别到核心/汇聚归属的设备',
      depth: 0,
      parentRowId: null,
      topId: 'ungrouped',
      leaves: [...ungrouped].sort(byName),
      attachCoreId: '',
      inferred: false,
      color: '#94a3b8',
      subs: [],
    })
    rowCols.push(colsFor(ungrouped.length))
    width = Math.max(width, leafStartX(0) + colsFor(ungrouped.length) * cellW + 68 + marginX)
  }

  // 直连核心的末端设备：挂在所属核心卡片下方，按数量自动折行，多个核心顺延错开
  const directBlocks = []
  let directBottom = tierBottom
  if (coreRows === 1) {
    let prevRight = -Infinity
    for (const c of coreCards) {
      const nodes = [...(directByCore.get(c.node.id) || [])].sort(byName)
      if (!nodes.length) continue
      const cols = colsFor(nodes.length)
      const lines = Math.ceil(nodes.length / cols)
      const startX = Math.max(c.x + 24, prevRight + 16)
      const blockW = Math.min(nodes.length, cols) * cellW
      prevRight = startX + blockW
      if (prevRight + marginX > width) width = prevRight + marginX
      // 与其它连接线保持一致，从核心卡片底边正中引出
      const spineX = c.x + c.w / 2
      const topY = tierBottom
      const rails = []
      const icons = []
      for (let line = 0; line < lines; line += 1) {
        const chunk = nodes.slice(line * cols, (line + 1) * cols)
        const railY = topY + 22 + line * lineStride
        const iconTop = railY + 12
        const centers = chunk.map((_, idx) => startX + idx * cellW + cellW / 2)
        rails.push({
          x1: Math.min(spineX, centers[0]),
          x2: Math.max(spineX, centers[centers.length - 1]),
          y: railY,
          drops: centers.map((cx) => ({ x: cx, y2: iconTop })),
        })
        chunk.forEach((n, idx) => {
          icons.push({
            node: n,
            x: centers[idx] - iconW / 2,
            cx: centers[idx],
            y: iconTop,
            fill: '#0a2436',
            nameText: truncatePx(n.label || n.ip || '', labelMaxW, 10.5),
            ipText: n.ip || '',
          })
        })
      }
      const lastRailY = rails[rails.length - 1].y
      directBottom = Math.max(directBottom, lastRailY + 12 + iconH + 28)
      directBlocks.push({
        coreId: c.node.id,
        color: c.color,
        spineX,
        spineTop: topY,
        spineBottom: lastRailY,
        label: `直连 ${nodes.length} 台`,
        labelX: c.x + c.w - 10,
        labelY: topY + 17,
        rails,
        icons,
      })
    }
  }

  // 右侧台数对齐到画布右缘
  const countX = width - marginX - 46

  // 顶层设备之间的互联：走卡片上方的独立走线通道，按跨度由内到外分层，避免穿过卡片
  const tierPairs = []
  const seenTierPairs = new Set()
  for (const e of allEdges) {
    if (!coreIds.has(e.source) || !coreIds.has(e.target)) continue
    const a = coreBox.get(e.source)
    const b = coreBox.get(e.target)
    if (!a || !b || a === b) continue
    // 仅首排核心卡片之间在上方走线；折行后的核心与首排链路不跨卡片绘制
    if (a.rowIdx !== 0 || b.rowIdx !== 0) continue
    const [left, right] = a.x <= b.x ? [a, b] : [b, a]
    const key = `${left.node.id}|${right.node.id}`
    if (seenTierPairs.has(key)) continue
    seenTierPairs.add(key)
    const li = cores.findIndex((c) => c.id === left.node.id)
    const ri = cores.findIndex((c) => c.id === right.node.id)
    tierPairs.push({ left, right, span: Math.abs(ri - li) })
  }
  tierPairs.sort((p1, p2) => p1.span - p2.span)
  const tierLaneTop = 108
  const laneStep = tierPairs.length > 1
    ? Math.min(11, Math.max(6, (tierY - 14 - tierLaneTop) / (tierPairs.length - 1)))
    : 11
  const tierLinks = tierPairs.map((pair, i) => {
    const ax = pair.left.x + pair.left.w / 2
    const bx = pair.right.x + pair.right.w / 2
    const laneY = tierY - 12 - i * laneStep
    const r = Math.min(7, Math.max(3, laneStep / 2))
    return {
      ax, bx, laneY, y: tierY,
      path: `M ${ax} ${tierY} V ${laneY + r} Q ${ax} ${laneY} ${ax + r} ${laneY} H ${bx - r} Q ${bx} ${laneY} ${bx} ${laneY + r} V ${tierY}`,
    }
  })

  // 分组行布局（排在核心直连设备区域和核心总线通道下方），按层级缩进
  const busRailBase = Math.max(tierBottom + 22, directBottom + 16)
  const railBase = busRailBase + Math.max(1, cores.length) * 9 + 14
  const nestedStride = 56
  const nestedIndent = 22
  const rowMeta = rowDefs.map((r, ri) => {
    const count = r.leaves.length
    const cols = rowCols[ri] || 1
    const lines = Math.max(1, Math.ceil(count / cols))
    const lineExtras = []
    for (let line = 0; line < lines; line += 1) {
      const chunk = r.leaves.slice(line * cols, (line + 1) * cols)
      const maxNested = chunk.reduce((mx, n) => Math.max(mx, (nestedOfLeaf.get(n.id) || []).length), 0)
      lineExtras.push(maxNested * nestedStride)
    }
    const nestedTotal = lineExtras.reduce((a, b) => a + b, 0)
    const rowH = Math.max(count ? 86 : 74, 14 + lines * lineStride + nestedTotal)
    return { def: r, ri, cols, lines, rowH, lineExtras }
  })
  // 顶层分组块：分组很多时按画布宽高比自动排成多列，避免高度失控
  const blockMap = new Map()
  for (const m of rowMeta) {
    const tid = m.def.topId || m.def.id
    if (!blockMap.has(tid)) blockMap.set(tid, [])
    blockMap.get(tid).push(m)
  }
  const blocks = [...blockMap.values()]
  const localBlockW = (rows) => Math.max(...rows.map((m) => leafStartX(m.def.depth) + m.cols * cellW + 68))
  const blockH = (rows) => rows.reduce((s, m) => s + m.rowH + 14, 0)
  const fitScore = (w, h) => Math.min(1280 / w, 760 / h)
  let gridCols = 1
  let gridColW = 0
  let colAssign = null
  let topShift = 0
  if (blocks.length >= 8) {
    const maxLocalW = Math.max(...blocks.map(localBlockW))
    const singleH = railBase + blocks.reduce((s, b) => s + blockH(b), 0) + 78
    const singleW = Math.max(width, marginX * 2 + maxLocalW)
    const singleScore = fitScore(singleW, singleH)
    let bestScore = singleScore
    for (let c = 2; c <= Math.min(4, blocks.length); c += 1) {
      const totalH = blocks.reduce((s, b) => s + blockH(b), 0)
      const target = totalH / c
      const assign = new Array(blocks.length).fill(0)
      const colH = new Array(c).fill(0)
      let col = 0
      blocks.forEach((b, bi) => {
        const bh = blockH(b)
        if (col < c - 1 && colH[col] + bh / 2 > target * (col + 1)) col += 1
        assign[bi] = col
        colH[col] += bh
      })
      const w = Math.max(coreRowW + marginX * 2, 1180, marginX * 2 + c * maxLocalW + (c - 1) * 28)
      const h = railBase + Math.max(...colH) + 78
      const score = fitScore(w, h)
      if (score > bestScore * 1.08) {
        bestScore = score
        gridCols = c
        gridColW = maxLocalW
        colAssign = assign
      }
    }
  }
  if (gridCols > 1) {
    const nextW = Math.max(width, marginX * 2 + gridCols * gridColW + (gridCols - 1) * 28)
    const shift = (nextW - width) / 2
    width = nextW
    if (shift > 0.5) {
      // 画布加宽后把核心卡片与直连设备整体右移居中
      topShift = shift
      for (const c of coreCards) c.x += shift
      for (const blk of directBlocks) {
        blk.spineX += shift
        blk.labelX += shift
        for (const ln of blk.rails) {
          ln.x1 += shift
          ln.x2 += shift
          for (const d of ln.drops) d.x += shift
        }
        for (const ic of blk.icons) {
          ic.x += shift
          ic.cx += shift
        }
      }
    }
  }
  const finalCountX = width - marginX - 46
  const placed = new Map()
  let maxRowY = railBase
  if (gridCols > 1 && colAssign) {
    const colCursor = new Array(gridCols).fill(railBase)
    blocks.forEach((b, bi) => {
      const col = colAssign[bi]
      const baseX = marginX + col * (gridColW + 28)
      let cy = colCursor[col]
      for (const m of b) {
        placed.set(m.ri, { baseX, y: cy })
        cy += m.rowH + 14
      }
      colCursor[col] = cy
    })
    maxRowY = Math.max(...colCursor)
  } else {
    let cy = railBase
    rowMeta.forEach((m) => {
      placed.set(m.ri, { baseX: 0, y: cy })
      cy += m.rowH + 14
    })
    maxRowY = cy
  }
  const rowById = new Map()
  const rows = rowMeta.map((m, ri) => {
    const r = m.def
    const { baseX, y } = placed.get(ri)
    const count = r.leaves.length
    const cols = m.cols
    const lines = m.lines
    const x = baseX + cardX(r.depth)
    const firstX = baseX + leafStartX(r.depth)
    const trunkX = x + aggW + 18
    const rails = []
    const children = []
    let lineOffset = 0
    for (let line = 0; line < lines; line += 1) {
      const chunk = r.leaves.slice(line * cols, (line + 1) * cols)
      const railY = y + 8 + lineOffset
      const iconTop = railY + 14
      const centers = chunk.map((_, idx) => firstX + idx * cellW + cellW / 2)
      rails.push({
        x1: trunkX,
        x2: centers.length ? centers[centers.length - 1] : firstX,
        y: railY,
        drops: centers.map((cx) => ({ x: cx, y2: iconTop })),
      })
      chunk.forEach((n, idx) => {
        const nestedNodes = nestedOfLeaf.get(n.id) || []
        const nested = nestedNodes.map((item, ni) => {
          const nx = centers[idx] - iconW / 2 + nestedIndent * item.depth
          const ncx = centers[idx] + nestedIndent * item.depth
          const ny = iconTop + 56 + ni * nestedStride
          // 连接线从父图标右侧引出，沿文字外侧竖向绕行后从子图标右侧接入，避免穿过名称/IP 文字
          const corridorX = Math.max(centers[idx] + cellW / 2 - 8, nx + iconW + 6)
          return {
            ...item,
            x: nx,
            cx: ncx,
            y: ny,
            fill: '#0a2436',
            nameText: truncatePx(item.node.label || item.node.ip || '', labelMaxW - 40, 10),
            ipText: item.node.ip || '',
            conn: `M ${centers[idx] + iconW / 2} ${iconTop + iconH / 2} H ${corridorX} V ${ny + iconH / 2} H ${nx + iconW}`,
          }
        })
        children.push({
          node: n,
          x: centers[idx] - iconW / 2,
          cx: centers[idx],
          y: iconTop,
          fill: '#0a2436',
          // 有下挂设备时缩短名称宽度，给右侧绕行连接线留出通道
          nameText: truncatePx(n.label || n.ip || '', nestedNodes.length ? labelMaxW - 26 : labelMaxW, 10.5),
          ipText: n.ip || '',
          nested,
        })
      })
      lineOffset += lineStride + (m.lineExtras[line] || 0)
    }
    const trunkPath = count
      ? `M ${x + aggW} ${y + aggH / 2} H ${trunkX} V ${rails[rails.length - 1].y}`
      : ''
    const nestedCount = children.reduce((sum, c) => sum + (c.nested || []).length, 0)
    const row = {
      ...r,
      x,
      y,
      w: aggW,
      h: aggH,
      countX: gridCols > 1 ? firstX + cols * cellW + 22 : finalCountX,
      trunkPath,
      rails,
      children,
      deviceCount: children.length + nestedCount,
      guide: '',
    }
    rowById.set(r.id, row)
    return row
  })

  // 层级缩进连线：父分组卡片底部 → 子分组卡片；子分组沿用父分组颜色
  for (const row of rows) {
    if (!row.parentRowId) continue
    const parent = rowById.get(row.parentRowId)
    if (!parent) continue
    row.guide = `M ${parent.x + 10} ${parent.y + parent.h} V ${row.y + row.h / 2} H ${row.x}`
    row.color = parent.color
  }

  // 核心到顶层分组的彩色总线：真实直连核心画实线，按归属推断的画虚线
  const buses = []
  if (gridCols > 1) {
    // 多列排布时每个顶层分组从所属核心单独引线，沿分组上方通道进入对应列
    const railY = railBase - 18
    for (const r of rows) {
      if (!r.attachCoreId || r.depth !== 0) continue
      const card = coreBox.get(r.attachCoreId)
      if (!card) continue
      const sx = card.x + card.w / 2
      const sy = card.y + card.h
      buses.push({
        color: colorOfCore.get(r.attachCoreId) || '#22d3ee',
        inferred: !!r.inferred,
        trunk: `M ${sx} ${sy} V ${railY} H ${r.x - 14} V ${r.y + r.h / 2} H ${r.x}`,
        branches: [],
      })
    }
  } else {
    const rowsByCore = new Map()
    for (const r of rows) {
      if (!r.attachCoreId || r.depth !== 0) continue
      if (!rowsByCore.has(r.attachCoreId)) rowsByCore.set(r.attachCoreId, [])
      rowsByCore.get(r.attachCoreId).push(r)
    }
    cores.forEach((c, i) => {
      const related = rowsByCore.get(c.id) || []
      if (!related.length) return
      const card = coreBox.get(c.id)
      if (!card) return
      const busX = 16 + i * 11
      const lastY = Math.max(...related.map((r) => r.y + r.h / 2))
      const startX = card.x + card.w / 2
      const startY = card.y + card.h
      buses.push({
        color: colorOfCore.get(c.id) || '#22d3ee',
        inferred: related.every((r) => r.inferred),
        trunk: `M ${startX} ${startY} V ${startY + 8} H ${busX} V ${lastY}`,
        branches: related.map((r) => ({
          x1: busX,
          x2: r.x,
          y: r.y + r.h / 2,
          inferred: !!r.inferred,
        })),
      })
    })
  }

  // 生成树之外的真实链路（环形、双上联、汇聚互联）以细虚线叠加展示，不参与布局
  const treeEdgeKeys = new Set()
  for (const [id, pid] of displayParent) {
    // 只有实际按该父子关系绘制的边才算生成树边；被提升到上级分组的设备其原下挂边按额外虚线展示
    if (parentOf.get(id) === pid) treeEdgeKeys.add(id < pid ? `${id}|${pid}` : `${pid}|${id}`)
  }
  const centerOf = new Map()
  for (const c of coreCards) centerOf.set(c.node.id, { x: c.x + c.w / 2, y: c.y + c.h / 2 })
  for (const blk of directBlocks) for (const ic of blk.icons) centerOf.set(ic.node.id, { x: ic.cx, y: ic.y + iconH / 2 })
  for (const r of rows) {
    if (r.node) centerOf.set(r.node.id, { x: r.x + r.w / 2, y: r.y + r.h / 2 })
    for (const ic of r.children) {
      centerOf.set(ic.node.id, { x: ic.cx, y: ic.y + iconH / 2 })
      for (const sn of ic.nested || []) centerOf.set(sn.node.id, { x: sn.cx, y: sn.y + iconH / 2 })
    }
  }
  const extraLinks = []
  const seenExtra = new Set()
  for (const e of allEdges) {
    if (e.source === e.target) continue
    if (coreIds.has(e.source) && coreIds.has(e.target)) continue
    const key = e.source < e.target ? `${e.source}|${e.target}` : `${e.target}|${e.source}`
    if (treeEdgeKeys.has(key) || seenExtra.has(key)) continue
    const a = centerOf.get(e.source)
    const b = centerOf.get(e.target)
    if (!a || !b) continue
    seenExtra.add(key)
    const dx = b.x - a.x
    const dy = b.y - a.y
    const len = Math.hypot(dx, dy) || 1
    const off = (extraLinks.length % 2 ? 1 : -1) * Math.min(26, len * 0.08)
    const cx = (a.x + b.x) / 2 + (-dy / len) * off
    const cy = (a.y + b.y) / 2 + (dx / len) * off
    extraLinks.push({ path: `M ${a.x} ${a.y} Q ${cx} ${cy} ${b.x} ${b.y}` })
    if (extraLinks.length >= 240) break
  }

  const groupCount = rowDefs.filter((r) => r.node).length
  const leafCount = allNodes.length - cores.length - groupCount
  const subtitleParts = [
    netName ? `网络：${netName}` : '',
    rootNode ? `根设备：${rootNode.label || rootNode.ip}` : '',
    `核心/骨干 ${cores.length} 台`,
    groupCount ? `汇聚/分组 ${groupCount} 台` : '',
    `末端 ${leafCount} 台`,
    `层级 ${maxDepth + 2} 层`,
  ].filter(Boolean)
  const height = maxRowY + 78
  // 页脚图例按画布宽度截取，避免核心过多时重叠
  const legendStep = 190
  const legendMax = Math.max(1, Math.floor((width - marginX * 2 - 260) / legendStep) + 1)
  const legend = cores.slice(0, legendMax).map((c, i) => ({
    color: colorOfCore.get(c.id),
    label: truncate(c.label || c.ip, 18),
    x: marginX + i * legendStep,
  }))

  return {
    width,
    height,
    marginX,
    cores: coreCards,
    legend,
    tierLinks,
    directBlocks,
    topShift,
    extraLinks,
    buses,
    rows,
    maxDepth,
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
  const availW = Math.max(320, stage.clientWidth - 24)
  const availH = Math.max(260, stage.clientHeight - 24)
  const scale = Math.min(availW / l.width, availH / l.height)
  zoom.value = Math.max(0.15, Math.min(1.45, Math.floor(scale * 100) / 100))
}

function fitWidth() {
  const stage = stageRef.value
  const l = layout.value
  if (!stage || !l) return
  const availW = Math.max(320, stage.clientWidth - 24)
  zoom.value = Math.max(0.15, Math.min(1.45, Math.floor((availW / l.width) * 100) / 100))
  nextTick(() => { if (stageRef.value) stageRef.value.scrollLeft = 0 })
}

function refitAfterResize() {
  nextTick(() => setTimeout(() => { if (fsMode.value) fitView() }, 120))
}

function onFullscreenChange() {
  if (!document.fullscreenElement && fsMode.value && usingNativeFs) {
    usingNativeFs = false
    fsMode.value = false
    refitAfterResize()
  }
}

function enterFullscreen() {
  fsMode.value = true
  usingNativeFs = false
  document.addEventListener('fullscreenchange', onFullscreenChange)
  const el = fsRoot.value
  if (el?.requestFullscreen) {
    el.requestFullscreen().then(() => { usingNativeFs = true }).catch(() => { usingNativeFs = false })
  }
  refitAfterResize()
}

function exitFullscreen() {
  if (document.fullscreenElement) document.exitFullscreen?.().catch(() => {})
  usingNativeFs = false
  fsMode.value = false
  document.removeEventListener('fullscreenchange', onFullscreenChange)
  refitAfterResize()
}

function toggleFullscreen() {
  if (fsMode.value) exitFullscreen()
  else enterFullscreen()
}

function onGuideKeydown(e) {
  if (e.key === 'Escape' && radial.visible) {
    hideRadial()
    e.preventDefault()
    return
  }
  if (e.key === 'Escape' && fsMode.value && !document.fullscreenElement) {
    exitFullscreen()
    e.preventDefault()
  }
}

function zoomIn() {
  zoom.value = Math.min(2.4, Math.round((zoom.value + 0.1) * 100) / 100)
}
function zoomOut() {
  zoom.value = Math.max(0.15, Math.round((zoom.value - 0.1) * 100) / 100)
}

function onWheel(e) {
  const stage = stageRef.value
  if (!stage) return
  hideRadial()
  const old = zoom.value
  const factor = e.deltaY > 0 ? 0.9 : 1.1
  const next = Math.max(0.15, Math.min(2.4, Math.round(old * factor * 100) / 100))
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
  window.addEventListener('keydown', onGuideKeydown)
  document.addEventListener('pointerdown', onDocumentPointerDown)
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
  window.removeEventListener('keydown', onGuideKeydown)
  document.removeEventListener('pointerdown', onDocumentPointerDown)
  document.removeEventListener('fullscreenchange', onFullscreenChange)
})

defineExpose({ refresh: loadData })
</script>

<style scoped>
.guide-view {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
  overflow: hidden;
}
.guide-view.fs-mode {
  position: fixed;
  inset: 0;
  z-index: 2100;
  margin: 0;
  padding: 10px 14px;
  background: var(--el-bg-color-page, #f5f7fa);
  height: auto;
  max-width: none;
  overflow: hidden;
}
.guide-view.fs-mode .guide-stage {
  min-height: 0;
}
.guide-toolbar {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding: 8px 12px;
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
  padding: 8px;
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
.guide-radial {
  position: fixed;
  z-index: 2300;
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
