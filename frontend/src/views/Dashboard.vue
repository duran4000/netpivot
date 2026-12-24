<template>
  <div class="page dashboard-page">
    <div class="page-header">
      <div>
        <h2 class="page-title">系统总览</h2>
        <div class="page-subtitle">网络健康驾驶舱：健康分、风险维度、告警与变更趋势、IPAM 与网络状态一屏掌握</div>
      </div>
      <div class="page-actions">
        <el-button :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
        <el-button :icon="FirstAidKit" @click="$router.push('/diagnose')">排障向导</el-button>
        <el-button :icon="FullScreen" @click="$router.push('/noc')">大屏模式</el-button>
        <el-button v-if="isAdmin" :icon="Download" @click="$router.push('/collect')">采集中心</el-button>
        <el-button type="primary" :icon="Share" @click="goTopology()">打开网络拓扑</el-button>
      </div>
    </div>

    <el-alert v-if="loadError" type="error" :closable="false" show-icon class="load-error" style="margin-bottom: 12px">
      <template #title>
        总览数据加载失败：{{ loadError }}
        <el-button link type="primary" size="small" style="margin-left: 8px" @click="load">重试</el-button>
      </template>
    </el-alert>

    <!-- 新手管理员引导入口 -->
    <div v-if="isAdmin && onboarding && !onboarding.initialized" class="card onboard-banner">
      <div class="ob-icon"><el-icon :size="22"><Compass /></el-icon></div>
      <div class="ob-main">
        <div class="ob-title">项目尚未完成初始化（{{ onboarding.progress }}%）</div>
        <div class="ob-desc">
          已完成 {{ onboarding.completed }}/{{ onboarding.total }} 个必要步骤：修改默认密码 → 创建网络 → 准备快照 → 解析快照。
          可前往新手引导逐步完成，或一键加载脱敏演示数据立即体验拓扑、端口面板、终端追踪与排障向导。
        </div>
      </div>
      <el-button type="primary" @click="$router.push('/onboarding')">前往新手引导</el-button>
    </div>

    <!-- 管理员待办提醒 -->
    <div v-if="isAdmin && (pending.registrations > 0 || pending.requests > 0)" class="pending-row">
      <div v-if="pending.registrations > 0" class="pending-card" role="button" tabindex="0"
        @click="$router.push({ path: '/users', query: { tab: 'registrations' } })"
        @keydown.enter="$router.push({ path: '/users', query: { tab: 'registrations' } })"
        @keydown.space.prevent="$router.push({ path: '/users', query: { tab: 'registrations' } })">
        <div class="pending-icon warn"><el-icon :size="18"><UserFilled /></el-icon></div>
        <div class="pending-info">
          <div class="pending-title">有 {{ pending.registrations }} 条注册申请待审批</div>
          <div class="pending-desc">审批通过后将自动创建账号并下发随机密码</div>
        </div>
        <el-button size="small" type="primary" plain>去审批</el-button>
      </div>
      <div v-if="pending.requests > 0" class="pending-card" role="button" tabindex="0"
        @click="$router.push('/requests')"
        @keydown.enter="$router.push('/requests')"
        @keydown.space.prevent="$router.push('/requests')">
        <div class="pending-icon"><el-icon :size="18"><DocumentAdd /></el-icon></div>
        <div class="pending-info">
          <div class="pending-title">有 {{ pending.requests }} 条网络使用申请待审批</div>
          <div class="pending-desc">包括分配空闲 IP、绑定 / 解绑 IP-MAC</div>
        </div>
        <el-button size="small" type="primary" plain>去处理</el-button>
      </div>
    </div>

    <!-- 健康驾驶舱 -->
    <div class="card health-hero" v-loading="healthLoading && !health">
      <div class="hh-head">
        <div class="card-title">
          <el-icon><Odometer /></el-icon>
          网络健康驾驶舱
          <el-tag v-if="health" size="small" :type="healthLevelType(health.level)">{{ health.level_label }}</el-tag>
        </div>
        <div class="toolbar-row">
          <el-select v-model="healthScope" size="small" style="width: 160px" @change="loadHealth">
            <el-option label="全部网络" value="__all__" />
            <el-option v-for="n in networkList" :key="n.network" :label="n.network" :value="n.network" />
          </el-select>
          <span class="muted" v-if="health">更新于 {{ health.updated_at }}</span>
        </div>
      </div>
      <div class="hh-body">
        <div class="hh-score">
          <div class="ring" :style="ringStyle">
            <div class="ring-inner">
              <b :style="{ color: ringColor }">{{ health?.score ?? '--' }}</b>
              <span>健康分</span>
            </div>
          </div>
          <div class="hh-level" :class="'lv-' + (health?.level || 'warn')">{{ health?.level_label || '加载中' }}</div>
          <div class="hh-scope">{{ healthScope === '__all__' ? '全部网络' : healthScope }}</div>
          <div class="hh-chips" v-if="health">
            <span>设备 <b>{{ health.raw.devices }}</b></span>
            <span>LLDP <b>{{ health.raw.lldp }}</b></span>
            <span>端口 UP <b>{{ health.raw.ports_up }}</b></span>
            <span :class="{ warn: health.raw.alerts.active > 0 }">告警 <b>{{ health.raw.alerts.active }}</b></span>
          </div>
        </div>
        <div class="hh-dims">
          <div v-for="d in health?.dimensions || []" :key="d.key" class="dim-card" :class="'st-' + d.status"
            role="button" tabindex="0" @click="goDim(d)"
            @keydown.enter="goDim(d)" @keydown.space.prevent="goDim(d)">
            <div class="dim-head">
              <span class="dim-label">{{ d.label }}</span>
              <span class="dim-value">{{ d.value }}</span>
            </div>
            <div class="dim-score-row">
              <b :style="{ color: statusColor(d.status) }">{{ d.score }}</b>
              <span class="dim-weight">权重 {{ Math.round(d.weight * 100) }}%</span>
            </div>
            <div class="dim-bar"><i :style="{ width: Math.min(100, d.score) + '%', background: statusColor(d.status) }"></i></div>
            <div class="dim-detail">{{ d.detail }}</div>
          </div>
        </div>
      </div>
    </div>

    <!-- 趋势 / 告警 / 变更 -->
    <div class="insight-grid">
      <div class="card card-pad insight-card">
        <div class="card-head">
          <div class="card-title">趋势（最近解析批次）</div>
          <span class="muted">{{ (health?.trends || []).length }} 个采样点</span>
        </div>
        <template v-if="(health?.trends || []).length >= 2">
          <div class="trend-row">
            <div class="trend-label"><span class="dot score"></span>健康分</div>
            <svg class="spark" viewBox="0 0 300 46" preserveAspectRatio="none">
              <polyline :points="sparkPoints(health.trends.map((t) => t.score))" fill="none" stroke="#2563eb" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round" />
            </svg>
            <div class="trend-val">{{ health.trends[health.trends.length - 1].score }}</div>
          </div>
          <div class="trend-row">
            <div class="trend-label"><span class="dot util"></span>IP 使用率</div>
            <svg class="spark" viewBox="0 0 300 46" preserveAspectRatio="none">
              <polyline :points="sparkPoints(health.trends.map((t) => t.utilization))" fill="none" stroke="#f59e0b" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round" />
            </svg>
            <div class="trend-val">{{ health.trends[health.trends.length - 1].utilization }}%</div>
          </div>
          <div class="trend-row">
            <div class="trend-label"><span class="dot device"></span>已解析设备</div>
            <svg class="spark" viewBox="0 0 300 46" preserveAspectRatio="none">
              <polyline :points="sparkPoints(health.trends.map((t) => t.devices))" fill="none" stroke="#16a34a" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round" />
            </svg>
            <div class="trend-val">{{ health.trends[health.trends.length - 1].devices }}</div>
          </div>
          <div class="trend-axis">
            <span>{{ health.trends[0].t }}</span>
            <span>{{ health.trends[health.trends.length - 1].t }}</span>
          </div>
        </template>
        <el-empty v-else description="解析更多批次后将生成趋势曲线" :image-size="54" />
      </div>

      <div class="card card-pad insight-card">
        <div class="card-head">
          <div class="card-title">最新告警</div>
          <el-button link size="small" type="primary" @click="$router.push('/alerts')">告警中心</el-button>
        </div>
        <div v-if="(health?.recent_alerts || []).length" class="mini-list">
          <div v-for="a in health.recent_alerts" :key="a.id" class="mini-row" @click="$router.push('/alerts')">
            <el-tag size="small" :type="a.severity === 'critical' ? 'danger' : a.severity === 'warning' ? 'warning' : 'info'" effect="light">
              {{ severityLabel(a.severity) }}
            </el-tag>
            <div class="mini-main">
              <div class="mini-title ellipsis">{{ a.title }}</div>
              <div class="mini-sub ellipsis">{{ a.network_name || '-' }} · {{ (a.last_seen || '').slice(5, 16) }}</div>
            </div>
          </div>
        </div>
        <el-empty v-else description="当前没有未关闭告警" :image-size="54" />
      </div>

      <div class="card card-pad insight-card">
        <div class="card-head">
          <div class="card-title">最近变更</div>
          <el-button link size="small" type="primary" @click="$router.push('/changes')">变更中心</el-button>
        </div>
        <div v-if="(health?.recent_changes || []).length" class="mini-list">
          <div v-for="c in health.recent_changes" :key="c.id" class="mini-row" @click="$router.push({ path: '/changes', query: c.network_name ? { network: c.network_name } : {} })">
            <el-tag size="small" :type="c.severity === 'warning' ? 'warning' : 'info'" effect="plain">{{ catLabel(c.category) }}</el-tag>
            <div class="mini-main">
              <div class="mini-title ellipsis">{{ c.title }}</div>
              <div class="mini-sub ellipsis">{{ c.device_ip }} · {{ (c.created_at || '').slice(5, 16) }}</div>
            </div>
          </div>
        </div>
        <el-empty v-else description="暂无变更记录" :image-size="54" />
      </div>
    </div>

    <div class="stat-grid" style="margin-top: 14px">
      <div class="stat-card">
        <div class="stat-label">已解析网络</div>
        <div class="stat-value">{{ networkList.length }}</div>
        <div class="stat-hint" :title="overview?.snapshot_root">
          最近解析：{{ fmtDbTime(overview?.last_parsed_at) || '-' }}
        </div>
      </div>
      <div class="stat-card">
        <div class="stat-label">设备资产</div>
        <div class="stat-value">{{ overview?.counts?.assets ?? 0 }}</div>
        <div class="stat-hint">纳管设备库 {{ overview?.counts?.devices ?? 0 }} 台</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">LLDP 邻居记录</div>
        <div class="stat-value">{{ overview?.counts?.lldp ?? 0 }}</div>
        <div class="stat-hint">最近采集：{{ fmtDbTime(overview?.last_collect_at) || '-' }}</div>
      </div>
      <div class="stat-card clickable" @click="$router.push('/alerts')">
        <div class="stat-label">未关闭告警</div>
        <div class="stat-value" :class="{ danger: (overview?.alerts?.active || 0) > 0 }">{{ overview?.alerts?.active ?? 0 }}</div>
        <div class="stat-hint">24h 变更 {{ overview?.changes_24h ?? 0 }} 项</div>
      </div>
    </div>

    <div class="card ipam-strip">
      <div class="ipam-strip-left">
        <div class="ipam-title"><el-icon><MapLocation /></el-icon> IP 地址管理</div>
        <template v-if="ipam.subnet_count">
          <span class="ipam-metric">网段 <b>{{ ipam.subnet_count }}</b></span>
          <span class="ipam-metric">可用 IP <b>{{ ipam.total_ips }}</b></span>
          <span class="ipam-metric">已分配 <b>{{ ipam.allocated }}</b></span>
          <span class="ipam-metric">使用率 <b>{{ ipam.utilization }}%</b></span>
          <el-tag v-if="ipam.conflicts" size="small" type="danger">冲突/异常 {{ ipam.conflicts }}</el-tag>
          <el-tag v-if="ipam.unregistered" size="small" type="warning">未登记占用 {{ ipam.unregistered }}</el-tag>
        </template>
        <span v-else class="muted">尚未配置 IP 网段，配置后可统一管理 IP 分配、台账与冲突检测</span>
      </div>
      <el-button size="small" type="primary" plain @click="$router.push('/ipam')">{{ ipam.subnet_count ? '进入 IP 地址管理' : '去配置' }}</el-button>
    </div>

    <div class="section-title">
      <span>网络一览</span>
      <span class="section-extra" v-if="networkList.length">点击卡片操作进入对应功能</span>
    </div>

    <div v-if="networkList.length" class="net-grid">
      <div v-for="n in networkList" :key="n.network" class="card net-card">
        <div class="net-head">
          <div class="net-name-wrap">
            <div class="net-name">{{ n.network }}</div>
            <div class="net-time" v-if="n.last_parsed">最近解析：{{ fmtDbTime(n.last_parsed) }}</div>
            <div class="net-time" v-else>尚未解析快照</div>
          </div>
          <el-tag size="small" :type="n.devices > 0 ? 'success' : 'info'">{{ n.devices > 0 ? '已解析' : '未解析' }}</el-tag>
        </div>
        <div class="net-metrics">
          <div><b>{{ n.devices }}</b><span>设备</span></div>
          <div><b>{{ n.lldp }}</b><span>LLDP</span></div>
          <div><b>{{ n.arp }}</b><span>ARP</span></div>
          <div><b>{{ n.mac }}</b><span>MAC</span></div>
        </div>
        <div class="net-actions">
          <template v-if="n.devices > 0">
            <el-button size="small" type="primary" plain @click="goTopology(n.network)">查看拓扑</el-button>
            <el-button size="small" @click="goPorts(n.network)">端口面板</el-button>
            <el-button size="small" @click="goAnalysis(n.network)">网络分析</el-button>
            <el-button size="small" text @click="goSnapshots(n.network)">快照</el-button>
          </template>
          <template v-else>
            <el-button v-if="isAdmin" size="small" type="primary" plain @click="goSnapshots(n.network)">去解析快照</el-button>
            <span v-else class="muted">等待管理员解析快照</span>
          </template>
        </div>
      </div>
    </div>

    <div v-else class="card card-pad empty-guide">
      <div class="guide-icon"><el-icon :size="28"><Share /></el-icon></div>
      <div class="guide-title">还没有可用的网络数据</div>
      <div class="guide-desc">按下面顺序完成初始化，即可使用拓扑、排障分析等全部能力：</div>
      <div class="guide-steps">
        <div class="guide-step"><b>1</b> 配置凭证、网络与设备台账</div>
        <div class="guide-step"><b>2</b> 采集设备快照写入快照目录</div>
        <div class="guide-step"><b>3</b> 解析快照后查看拓扑与分析</div>
      </div>
      <div v-if="isAdmin" class="guide-actions">
        <el-button @click="$router.push('/settings')">系统设置</el-button>
        <el-button @click="$router.push('/devices')">网络与设备</el-button>
        <el-button @click="$router.push('/collect')">采集中心</el-button>
        <el-button type="primary" @click="$router.push('/snapshots')">快照管理</el-button>
      </div>
      <div v-else class="muted">请联系管理员完成设备采集与快照解析</div>
    </div>

    <div class="section-title">
      <span>最近任务</span>
      <el-button v-if="isAdmin" link type="primary" size="small" @click="$router.push('/collect')">前往采集中心</el-button>
    </div>
    <div class="card">
      <el-table v-if="tasks.length" :data="tasks" size="small" class="task-table" @row-click="openTaskFromList">
        <el-table-column prop="title" label="任务" min-width="220" show-overflow-tooltip />
        <el-table-column label="类型" width="90">
          <template #default="{ row }">
            <el-tag size="small" type="info" effect="plain">{{ taskTypeLabel(row.type) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="96">
          <template #default="{ row }">
            <el-tag size="small" :type="row.status === 'success' ? 'success' : row.status === 'failed' ? 'danger' : 'warning'">
              {{ row.status === 'success' ? '成功' : row.status === 'failed' ? '失败' : '执行中' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="进度" width="140">
          <template #default="{ row }">
            <el-progress :percentage="row.progress || 0" :stroke-width="8" :show-text="false" />
          </template>
        </el-table-column>
        <el-table-column prop="message" label="结果" min-width="200" show-overflow-tooltip />
        <el-table-column label="时间" width="156" fixed="right">
          <template #default="{ row }">{{ fmtTime(row.created_at) }}</template>
        </el-table-column>
      </el-table>
      <div v-else class="card-pad muted">暂无任务记录，采集或解析快照后可在这里查看执行进度与日志。</div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Refresh, Share, Download, UserFilled, DocumentAdd, MapLocation, FirstAidKit, FullScreen, Odometer, Compass } from '@element-plus/icons-vue'
import { get, qs } from '../api'
import { appState, refreshOverview, setCurrentNetwork } from '../store'

const router = useRouter()
const overview = ref(null)
const onboarding = ref(null)
const health = ref(null)
const healthLoading = ref(false)
const healthScope = ref('__all__')
const loading = ref(false)
const loadError = ref('')
const tasks = computed(() => overview.value?.tasks || [])
const networkList = computed(() => appState.networks || [])
const isAdmin = computed(() => appState.auth.user?.role === 'admin')
const pending = computed(() => overview.value?.pending || { registrations: 0, requests: 0 })
const ipam = computed(() => overview.value?.ipam || { subnet_count: 0, total_ips: 0, allocated: 0, utilization: 0, conflicts: 0, unregistered: 0 })

const STATUS_COLOR = { good: '#16a34a', warn: '#d97706', bad: '#dc2626' }
const ringColor = computed(() => STATUS_COLOR[health.value?.level] || '#2563eb')
const ringStyle = computed(() => {
  const score = Number(health.value?.score ?? 0)
  return { background: `conic-gradient(${ringColor.value} ${Math.max(0, Math.min(100, score)) * 3.6}deg, #e5e7eb 0)` }
})

function statusColor(st) {
  return STATUS_COLOR[st] || '#2563eb'
}
function healthLevelType(level) {
  return { good: 'success', warn: 'warning', bad: 'danger' }[level] || 'info'
}
function severityLabel(s) {
  return { critical: '严重', warning: '告警', info: '提示' }[s] || s
}
function catLabel(c) {
  return { device: '设备', link: '链路', port: '端口', terminal: '终端', config: '配置' }[c] || c || '变更'
}
function sparkPoints(values) {
  const arr = (values || []).map((v) => Number(v) || 0)
  if (!arr.length) return ''
  const min = Math.min(...arr)
  const max = Math.max(...arr)
  const span = max - min || 1
  const w = 300
  const h = 46
  const pad = 5
  return arr.map((v, i) => {
    const x = arr.length === 1 ? w / 2 : (i / (arr.length - 1)) * w
    const y = h - pad - ((v - min) / span) * (h - pad * 2)
    return `${x.toFixed(1)},${y.toFixed(1)}`
  }).join(' ')
}

async function loadHealth() {
  healthLoading.value = true
  try {
    const net = healthScope.value === '__all__' ? '' : healthScope.value
    health.value = await get(`/api/health/overview${qs({ network: net })}`)
  } catch (e) {
    loadError.value = e.message || '健康数据获取失败'
  } finally {
    healthLoading.value = false
  }
}

async function loadOnboarding() {
  if (!isAdmin.value) return
  try {
    onboarding.value = await get('/api/onboarding')
  } catch {
    /* ignore */
  }
}

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const [ov] = await Promise.all([refreshOverview(), loadHealth(), loadOnboarding()])
    overview.value = ov || appState.overview
  } catch (e) {
    loadError.value = e.message || '加载失败'
    ElMessage.error(loadError.value)
  } finally {
    loading.value = false
  }
}

function goTopology(net) {
  if (net) setCurrentNetwork(net)
  router.push({ path: '/topology', query: net ? { network: net } : {} })
}
function goPorts(net) {
  if (net) setCurrentNetwork(net)
  router.push({ path: '/ports', query: net ? { network: net } : {} })
}
function goAnalysis(net) {
  if (net) setCurrentNetwork(net)
  router.push({ path: '/analysis', query: net ? { network: net } : {} })
}
function goSnapshots(net) {
  if (net) setCurrentNetwork(net)
  router.push({ path: '/snapshots', query: net ? { network: net } : {} })
}
function goDim(d) {
  const path = d.route || '/dashboard'
  const net = healthScope.value === '__all__' ? '' : healthScope.value
  router.push({ path, query: net && ['/ipam', '/analysis', '/snapshots', '/collect'].includes(path) ? { network: net } : {} })
}
function openTaskFromList(row) {
  if (!row) return
  appState.task = { visible: true, id: row.id, data: null }
}
function taskTypeLabel(t) {
  return { parse: '快照解析', collect: '设备采集' }[t] || t || '-'
}
function fmtTime(ts) {
  if (!ts) return ''
  return new Date(ts * 1000).toLocaleString('zh-CN', { hour12: false })
}
function fmtDbTime(ts) {
  if (!ts) return ''
  return String(ts).slice(0, 16)
}

onMounted(load)
watch(() => appState.taskRefreshKey, load)
</script>

<style scoped>
.dashboard-page {
  overflow: auto;
}
.onboard-banner {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 16px;
  margin-bottom: 14px;
  border-color: #bfdbfe;
  background: linear-gradient(90deg, #eff6ff, #fff 70%);
  flex-wrap: wrap;
}
.ob-icon {
  width: 36px;
  height: 36px;
  border-radius: 9px;
  background: #dbeafe;
  color: #2563eb;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.ob-main {
  flex: 1;
  min-width: 260px;
}
.ob-title {
  font-size: 14px;
  font-weight: 600;
  color: #1e40af;
}
.ob-desc {
  font-size: 12px;
  color: #4b5563;
  line-height: 1.65;
  margin-top: 3px;
}
.pending-row {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
  gap: 12px;
  margin-bottom: 14px;
}
.pending-card {
  display: flex;
  align-items: center;
  gap: 12px;
  background: #fffbeb;
  border: 1px solid #fde68a;
  border-radius: 10px;
  padding: 12px 14px;
  cursor: pointer;
  transition: box-shadow 0.15s, border-color 0.15s;
}
.pending-card:hover {
  border-color: #fbbf24;
  box-shadow: 0 4px 14px rgba(245, 158, 11, 0.12);
}
.pending-icon {
  width: 34px;
  height: 34px;
  border-radius: 9px;
  background: #dbeafe;
  color: #2563eb;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.pending-icon.warn {
  background: #fef3c7;
  color: #d97706;
}
.pending-info { flex: 1; min-width: 0; }
.pending-title {
  font-size: 13.5px;
  font-weight: 600;
  color: #92400e;
}
.pending-desc {
  font-size: 12px;
  color: #b45309;
  margin-top: 2px;
}
.health-hero {
  padding: 14px 16px;
  margin-bottom: 14px;
}
.hh-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}
.hh-body {
  display: grid;
  grid-template-columns: 220px minmax(0, 1fr);
  gap: 16px;
  align-items: center;
}
@media (max-width: 900px) {
  .hh-body {
    grid-template-columns: 1fr;
  }
}
.hh-score {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  padding: 6px 0;
}
.ring {
  width: 122px;
  height: 122px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
}
.ring-inner {
  width: 94px;
  height: 94px;
  border-radius: 50%;
  background: #fff;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
}
.ring-inner b {
  font-size: 32px;
  font-weight: 800;
  line-height: 1.05;
}
.ring-inner span {
  font-size: 11px;
  color: #6b7280;
  margin-top: 2px;
}
.hh-level {
  font-size: 15px;
  font-weight: 700;
  margin-top: 4px;
}
.hh-level.lv-good { color: #16a34a; }
.hh-level.lv-warn { color: #d97706; }
.hh-level.lv-bad { color: #dc2626; }
.hh-scope {
  font-size: 11.5px;
  color: #6b7280;
}
.hh-chips {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  justify-content: center;
  margin-top: 6px;
  font-size: 11px;
  color: #6b7280;
}
.hh-chips span {
  background: #f1f5f9;
  border-radius: 5px;
  padding: 2px 6px;
}
.hh-chips b { color: #111827; }
.hh-chips .warn b { color: #dc2626; }
.hh-dims {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(178px, 1fr));
  gap: 9px;
}
.dim-card {
  border: 1px solid #e5e7eb;
  border-radius: 9px;
  padding: 9px 11px;
  background: #fbfcfe;
  cursor: pointer;
  transition: border-color 0.15s, box-shadow 0.15s;
}
.dim-card:hover {
  border-color: #93c5fd;
  box-shadow: 0 4px 12px rgba(37, 99, 235, 0.08);
}
.dim-head {
  display: flex;
  justify-content: space-between;
  gap: 6px;
  align-items: baseline;
}
.dim-label {
  font-size: 12px;
  color: #4b5563;
  font-weight: 500;
}
.dim-value {
  font-size: 11.5px;
  color: #6b7280;
  font-family: Consolas, monospace;
}
.dim-score-row {
  display: flex;
  align-items: baseline;
  gap: 6px;
  margin-top: 3px;
}
.dim-score-row b {
  font-size: 20px;
  font-weight: 700;
}
.dim-weight {
  font-size: 10.5px;
  color: #9ca3af;
}
.dim-bar {
  height: 5px;
  background: #e5e7eb;
  border-radius: 99px;
  overflow: hidden;
  margin: 5px 0 5px;
}
.dim-bar i {
  display: block;
  height: 100%;
  border-radius: 99px;
}
.dim-detail {
  font-size: 11px;
  color: #6b7280;
  line-height: 1.5;
  overflow: hidden;
  text-overflow: ellipsis;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}
.insight-grid {
  display: grid;
  grid-template-columns: 1.15fr 1fr 1fr;
  gap: 12px;
}
@media (max-width: 1080px) {
  .insight-grid {
    grid-template-columns: 1fr;
  }
}
.insight-card {
  min-height: 214px;
}
.trend-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 7px;
}
.trend-label {
  width: 84px;
  flex-shrink: 0;
  font-size: 12px;
  color: #4b5563;
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
.trend-label .dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
}
.dot.score { background: #2563eb; }
.dot.util { background: #f59e0b; }
.dot.device { background: #16a34a; }
.spark {
  flex: 1;
  height: 34px;
  min-width: 0;
  background: #f8fafc;
  border-radius: 6px;
}
.trend-val {
  width: 48px;
  text-align: right;
  font-size: 12px;
  font-weight: 600;
  color: #111827;
  flex-shrink: 0;
}
.trend-axis {
  display: flex;
  justify-content: space-between;
  font-size: 10.5px;
  color: #9ca3af;
  margin-top: 4px;
  padding-left: 92px;
  padding-right: 52px;
}
.mini-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.mini-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 7px;
  border-radius: 7px;
  cursor: pointer;
  transition: background 0.15s;
}
.mini-row:hover {
  background: #f1f5f9;
}
.mini-main {
  flex: 1;
  min-width: 0;
}
.mini-title {
  font-size: 12.5px;
  color: #1f2937;
  font-weight: 500;
}
.mini-sub {
  font-size: 11px;
  color: #94a3b8;
  margin-top: 1px;
}
.stat-value.danger {
  color: #dc2626;
}
.ipam-strip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding: 10px 16px;
  margin-top: 12px;
  background: #fbfcfe;
}
.ipam-strip-left {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  min-width: 0;
}
.ipam-title {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 13px;
  font-weight: 600;
  color: #1d4ed8;
}
.ipam-metric {
  font-size: 12.5px;
  color: #6b7280;
}
.ipam-metric b {
  color: #111827;
}
.net-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
  gap: 12px;
}
.net-card {
  padding: 14px 16px;
  transition: border-color 0.15s, box-shadow 0.15s;
}
.net-card:hover {
  border-color: #bfdbfe;
  box-shadow: 0 4px 14px rgba(37, 99, 235, 0.07);
}
.net-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 12px;
}
.net-name-wrap {
  min-width: 0;
}
.net-name {
  font-size: 15px;
  font-weight: 600;
  color: #111827;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.net-time {
  font-size: 11.5px;
  color: #9ca3af;
  margin-top: 3px;
}
.net-metrics {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 6px;
  background: #f8fafc;
  border-radius: 8px;
  padding: 10px 6px;
  margin-bottom: 12px;
}
.net-metrics > div {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
}
.net-metrics b {
  font-size: 17px;
  color: #111827;
}
.net-metrics span {
  font-size: 11px;
  color: #6b7280;
}
.net-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  min-height: 28px;
}
.empty-guide {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  padding: 34px 20px;
}
.guide-icon {
  width: 56px;
  height: 56px;
  border-radius: 16px;
  background: #eff6ff;
  color: #2563eb;
  display: flex;
  align-items: center;
  justify-content: center;
  margin-bottom: 12px;
}
.guide-title {
  font-size: 16px;
  font-weight: 600;
  color: #111827;
}
.guide-desc {
  font-size: 13px;
  color: #6b7280;
  margin-top: 6px;
}
.guide-steps {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  justify-content: center;
  margin: 16px 0;
}
.guide-step {
  display: flex;
  align-items: center;
  gap: 6px;
  background: #f8fafc;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  padding: 7px 12px;
  font-size: 12.5px;
  color: #374151;
}
.guide-step b {
  width: 18px;
  height: 18px;
  border-radius: 50%;
  background: #2563eb;
  color: #fff;
  font-size: 11px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.guide-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  justify-content: center;
}
.task-table :deep(.el-table__row) {
  cursor: pointer;
}
html.dark .ring-inner { background: #0b1220; }
html.dark .dim-card, html.dark .hh-chips span, html.dark .spark, html.dark .net-metrics { background: #0f172a; border-color: #1f2937; }
html.dark .mini-title, html.dark .net-name, html.dark .trend-val, html.dark .hh-chips b, html.dark .dim-label { color: #e5e7eb; }
html.dark .mini-row:hover { background: #1e293b; }
html.dark .ipam-strip { background: #111827; border-color: #1f2937; }
html.dark .ipam-title { color: #93c5fd; }
html.dark .ipam-metric { color: #94a3b8; }
html.dark .ipam-metric b { color: #f1f5f9; }
html.dark .onboard-banner { background: #0f172a; border-color: #1e40af; }
html.dark .ob-title { color: #93c5fd; }
html.dark .ob-desc { color: #cbd5e1; }
</style>
