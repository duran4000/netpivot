<template>
  <div class="noc">
    <header class="noc-head">
      <div class="noc-brand">
        <div class="noc-logo">N</div>
        <div>
          <div class="noc-title">NetPivot · 网络运维大屏</div>
          <div class="noc-sub">{{ health?.updated_at || '' }} 更新 · 自动刷新 30s</div>
        </div>
      </div>
      <div class="noc-controls">
        <el-select v-model="network" size="small" placeholder="选择网络" class="noc-select" @change="onNetworkChange">
          <el-option v-for="n in networks" :key="n.network" :label="n.network" :value="n.network" />
        </el-select>
        <div class="noc-slides">
          <button v-for="(s, i) in slides" :key="s.key" class="noc-slide-btn" :class="{ active: current === i }" @click="goSlide(i)">
            {{ s.label }}
          </button>
        </div>
        <el-switch v-model="autoPlay" size="small" active-text="轮播" class="noc-switch" />
        <button class="noc-icon-btn" :title="isFull ? '退出全屏' : '全屏'" @click="toggleFullscreen">
          <el-icon :size="17"><FullScreen /></el-icon>
        </button>
        <button class="noc-exit" @click="exitNoc">退出大屏</button>
        <div class="noc-clock">{{ clock }}</div>
      </div>
    </header>

    <main class="noc-body" v-loading="loading">
      <!-- 总览 -->
      <section v-if="slides[current]?.key === 'overview'" class="slide-overview">
        <div class="ov-left">
          <div class="score-card">
            <div class="score-ring" :style="{ background: ringStyle }">
              <div class="score-inner">
                <div class="score-num">{{ health?.score ?? '--' }}</div>
                <div class="score-label">健康分</div>
              </div>
            </div>
            <div class="score-meta">
              <div class="score-level" :class="'lv-' + (health?.level || 'warn')">{{ health?.level_label || '加载中' }}</div>
              <div class="score-net">{{ network || '全部网络' }}</div>
              <div class="score-updated">{{ health?.updated_at || '-' }}</div>
            </div>
          </div>
          <div class="dims-grid">
            <div v-for="d in health?.dimensions || []" :key="d.key" class="dim-card" :class="'st-' + d.status">
              <div class="dim-top">
                <span>{{ d.label }}</span>
                <b>{{ d.score }}</b>
              </div>
              <div class="dim-bar"><i :style="{ width: Math.max(0, Math.min(100, d.score)) + '%' }"></i></div>
              <div class="dim-detail">{{ d.detail }}</div>
            </div>
          </div>
        </div>
        <div class="ov-right">
          <div class="metric-row">
            <div class="metric-card"><span>已解析设备</span><b>{{ health?.raw?.devices ?? overview?.counts?.assets ?? 0 }}</b></div>
            <div class="metric-card"><span>LLDP 邻居</span><b>{{ health?.raw?.lldp ?? overview?.counts?.lldp ?? 0 }}</b></div>
            <div class="metric-card"><span>端口 UP / 总数</span><b>{{ health?.raw?.ports_up ?? 0 }} / {{ (health?.raw?.ports_up || 0) + (health?.raw?.ports_down || 0) }}</b></div>
            <div class="metric-card"><span>IP 使用率</span><b>{{ health?.raw?.ip?.utilization ?? overview?.ipam?.utilization ?? 0 }}%</b></div>
            <div class="metric-card warn"><span>冲突 / 异常</span><b>{{ health?.raw?.ip?.conflicts ?? 0 }}</b></div>
            <div class="metric-card warn"><span>未登记占用</span><b>{{ health?.raw?.ip?.unregistered ?? 0 }}</b></div>
            <div class="metric-card danger"><span>未关闭告警</span><b>{{ health?.raw?.alerts?.active ?? openAlerts.length }}</b></div>
            <div class="metric-card"><span>24h 变更</span><b>{{ overview?.changes_24h ?? 0 }}</b></div>
          </div>
          <div class="ov-lists">
            <div class="list-panel">
              <div class="panel-head">最新告警</div>
              <div v-for="a in openAlerts.slice(0, 6)" :key="a.id" class="row-item" :class="'sev-' + a.severity">
                <span class="row-tag">{{ a.severity_label }}</span>
                <span class="row-title ellipsis">{{ a.title }}</span>
                <span class="row-time">{{ (a.last_seen || '').slice(5, 16) }}</span>
              </div>
              <div v-if="!openAlerts.length" class="empty-tip">当前没有未关闭告警</div>
            </div>
            <div class="list-panel">
              <div class="panel-head">近期变更</div>
              <div v-for="c in recentChanges.slice(0, 6)" :key="c.id" class="row-item" :class="'sev-' + (c.severity === 'warning' ? 'warning' : 'info')">
                <span class="row-tag">{{ catLabel(c.category) }}</span>
                <span class="row-title ellipsis">{{ c.device_ip }} · {{ c.title }}</span>
                <span class="row-time">{{ (c.created_at || '').slice(5, 16) }}</span>
              </div>
              <div v-if="!recentChanges.length" class="empty-tip">暂无变更记录</div>
            </div>
          </div>
        </div>
      </section>

      <!-- 拓扑 -->
      <section v-else-if="slides[current]?.key === 'topology'" class="slide-topology">
        <div class="topo-bar">
          <span class="panel-head" style="margin: 0">网络拓扑 · {{ network || '-' }}</span>
          <span class="topo-stats" v-if="graph?.stats">
            节点 {{ graph.stats.nodes }} · 纳管 {{ graph.stats.managedNodes }} · 未纳管 {{ graph.stats.unmanagedNodes }} ·
            链路 {{ graph.stats.edges }} · 双向 {{ graph.stats.mutualEdges }}
          </span>
        </div>
        <div class="topo-canvas">
          <TopologyGraph v-if="graph && graph.nodes?.length" :graph="graph" layout="TB" :show-edge-labels="false" :show-unmanaged="false" />
          <div v-else class="empty-tip" style="padding-top: 20vh">当前网络暂无拓扑数据</div>
        </div>
      </section>

      <!-- 运行态势 -->
      <section v-else-if="slides[current]?.key === 'ops'" class="slide-ops">
        <div class="ops-panel wide">
          <div class="panel-head">异常端口（高负载 / 错包 / STP 阻塞）</div>
          <div v-if="problemPorts.length" class="problem-list">
            <div v-for="(p, i) in problemPorts.slice(0, 10)" :key="i" class="problem-row" :class="p.severity">
              <span class="row-tag">{{ p.severity === 'critical' ? '严重' : '关注' }}</span>
              <span class="prob-dev">{{ p.hostname }} <em class="mono">{{ p.device_ip }}</em></span>
              <span class="prob-port mono">{{ p.port }}</span>
              <span class="prob-reason">{{ p.reasons.join('；') }}</span>
            </div>
          </div>
          <div v-else class="empty-tip">未发现高负载、错包或 STP 阻塞端口</div>
        </div>
        <div class="ops-panel">
          <div class="panel-head">端口墙概览</div>
          <div class="ops-stats">
            <div><b>{{ portWall?.totals?.devices || 0 }}</b><span>设备</span></div>
            <div><b>{{ portWall?.totals?.ports || 0 }}</b><span>端口</span></div>
            <div class="good"><b>{{ portWall?.totals?.up || 0 }}</b><span>UP</span></div>
            <div><b>{{ portWall?.totals?.down || 0 }}</b><span>DOWN</span></div>
            <div><b>{{ portWall?.totals?.terminals || 0 }}</b><span>接入终端</span></div>
            <div class="warn"><b>{{ portWall?.totals?.high_util || 0 }}</b><span>高负载</span></div>
            <div class="danger"><b>{{ portWall?.totals?.errors || 0 }}</b><span>错包端口</span></div>
          </div>
          <div class="mini-devices">
            <div v-for="d in (portWall?.devices || []).slice(0, 12)" :key="d.device_ip" class="mini-dev">
              <div class="mini-dev-head">
                <span class="ellipsis">{{ d.hostname }}</span>
                <span class="mini-dev-count">{{ d.counts.up }}/{{ d.counts.total }}</span>
              </div>
              <div class="mini-bars">
                <i v-for="p in d.ports" :key="p.id" :class="p.status === 'up' ? (p.in_errors || p.out_errors ? 'err' : Math.max(p.in_util, p.out_util) >= 80 ? 'high' : 'up') : p.stp_blocking ? 'block' : 'down'"></i>
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- 告警与待办 -->
      <section v-else class="slide-alerts">
        <div class="ops-panel wide">
          <div class="panel-head">未关闭告警（{{ openAlerts.length }}）</div>
          <div v-if="openAlerts.length" class="alert-rows">
            <div v-for="a in openAlerts.slice(0, 9)" :key="a.id" class="alert-row" :class="'sev-' + a.severity">
              <span class="row-tag">{{ a.severity_label }}</span>
              <div class="alert-row-main">
                <div class="alert-row-title">{{ a.title }}</div>
                <div class="alert-row-detail ellipsis">{{ a.detail }}</div>
              </div>
              <div class="alert-row-meta">
                <span>{{ a.network_name || '-' }}</span>
                <span>{{ (a.last_seen || '').slice(5, 16) }}</span>
              </div>
            </div>
          </div>
          <div v-else class="empty-tip">当前没有未关闭告警</div>
        </div>
        <div class="ops-panel">
          <div class="panel-head">待办事项</div>
          <div class="todo-grid">
            <div class="todo-card">
              <b>{{ overview?.pending?.requests || 0 }}</b>
              <span>网络使用申请待审批</span>
            </div>
            <div class="todo-card">
              <b>{{ overview?.pending?.registrations || 0 }}</b>
              <span>注册申请待审批</span>
            </div>
            <div class="todo-card">
              <b>{{ health?.raw?.topology?.articulations ?? 0 }}</b>
              <span>关键节点（割点）</span>
            </div>
            <div class="todo-card">
              <b>{{ health?.raw?.stp_blocking ?? 0 }}</b>
              <span>STP 阻塞端口</span>
            </div>
          </div>
          <div class="panel-head" style="margin-top: 14px">IP 地址态势</div>
          <div class="ip-bars">
            <div class="ip-bar-row">
              <span>已分配</span>
              <div class="ip-bar"><i class="allocated" :style="{ width: pct(overview?.ipam?.allocated, overview?.ipam?.total_ips) }"></i></div>
              <b>{{ overview?.ipam?.allocated || 0 }}</b>
            </div>
            <div class="ip-bar-row">
              <span>已观测未登记</span>
              <div class="ip-bar"><i class="observed" :style="{ width: pct(overview?.ipam?.observed, overview?.ipam?.total_ips) }"></i></div>
              <b>{{ overview?.ipam?.observed || 0 }}</b>
            </div>
            <div class="ip-bar-row">
              <span>空闲</span>
              <div class="ip-bar"><i class="free" :style="{ width: pct(overview?.ipam?.free, overview?.ipam?.total_ips) }"></i></div>
              <b>{{ overview?.ipam?.free || 0 }}</b>
            </div>
          </div>
        </div>
      </section>
    </main>
  </div>
