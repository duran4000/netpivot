<template>
  <div class="page alerts-page">
    <div class="page-header">
      <div>
        <h2 class="page-title">告警中心</h2>
        <div class="page-subtitle">链路消失、设备离线、STP 阻塞、IP 冲突、采集失败等规则告警统一收敛；支持确认/关闭与关联排障</div>
      </div>
      <div class="page-actions">
        <el-button :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
        <el-button v-if="isAdmin" plain @click="$router.push('/system')">告警通知设置</el-button>
      </div>
    </div>

    <div class="stat-grid" style="margin-bottom: 14px">
      <div class="stat-card clickable" @click="setStatus('active')">
        <div class="stat-label">未关闭告警</div>
        <div class="stat-value" :class="{ danger: summary.active > 0 }">{{ summary.active || 0 }}</div>
        <div class="stat-hint">待确认 {{ summary.open || 0 }} · 已确认 {{ summary.acked || 0 }}</div>
      </div>
      <div class="stat-card clickable" @click="setSeverity('critical')">
        <div class="stat-label">严重</div>
        <div class="stat-value" :class="{ danger: summary.critical > 0 }">{{ summary.critical || 0 }}</div>
        <div class="stat-hint">需立即处理</div>
      </div>
      <div class="stat-card clickable" @click="setSeverity('warning')">
        <div class="stat-label">告警</div>
        <div class="stat-value" :class="{ warn: summary.warning > 0 }">{{ summary.warning || 0 }}</div>
        <div class="stat-hint">需要关注</div>
      </div>
      <div class="stat-card clickable" @click="setStatus('closed')">
        <div class="stat-label">已关闭</div>
        <div class="stat-value">{{ summary.closed || 0 }}</div>
        <div class="stat-hint">历史已处理告警</div>
      </div>
    </div>

    <div class="toolbar-row filter-row card card-pad">
      <el-radio-group v-model="filters.status" size="small" @change="onFilter">
        <el-radio-button value="active">未关闭</el-radio-button>
        <el-radio-button value="open">待确认</el-radio-button>
        <el-radio-button value="acked">已确认</el-radio-button>
        <el-radio-button value="closed">已关闭</el-radio-button>
        <el-radio-button value="">全部</el-radio-button>
      </el-radio-group>
      <el-select v-model="filters.network" placeholder="全部网络" clearable size="small" style="width: 140px" @change="onFilter">
        <el-option v-for="n in alertNetworks" :key="n" :label="n" :value="n" />
      </el-select>
      <el-select v-model="filters.severity" placeholder="全部级别" clearable size="small" style="width: 120px" @change="onFilter">
        <el-option label="严重" value="critical" />
        <el-option label="告警" value="warning" />
        <el-option label="提示" value="info" />
      </el-select>
      <el-input v-model="filters.q" placeholder="搜索标题 / 详情 / 网络" clearable style="width: 220px" @keyup.enter="onFilter" @clear="onFilter">
        <template #prefix><el-icon><Search /></el-icon></template>
      </el-input>
      <div class="flex1"></div>
      <span class="muted">共 {{ total }} 条</span>
    </div>

    <div v-loading="loading" class="alert-list">
      <template v-if="items.length">
        <div v-for="a in items" :key="a.id" class="card alert-card" :class="['sev-' + a.severity, 'st-' + a.status]">
          <div class="ac-icon">
            <el-icon :size="20">
              <component :is="a.severity === 'critical' ? CircleCloseFilled : a.severity === 'warning' ? WarningFilled : InfoFilled" />
            </el-icon>
          </div>
          <div class="ac-main">
            <div class="ac-head">
              <span class="ac-title">{{ a.title }}</span>
              <el-tag size="small" :type="a.severity === 'critical' ? 'danger' : a.severity === 'warning' ? 'warning' : 'info'">
                {{ a.severity_label }}
              </el-tag>
              <el-tag v-if="a.network_name" size="small" type="info" effect="plain" class="clickable" @click="goTopology(a)">{{ a.network_name }}</el-tag>
              <el-tag size="small" :type="statusType(a.status)" effect="plain">{{ statusText(a.status) }}</el-tag>
              <span class="ac-rule muted">{{ a.rule_label }}</span>
            </div>
            <div class="ac-detail">{{ a.detail }}</div>
            <div class="ac-meta">
              <span>首次发生 {{ a.first_seen }}</span>
              <span>最近发生 {{ a.last_seen }}</span>
              <span v-if="a.count > 1">累计 {{ a.count }} 次</span>
              <span v-if="a.acked_by">确认人 {{ a.acked_by }} {{ a.acked_at }}</span>
              <span v-if="a.closed_by">关闭人 {{ a.closed_by }} {{ a.closed_at }}</span>
            </div>
          </div>
          <div class="ac-actions">
            <el-button size="small" plain @click="goDiagnose(a)">排障</el-button>
            <el-button v-if="isAdmin" size="small" type="warning" plain @click="toTicket(a)">转工单</el-button>
            <template v-if="isAdmin && a.status !== 'closed'">
              <el-button v-if="a.status === 'open'" size="small" type="primary" plain @click="ack(a)">确认</el-button>
              <el-button size="small" type="danger" plain @click="close(a)">关闭</el-button>
            </template>
          </div>
        </div>
        <div class="pager-row">
          <el-pagination
            v-model:current-page="page"
            :page-size="pageSize"
            :total="total"
            layout="prev, pager, next, total"
            background
            @current-change="load"
          />
        </div>
      </template>
      <div v-else-if="!loading" class="card card-pad empty-guide">
        <el-empty description="当前没有符合条件的告警" :image-size="72" />
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Refresh, Search, CircleCloseFilled, WarningFilled, InfoFilled } from '@element-plus/icons-vue'
import { get, post, qs } from '../api'
import { appState, refreshOverview } from '../store'

