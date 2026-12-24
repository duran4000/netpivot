<template>
  <div class="page changes-page">
    <div class="page-header">
      <div>
        <h2 class="page-title">变更中心</h2>
        <div class="page-subtitle">每次快照解析自动生成变更集：设备/链路/端口/VLAN/IP-MAC/终端迁移/配置漂移，支持按解析批次回溯</div>
      </div>
      <div class="page-actions">
        <el-select v-model="network" placeholder="全部网络" clearable filterable style="width: 190px" @change="onNetworkChange">
          <el-option v-for="n in networks" :key="n.network" :label="n.network" :value="n.network" />
        </el-select>
        <el-button @click="goConfig">配置治理</el-button>
        <el-button :icon="Refresh" :loading="loading" @click="reloadAll">刷新</el-button>
      </div>
    </div>

    <!-- 解析批次时间线 -->
    <div class="card card-pad run-strip">
      <div class="run-strip-head">
        <div class="card-title">解析批次时间线</div>
        <span class="muted">选择批次查看该次解析产生的变更与拓扑差异</span>
      </div>
      <div v-if="runs.length" class="run-list">
        <div class="run-pill" :class="{ active: !selectedRun }" @click="selectRun(null)">
          <div class="rp-title">全部批次</div>
          <div class="rp-sub">最近 {{ runs.length }} 次解析</div>
        </div>
        <div
          v-for="r in runs"
          :key="r.id"
          class="run-card"
          :class="{ active: selectedRun === r.id, warn: r.warning_count > 0 }"
          @click="selectRun(r.id)"
        >
          <div class="rc-top">
            <span class="rc-time">{{ fmtTime(r.started_at) }}</span>
            <el-tag v-if="r.warning_count" size="small" type="warning">{{ r.warning_count }} 告警</el-tag>
            <el-tag v-else size="small" type="success" plain>平稳</el-tag>
          </div>
          <div class="rc-mid">
            <b>{{ r.change_count }}</b> 项变更 · {{ r.success }}/{{ r.devices }} 台成功
            <span v-if="r.failed" class="danger"> · {{ r.failed }} 失败</span>
          </div>
          <div class="rc-batch mono ellipsis">{{ r.batch || '未命名批次' }}</div>
          <div v-if="r.summary?.by_category" class="rc-cats">
            <span v-for="(v, k) in r.summary.by_category" :key="k" class="cat-chip" :class="'cat-' + k">{{ catLabel(k) }} {{ v }}</span>
          </div>
        </div>
      </div>
      <el-empty v-else description="暂无解析批次记录，解析快照后会在此生成时间线" :image-size="56" />
    </div>

    <div class="toolbar-row filter-row card card-pad">
      <el-radio-group v-model="filters.category" size="small" @change="onFilterChange">
        <el-radio-button value="">全部类型</el-radio-button>
        <el-radio-button value="device">设备</el-radio-button>
        <el-radio-button value="link">链路</el-radio-button>
        <el-radio-button value="port">端口</el-radio-button>
        <el-radio-button value="terminal">终端/IP</el-radio-button>
        <el-radio-button value="config">配置</el-radio-button>
      </el-radio-group>
      <el-select v-model="filters.severity" placeholder="全部级别" clearable size="small" style="width: 120px" @change="onFilterChange">
        <el-option label="告警" value="warning" />
        <el-option label="提示" value="info" />
      </el-select>
      <recent-search-input v-model="filters.q" history-key="changes.q" placeholder="搜索标题 / 详情 / 设备 IP" clearable style="width: 240px" @keyup.enter="onFilterChange" @clear="onFilterChange" @select="onFilterChange()">
        <template #prefix><el-icon><Search /></el-icon></template>
      </recent-search-input>
      <el-button size="small" @click="onFilterChange">查询</el-button>
      <div class="flex1"></div>
      <span class="muted">共 {{ total }} 项变更</span>
    </div>

    <div v-loading="loading" class="event-wrap">
      <template v-if="items.length">
        <div v-for="e in items" :key="e.id" class="card event-card" :class="'sev-' + e.severity">
          <div class="ev-left">
            <div class="ev-cat" :class="'cat-' + e.category">{{ catLabel(e.category) }}</div>
            <div class="ev-time">{{ fmtTime(e.created_at) }}</div>
          </div>
          <div class="ev-main">
            <div class="ev-head">
              <span class="ev-title">{{ e.title }}</span>
              <el-tag size="small" :type="e.severity === 'warning' ? 'warning' : 'info'" effect="plain">
                {{ e.severity === 'warning' ? '告警' : '提示' }}
              </el-tag>
              <el-tag v-if="e.device_ip" size="small" type="info" class="mono clickable" @click="goDiagnose(e)">{{ e.device_ip }}</el-tag>
            </div>
            <div v-if="e.category === 'config' && e.detail" class="diff-box" :class="{ collapsed: !expanded[e.id] }">
              <pre class="diff-pre"><template v-for="(line, i) in diffLines(e)" :key="i"><span :class="diffLineClass(line)">{{ line }}</span>