</template>

<script setup>
import { computed, defineAsyncComponent, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { FullScreen } from '@element-plus/icons-vue'
import { get, qs } from '../api'
import { applyTheme, appState, refreshOverview, setCurrentNetwork } from '../store'

const TopologyGraph = defineAsyncComponent(() => import('../components/TopologyGraph.vue'))

const router = useRouter()
const slides = [
  { key: 'overview', label: '总览驾驶舱' },
  { key: 'topology', label: '网络拓扑' },
  { key: 'ops', label: '运行态势' },
  { key: 'alerts', label: '告警与待办' },
]
const current = ref(0)
const autoPlay = ref(true)
const loading = ref(false)
const health = ref(null)
const overview = ref(null)
const openAlerts = ref([])
const recentChanges = ref([])
const portWall = ref(null)
const graph = ref(null)
const network = ref(appState.currentNetwork || '')
const networks = computed(() => appState.networks || [])
const clock = ref('')
const isFull = ref(false)

const COLOR = { good: '#22c55e', warn: '#f59e0b', bad: '#ef4444', info: '#38bdf8' }
const ringStyle = computed(() => {
  const score = Number(health.value?.score ?? 0)
  const color = { good: '#22c55e', warn: '#f59e0b', bad: '#ef4444' }[health.value?.level] || '#38bdf8'
  return { background: `conic-gradient(${color} ${Math.max(0, Math.min(100, score)) * 3.6}deg, rgba(148,163,184,0.18) 0)` }
})
const problemPorts = computed(() => {
  const out = []
  for (const d of portWall.value?.devices || []) {
    for (const p of d.ports || []) {
      const reasons = []
      if (Math.max(p.in_util || 0, p.out_util || 0) >= 80) reasons.push(`利用率 ${Math.round(Math.max(p.in_util || 0, p.out_util || 0))}%`)
      if ((p.in_errors || 0) + (p.out_errors || 0) > 0) reasons.push(`错包 ${(p.in_errors || 0) + (p.out_errors || 0)}`)
      if (p.stp_blocking) reasons.push(`STP ${p.stp_state}`)
      if (!reasons.length) continue
      out.push({
        hostname: d.hostname, device_ip: d.device_ip, port: p.name, reasons,
        severity: Math.max(p.in_util || 0, p.out_util || 0) >= 90 || p.stp_blocking ? 'critical' : 'warning',
      })
    }
  }
  out.sort((a, b) => (a.severity === 'critical' ? 0 : 1) - (b.severity === 'critical' ? 0 : 1))
  return out
})

function catLabel(c) {
  return { device: '设备', link: '链路', port: '端口', terminal: '终端', config: '配置' }[c] || c || '变更'
}
function pct(part, total) {
  if (!total) return '0%'
  return `${Math.min(100, Math.round((part || 0) / total * 100))}%`
}

function tickClock() {
  const d = new Date()
  clock.value = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}:${String(d.getSeconds()).padStart(2, '0')}`
}

async function refreshAll() {
  const net = network.value || appState.currentNetwork || ''
  loading.value = !health.value
  try {
    const requests = [
      get(`/api/health/overview${qs({ network: net })}`),
      get('/api/alerts?status=active&page_size=20'),
      get(`/api/changes${qs({ network: net, page_size: 10 })}`),
      get(`/api/ops/ports/wall${qs({ network: net })}`),
      get('/api/overview'),
    ]
    const [h, a, c, w, ov] = await Promise.allSettled(requests)
    if (h.status === 'fulfilled') health.value = h.value
    if (a.status === 'fulfilled') openAlerts.value = a.value.items || []
    if (c.status === 'fulfilled') recentChanges.value = c.value.items || []
    if (w.status === 'fulfilled') portWall.value = w.value
    if (ov.status === 'fulfilled') {
      overview.value = ov.value
      appState.overview = ov.value
      appState.networks = ov.value.networks || []
    }
    if (net) {
      try {
        graph.value = await get(`/api/topology/${encodeURIComponent(net)}`)
      } catch {
        graph.value = null
      }
    }
  } finally {
    loading.value = false
  }
}

function onNetworkChange(val) {
  setCurrentNetwork(val)
  refreshAll()
}

function goSlide(i) {
  current.value = i
}
function toggleFullscreen() {
  if (!document.fullscreenElement) {
    document.documentElement.requestFullscreen?.().then(() => (isFull.value = true)).catch(() => {})
  } else {
    document.exitFullscreen?.().then(() => (isFull.value = false)).catch(() => {})
  }
}
function exitNoc() {
  if (document.fullscreenElement) document.exitFullscreen?.().catch(() => {})
  router.push('/dashboard')
}

function onFullscreenChange() {
  isFull.value = Boolean(document.fullscreenElement)
}

let rotateTimer = null
let refreshTimer = null
let clockTimer = null

watch(autoPlay, (on) => {
  if (rotateTimer) clearInterval(rotateTimer)
  rotateTimer = null
  if (on) {
    rotateTimer = setInterval(() => {
      current.value = (current.value + 1) % slides.length
    }, 12000)
  }
})

onMounted(async () => {
  document.documentElement.classList.add('dark')
  document.addEventListener('fullscreenchange', onFullscreenChange)
  tickClock()
  clockTimer = setInterval(tickClock, 1000)
  if (!appState.networks.length) {
    try {
      await refreshOverview()
    } catch {
      /* ignore */
    }
  }
  if (appState.currentNetwork) network.value = appState.currentNetwork
  await refreshAll()
  refreshTimer = setInterval(refreshAll, 30000)
  if (autoPlay.value) {
    rotateTimer = setInterval(() => {
      current.value = (current.value + 1) % slides.length
    }, 12000)
  }
})

onBeforeUnmount(() => {
  document.removeEventListener('fullscreenchange', onFullscreenChange)
  if (rotateTimer) clearInterval(rotateTimer)
  if (refreshTimer) clearInterval(refreshTimer)
  if (clockTimer) clearInterval(clockTimer)
  applyTheme(appState.theme)
})
</script>

<style scoped>
.noc {
  position: fixed;
  inset: 0;
  background: radial-gradient(circle at 20% 0%, #10213b 0%, #070d19 45%, #060a14 100%);
  color: #e2e8f0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  font-family: -apple-system, 'Segoe UI', 'Microsoft YaHei', sans-serif;
}
.noc-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  padding: 12px 22px;
  border-bottom: 1px solid rgba(148, 163, 184, 0.15);
  background: rgba(8, 15, 29, 0.75);
  backdrop-filter: blur(6px);
  flex-wrap: wrap;
}
.noc-brand {
  display: flex;
  align-items: center;
  gap: 12px;
}
.noc-logo {
  width: 40px;
  height: 40px;
  border-radius: 11px;
  background: linear-gradient(135deg, #38bdf8, #2563eb);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 20px;
  font-weight: 800;
  color: #fff;
  box-shadow: 0 0 22px rgba(56, 189, 248, 0.4);
}
.noc-title {
  font-size: 17px;
  font-weight: 700;
  letter-spacing: 0.5px;
  color: #f8fafc;
}
.noc-sub {
  font-size: 11px;
  color: #7dd3fc;
  margin-top: 2px;
}
.noc-controls {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.noc-select {
  width: 150px;
}
.noc-select :deep(.el-select__wrapper) {
  background: rgba(30, 41, 59, 0.8);
  box-shadow: 0 0 0 1px rgba(148, 163, 184, 0.25) inset;
}
.noc-select :deep(.el-select__selected-item) {
  color: #e2e8f0;
}
.noc-slides {
  display: flex;
  gap: 4px;
  background: rgba(30, 41, 59, 0.7);
  padding: 3px;
  border-radius: 9px;
}
.noc-slide-btn {
  border: none;
  background: transparent;
  color: #94a3b8;
  font-size: 12.5px;
  padding: 5px 12px;
  border-radius: 7px;
  cursor: pointer;
  transition: all 0.15s;
}
.noc-slide-btn.active {
  background: linear-gradient(135deg, #2563eb, #0ea5e9);
  color: #fff;
  font-weight: 600;
}
.noc-icon-btn {
  border: 1px solid rgba(148, 163, 184, 0.25);
  background: rgba(30, 41, 59, 0.7);
  color: #cbd5e1;
  border-radius: 7px;
  padding: 5px 7px;
  cursor: pointer;
  display: inline-flex;
}
.noc-exit {
  border: 1px solid rgba(248, 113, 113, 0.4);
  background: rgba(127, 29, 29, 0.35);
  color: #fecaca;
  border-radius: 7px;
  padding: 5px 12px;
  font-size: 12px;
  cursor: pointer;
}
.noc-clock {
  font-family: Consolas, monospace;
  font-size: 13px;
  color: #93c5fd;
  letter-spacing: 0.5px;
}
.noc-body {
  flex: 1;
  min-height: 0;
  padding: 16px 22px 20px;
  overflow: hidden;
}
.noc-body > section {
  height: 100%;
}
.panel-head {
  font-size: 13px;
  font-weight: 600;
  color: #7dd3fc;
  letter-spacing: 0.4px;
  margin-bottom: 10px;
}
.empty-tip {
  color: #64748b;
  font-size: 13px;
  text-align: center;
  padding: 30px 0;
}

/* 总览 */
.slide-overview {
  display: grid;
  grid-template-columns: minmax(0, 1.05fr) minmax(0, 1fr);
  gap: 16px;
  min-height: 0;
}
.ov-left, .ov-right {
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: 14px;
  overflow: hidden;
}
.score-card {
  display: flex;
  align-items: center;
  gap: 22px;
  background: rgba(15, 23, 42, 0.72);
  border: 1px solid rgba(148, 163, 184, 0.18);
  border-radius: 14px;
  padding: 16px 20px;
}
.score-ring {
  width: 128px;
  height: 128px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  filter: drop-shadow(0 0 16px rgba(56, 189, 248, 0.25));
}
.score-inner {
  width: 98px;
  height: 98px;
  border-radius: 50%;
  background: #0b1426;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
}
.score-num {
  font-size: 34px;
  font-weight: 800;
  line-height: 1.05;
  color: #f8fafc;
}
.score-label {
  font-size: 11px;
  color: #94a3b8;
  margin-top: 2px;
}
.score-level {
  font-size: 22px;
  font-weight: 700;
}
.score-level.lv-good { color: #4ade80; }
.score-level.lv-warn { color: #fbbf24; }
.score-level.lv-bad { color: #f87171; }
.score-net {
  font-size: 14px;
  color: #e2e8f0;
  margin-top: 6px;
}
.score-updated {
  font-size: 11.5px;
  color: #64748b;
  margin-top: 4px;
}
.dims-grid {
  flex: 1;
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(190px, 1fr));
  gap: 10px;
  overflow: auto;
  align-content: start;
}
.dim-card {
  background: rgba(15, 23, 42, 0.65);
  border: 1px solid rgba(148, 163, 184, 0.14);
  border-radius: 11px;
  padding: 11px 13px;
}
.dim-top {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  font-size: 12.5px;
  color: #cbd5e1;
}
.dim-top b {
  font-size: 17px;
  color: #f8fafc;
}
.dim-bar {
  height: 6px;
  background: rgba(148, 163, 184, 0.16);
  border-radius: 99px;
  overflow: hidden;
  margin: 7px 0 6px;
}
.dim-bar i {
  display: block;
  height: 100%;
  border-radius: 99px;
  background: #38bdf8;
  transition: width 0.4s;
}
.dim-card.st-good .dim-bar i { background: #22c55e; }
.dim-card.st-warn .dim-bar i { background: #f59e0b; }
.dim-card.st-bad .dim-bar i { background: #ef4444; }
.dim-detail {
  font-size: 11px;
  color: #94a3b8;
  line-height: 1.5;
  overflow: hidden;
  text-overflow: ellipsis;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}
.metric-row {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 10px;
}
.metric-card {
  background: rgba(15, 23, 42, 0.72);
  border: 1px solid rgba(148, 163, 184, 0.16);
  border-radius: 11px;
  padding: 12px 14px;
}
.metric-card span {
  display: block;
  font-size: 11.5px;
  color: #94a3b8;
}
.metric-card b {
  display: block;
  font-size: 24px;
  font-weight: 700;
  color: #f8fafc;
  margin-top: 4px;
}
.metric-card.warn b { color: #fbbf24; }
.metric-card.danger b { color: #f87171; }
.ov-lists {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
}
.list-panel {
  background: rgba(15, 23, 42, 0.65);
  border: 1px solid rgba(148, 163, 184, 0.14);
  border-radius: 11px;
  padding: 12px 14px;
  overflow: auto;
  min-height: 0;
}
.row-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 0;
  border-bottom: 1px dashed rgba(148, 163, 184, 0.12);
  font-size: 12px;
}
.row-item:last-child {
  border-bottom: none;
}
.row-tag {
  font-size: 10.5px;
  padding: 1px 6px;
  border-radius: 5px;
  background: rgba(56, 189, 248, 0.16);
  color: #7dd3fc;
  flex-shrink: 0;
}
.row-item.sev-critical .row-tag { background: rgba(239, 68, 68, 0.22); color: #fca5a5; }
.row-item.sev-warning .row-tag { background: rgba(245, 158, 11, 0.2); color: #fcd34d; }
.row-title {
  flex: 1;
  min-width: 0;
  color: #cbd5e1;
}
.row-time {
  color: #64748b;
  font-size: 11px;
  flex-shrink: 0;
}

/* 拓扑 */
.slide-topology {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-height: 0;
}
.topo-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  background: rgba(15, 23, 42, 0.65);
  border: 1px solid rgba(148, 163, 184, 0.14);
  border-radius: 11px;
  padding: 10px 14px;
}
.topo-stats {
  font-size: 12px;
  color: #94a3b8;
}
.topo-canvas {
  flex: 1;
  min-height: 0;
  background: rgba(15, 23, 42, 0.55);
  border: 1px solid rgba(148, 163, 184, 0.14);
  border-radius: 12px;
  overflow: hidden;
  padding: 6px;
}
.topo-canvas > :deep(.cy-container) {
  height: 100%;
  border: none;
  background: transparent !important;
}

/* 运行态势 */
.slide-ops, .slide-alerts {
  display: grid;
  grid-template-columns: 1.3fr 1fr;
  gap: 14px;
  min-height: 0;
}
.ops-panel {
  background: rgba(15, 23, 42, 0.68);
  border: 1px solid rgba(148, 163, 184, 0.16);
  border-radius: 13px;
  padding: 14px 16px;
  overflow: auto;
  min-height: 0;
}
.problem-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 0;
  border-bottom: 1px dashed rgba(148, 163, 184, 0.14);
  font-size: 12.5px;
}
.problem-row.critical .row-tag { background: rgba(239, 68, 68, 0.22); color: #fca5a5; }
.problem-row.warning .row-tag { background: rgba(245, 158, 11, 0.2); color: #fcd34d; }
.prob-dev { min-width: 170px; color: #e2e8f0; }
.prob-dev em { color: #64748b; font-style: normal; font-size: 11px; margin-left: 4px; }
.prob-port { min-width: 120px; color: #7dd3fc; }
.prob-reason { flex: 1; color: #fbbf24; }
.ops-stats {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 8px;
  margin-bottom: 12px;
}
.ops-stats > div {
  background: rgba(30, 41, 59, 0.55);
  border-radius: 8px;
  padding: 8px;
  text-align: center;
}
.ops-stats b { display: block; font-size: 19px; color: #f8fafc; }
.ops-stats span { font-size: 10.5px; color: #94a3b8; }
.ops-stats .good b { color: #4ade80; }
.ops-stats .warn b { color: #fbbf24; }
.ops-stats .danger b { color: #f87171; }
.mini-devices {
  display: flex;
  flex-direction: column;
  gap: 7px;
}
.mini-dev {
  background: rgba(30, 41, 59, 0.4);
  border-radius: 8px;
  padding: 6px 8px;
}
.mini-dev-head {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  font-size: 11.5px;
  color: #cbd5e1;
  margin-bottom: 4px;
}
.mini-dev-count { color: #7dd3fc; flex-shrink: 0; }
.mini-bars {
  display: flex;
  flex-wrap: wrap;
  gap: 2px;
}
.mini-bars i {
  width: 7px;
  height: 7px;
  border-radius: 2px;
  background: #334155;
  display: inline-block;
}
.mini-bars i.up { background: #22c55e; }
.mini-bars i.high { background: #f59e0b; }
.mini-bars i.err { background: #ef4444; }
.mini-bars i.block { background: #ef4444; }

/* 告警与待办 */
.alert-row {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 10px 0;
  border-bottom: 1px dashed rgba(148, 163, 184, 0.14);
}
.alert-row.sev-critical .row-tag { background: rgba(239, 68, 68, 0.22); color: #fca5a5; }
.alert-row.sev-warning .row-tag { background: rgba(245, 158, 11, 0.2); color: #fcd34d; }
.alert-row-main { flex: 1; min-width: 0; }
.alert-row-title { font-size: 13px; font-weight: 600; color: #f1f5f9; }
.alert-row-detail { font-size: 11.5px; color: #94a3b8; margin-top: 2px; }
.alert-row-meta {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 2px;
  font-size: 11px;
  color: #64748b;
  flex-shrink: 0;
}
.todo-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
}
.todo-card {
  background: rgba(30, 41, 59, 0.55);
  border-radius: 10px;
  padding: 12px;
  text-align: center;
}
.todo-card b {
  display: block;
  font-size: 26px;
  color: #7dd3fc;
}
.todo-card span {
  font-size: 11.5px;
  color: #94a3b8;
}
.ip-bars {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.ip-bar-row {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 12px;
  color: #cbd5e1;
}
.ip-bar-row > span {
  width: 98px;
  flex-shrink: 0;
}
.ip-bar {
  flex: 1;
  height: 8px;
  background: rgba(148, 163, 184, 0.16);
  border-radius: 99px;
  overflow: hidden;
}
.ip-bar i {
  display: block;
  height: 100%;
  border-radius: 99px;
}
.ip-bar i.allocated { background: #22c55e; }
.ip-bar i.observed { background: #f59e0b; }
.ip-bar i.free { background: #64748b; }
.ip-bar-row b {
  width: 52px;
  text-align: right;
  color: #f8fafc;
}
</style>