const route = useRoute()
const router = useRouter()
const isAdmin = computed(() => appState.auth.user?.role === 'admin')
const items = ref([])
const summary = ref({})
const alertNetworks = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const loading = ref(false)
const filters = reactive({ status: 'active', network: '', severity: '', q: '' })

function statusType(s) {
  return { open: 'danger', acked: 'warning', closed: 'info' }[s] || 'info'
}
function statusText(s) {
  return { open: '待确认', acked: '已确认', closed: '已关闭' }[s] || s
}

async function load() {
  loading.value = true
  try {
    const res = await get(`/api/alerts${qs({ ...filters, page: page.value, page_size: pageSize })}`)
    items.value = res.items || []
    total.value = res.total || 0
    summary.value = res.summary || {}
    alertNetworks.value = res.networks || []
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

function onFilter() {
  page.value = 1
  load()
}
function setStatus(s) {
  filters.status = s
  onFilter()
}
function setSeverity(s) {
  filters.severity = filters.severity === s ? '' : s
  onFilter()
}
async function ack(a) {
  try {
    await post(`/api/alerts/${a.id}/ack`, {})
    ElMessage.success('已确认告警')
    await load()
    refreshOverview().catch(() => {})
  } catch (e) {
    ElMessage.error(e.message)
  }
}
async function close(a) {
  try {
    await post(`/api/alerts/${a.id}/close`, {})
    ElMessage.success('已关闭告警')
    await load()
    refreshOverview().catch(() => {})
  } catch (e) {
    ElMessage.error(e.message)
  }
}
async function toTicket(a) {
  try {
    const row = await post(`/api/tickets/from-alert/${a.id}`, {})
    ElMessage.success(`已转为工单 #${row.id}，可在「工单中心」跟踪处理`)
  } catch (e) {
    ElMessage.error(e.message)
  }
}
function goTopology(a) {
  if (!a.network_name) return
  router.push({ path: '/topology', query: { network: a.network_name } })
}
function goDiagnose(a) {
  const detail = String(a.detail || '')
  const m = detail.match(/\b(?:\d{1,3}\.){3}\d{1,3}\b/)
  const q = m ? m[0] : (a.network_name || '')
  if (!q) return
  router.push({ path: '/diagnose', query: { q, ...(a.network_name ? { network: a.network_name } : {}) } })
}

onMounted(() => {
  if (typeof route.query.q === 'string') filters.q = route.query.q
  if (typeof route.query.status === 'string') filters.status = route.query.status
  load()
})
</script>

<style scoped>
.alerts-page {
  overflow: auto;
}
.stat-value.danger {
  color: #dc2626;
}
.stat-value.warn {
  color: #d97706;
}
.filter-row {
  margin-bottom: 12px;
  padding: 10px 14px;
}
.alert-list {
  min-height: 140px;
}
.alert-card {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 12px 14px;
  margin-bottom: 8px;
  border-left: 4px solid #94a3b8;
}
.alert-card.sev-critical {
  border-left-color: #dc2626;
}
.alert-card.sev-warning {
  border-left-color: #f59e0b;
}
.alert-card.sev-info {
  border-left-color: #3b82f6;
}
.alert-card.st-closed {
  opacity: 0.72;
}
.ac-icon {
  width: 34px;
  height: 34px;
  border-radius: 9px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  background: #f1f5f9;
  color: #64748b;
}
.sev-critical .ac-icon { background: #fee2e2; color: #dc2626; }
.sev-warning .ac-icon { background: #fef3c7; color: #d97706; }
.sev-info .ac-icon { background: #dbeafe; color: #2563eb; }
.ac-main {
  flex: 1;
  min-width: 0;
}
.ac-head {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-bottom: 4px;
}
.ac-title {
  font-size: 13.5px;
  font-weight: 600;
  color: #111827;
}
.ac-rule {
  margin-left: 2px;
}
.clickable {
  cursor: pointer;
}
.ac-detail {
  font-size: 12.5px;
  color: #4b5563;
  line-height: 1.65;
  white-space: pre-wrap;
  word-break: break-all;
}
.ac-meta {
  display: flex;
  gap: 14px;
  flex-wrap: wrap;
  margin-top: 6px;
  font-size: 11px;
  color: #9ca3af;
}
.ac-actions {
  display: flex;
  gap: 6px;
  flex-shrink: 0;
  align-items: center;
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
html.dark .ac-title { color: #f1f5f9; }
</style>