</template></pre>
              <el-button v-if="diffLines(e).length > 12" link size="small" type="primary" @click="toggleExpand(e.id)">
                {{ expanded[e.id] ? '收起配置差异' : `展开全部 ${diffLines(e).length} 行差异` }}
              </el-button>
            </div>
            <div v-else class="ev-detail">{{ e.detail }}</div>
            <div v-if="e.category !== 'config' && (e.old_value || e.new_value)" class="ev-values muted">
              {{ e.old_value || '-' }} → {{ e.new_value || '-' }}
            </div>
          </div>
        </div>
        <div class="pager-row">
          <el-pagination
            v-model:current-page="page"
            :page-size="pageSize"
            :total="total"
            layout="prev, pager, next, total"
            background
            @current-change="loadChanges"
          />
        </div>
      </template>
      <div v-else-if="!loading" class="card card-pad empty-guide">
        <el-empty :description="selectedRun ? '该批次没有产生变更记录' : '暂无变更记录，解析新的快照后将自动对比生成'" :image-size="72" />
      </div>
    </div>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Refresh, Search } from '@element-plus/icons-vue'
import { get, qs } from '../api'
import { appState, refreshOverview, setCurrentNetwork } from '../store'

const route = useRoute()
const router = useRouter()
const networks = ref([])
const network = ref(appState.currentNetwork || '')
const runs = ref([])
const selectedRun = ref(null)
const items = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const loading = ref(false)
const expanded = reactive({})
const filters = reactive({ category: '', severity: '', q: '' })

const CAT_LABELS = { device: '设备', link: '链路', port: '端口', terminal: '终端/IP', config: '配置', all: '全部' }
function catLabel(c) {
  return CAT_LABELS[c] || c || '其他'
}
function fmtTime(t) {
  if (!t) return ''
  return String(t).slice(0, 16)
}

async function loadRuns() {
  try {
    const res = await get(`/api/changes/runs${qs({ network: network.value, limit: 20 })}`)
    runs.value = res.runs || []
    if (selectedRun.value && !runs.value.some((r) => r.id === selectedRun.value)) selectedRun.value = null
  } catch (e) {
    ElMessage.error(e.message)
  }
}

async function loadChanges() {
  loading.value = true
  try {
    const res = await get(`/api/changes${qs({
      network: network.value, run_id: selectedRun.value || '', category: filters.category,
      severity: filters.severity, q: filters.q, page: page.value, page_size: pageSize,
    })}`)
    items.value = res.items || []
    total.value = res.total || 0
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

async function reloadAll() {
  await Promise.all([loadRuns(), loadChanges()])
}
function goConfig() {
  router.push({ path: '/config', query: network.value ? { network: network.value } : {} })
}
function onFilterChange() {
  page.value = 1
  loadChanges()
}
function selectRun(id) {
  selectedRun.value = id
  page.value = 1
  loadChanges()
}
function onNetworkChange(val) {
  setCurrentNetwork(val || '')
  selectedRun.value = null
  page.value = 1
  router.replace({ path: '/changes', query: { ...(val ? { network: val } : {}) } })
  reloadAll()
}
function toggleExpand(id) {
  expanded[id] = !expanded[id]
}
function diffLines(e) {
  return String(e.detail || '').split('\n')
}
function diffLineClass(line) {
  if (line.startsWith('+++') || line.startsWith('---') || line.startsWith('@@')) return 'dl-meta'
  if (line.startsWith('+')) return 'dl-add'
  if (line.startsWith('-')) return 'dl-del'
  return ''
}
function goDiagnose(e) {
  if (!e.device_ip) return
  router.push({ path: '/diagnose', query: { q: e.device_ip, ...(e.network_name ? { network: e.network_name } : {}) } })
}

watch(
  () => appState.currentNetwork,
  (val) => {
    if (val && val !== network.value) {
      network.value = val
      selectedRun.value = null
      reloadAll()
    }
  },
)

onMounted(async () => {
  if (!appState.networks.length) {
    try {
      await refreshOverview()
    } catch {
      /* ignore */
    }
  }
  networks.value = appState.networks || []
  const qNet = typeof route.query.network === 'string' ? route.query.network : ''
  if (qNet && networks.value.some((n) => n.network === qNet)) {
    network.value = qNet
    setCurrentNetwork(qNet)
  } else if (!network.value) {
    network.value = appState.currentNetwork || ''
  }
  if (typeof route.query.q === 'string') filters.q = route.query.q
  await reloadAll()
})
</script>

<style scoped>
.changes-page {
  overflow: auto;
}
.run-strip {
  margin-bottom: 12px;
}
.run-strip-head {
  display: flex;
  align-items: baseline;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}
.run-list {
  display: flex;
  gap: 10px;
  overflow-x: auto;
  padding-bottom: 4px;
}
.run-pill, .run-card {
  flex-shrink: 0;
  border: 1px solid #e5e7eb;
  border-radius: 9px;
  padding: 9px 12px;
  background: #fbfcfe;
  cursor: pointer;
  transition: border-color 0.15s, box-shadow 0.15s;
}
.run-pill {
  min-width: 110px;
  display: flex;
  flex-direction: column;
  justify-content: center;
}
.run-card {
  width: 208px;
}
.run-pill:hover, .run-card:hover {
  border-color: #93c5fd;
}
.run-pill.active, .run-card.active {
  border-color: #2563eb;
  background: #eff6ff;
  box-shadow: 0 0 0 2px rgba(37, 99, 235, 0.12);
}
.run-card.warn {
  border-left: 3px solid #f59e0b;
}
.rp-title {
  font-size: 13px;
  font-weight: 600;
  color: #111827;
}
.rp-sub {
  font-size: 11px;
  color: #6b7280;
  margin-top: 2px;
}
.rc-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  margin-bottom: 4px;
}
.rc-time {
  font-size: 12px;
  font-weight: 600;
  color: #111827;
}
.rc-mid {
  font-size: 11.5px;
  color: #4b5563;
}
.rc-mid b {
  color: #111827;
  font-size: 13px;
}
.rc-mid .danger {
  color: #dc2626;
}
.rc-batch {
  font-size: 10.5px;
  color: #9ca3af;
  margin-top: 2px;
}
.rc-cats {
  display: flex;
  flex-wrap: wrap;
  gap: 3px;
  margin-top: 6px;
}
.cat-chip {
  font-size: 10px;
  padding: 0 5px;
  border-radius: 4px;
  background: #e2e8f0;
  color: #475569;
}
.cat-chip.cat-link { background: #fef3c7; color: #b45309; }
.cat-chip.cat-device { background: #dbeafe; color: #1d4ed8; }
.cat-chip.cat-port { background: #ede9fe; color: #6d28d9; }
.cat-chip.cat-config { background: #fce7f3; color: #be185d; }
.filter-row {
  margin-bottom: 12px;
  padding: 10px 14px;
}
.event-wrap {
  min-height: 160px;
}
.event-card {
  display: flex;
  gap: 14px;
  padding: 12px 14px;
  margin-bottom: 8px;
  border-left: 4px solid #cbd5e1;
}
.event-card.sev-warning {
  border-left-color: #f59e0b;
}
.ev-left {
  width: 84px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.ev-cat {
  font-size: 11px;
  font-weight: 600;
  padding: 2px 7px;
  border-radius: 5px;
  background: #f1f5f9;
  color: #475569;
  text-align: center;
}
.ev-cat.cat-device { background: #dbeafe; color: #1d4ed8; }
.ev-cat.cat-link { background: #fef3c7; color: #b45309; }
.ev-cat.cat-port { background: #ede9fe; color: #6d28d9; }
.ev-cat.cat-terminal { background: #dcfce7; color: #15803d; }
.ev-cat.cat-config { background: #fce7f3; color: #be185d; }
.ev-time {
  font-size: 10.5px;
  color: #9ca3af;
  text-align: center;
}
.ev-main {
  flex: 1;
  min-width: 0;
}
.ev-head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 4px;
}
.ev-title {
  font-size: 13.5px;
  font-weight: 600;
  color: #111827;
}
.clickable {
  cursor: pointer;
}
.ev-detail {
  font-size: 12.5px;
  color: #4b5563;
  line-height: 1.65;
  white-space: pre-wrap;
  word-break: break-all;
}
.ev-values {
  margin-top: 4px;
}
.diff-box {
  margin-top: 4px;
}
.diff-pre {
  margin: 0;
  background: #0f172a;
  color: #cbd5e1;
  border-radius: 7px;
  padding: 8px 10px;
  font-family: Consolas, 'Cascadia Code', monospace;
  font-size: 11.5px;
  line-height: 1.55;
  overflow: auto;
  max-height: 360px;
}
.diff-box.collapsed .diff-pre {
  max-height: 170px;
  overflow: hidden;
}
.diff-pre span {
  display: block;
  white-space: pre;
}
.dl-add {
  color: #86efac;
  background: rgba(34, 197, 94, 0.12);
}
.dl-del {
  color: #fca5a5;
  background: rgba(239, 68, 68, 0.12);
}
.dl-meta {
  color: #93c5fd;
}
.pager-row {
  display: flex;
  justify-content: flex-end;
  margin-top: 10px;
}
.empty-guide {
  display: flex;
  justify-content: center;
}
html.dark .run-pill, html.dark .run-card { background: #111827; border-color: #1f2937; }
html.dark .run-card.active, html.dark .run-pill.active { background: #1e3a8a33; border-color: #2563eb; }
html.dark .rp-title, html.dark .rc-time, html.dark .ev-title, html.dark .rc-mid b { color: #f1f5f9; }
</style>
