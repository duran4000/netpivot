<template>
  <div class="page diagnose-page">
    <div class="page-header">
      <div>
        <h2 class="page-title">排障向导</h2>
        <div class="page-subtitle">输入 IP / MAC / 设备名，一键执行 ARP、MAC、接入端口、VLAN/STP、网关路径、IP 台账与冲突检查，输出带证据的诊断结论</div>
      </div>
    </div>

    <div class="card card-pad search-card">
      <div class="toolbar-row">
        <el-select v-model="network" placeholder="自动识别网络" clearable filterable style="width: 190px">
          <el-option v-for="n in networks" :key="n.network" :label="n.network" :value="n.network" />
        </el-select>
        <el-input v-model="query" placeholder="输入 IP / MAC / 设备名，例如 192.0.2.10 或 00e0-fc09-bcf9" clearable style="flex: 1; min-width: 280px" @keyup.enter="run(true)">
          <template #prefix><el-icon><Search /></el-icon></template>
        </el-input>
        <el-button type="primary" :icon="FirstAidKit" :loading="loading" @click="run(true)">开始诊断</el-button>
      </div>
      <div v-if="history.length" class="history-row">
        <span class="muted">最近诊断：</span>
        <el-tag v-for="h in history" :key="h" size="small" effect="plain" class="clickable-tag" @click="useHistory(h)">{{ h }}</el-tag>
        <el-button link size="small" type="info" @click="clearHistory">清空</el-button>
      </div>
    </div>

    <template v-if="result">
      <div class="summary-card card" :class="'st-' + result.summary.status">
        <div class="summary-icon">
          <el-icon :size="34"><component :is="statusIcon(result.summary.status)" /></el-icon>
        </div>
        <div class="summary-main">
          <div class="summary-title">
            {{ result.summary.title }}
            <el-tag size="small" :type="statusTagType(result.summary.status)">{{ statusLabel(result.summary.status) }}</el-tag>
            <el-tag size="small" type="info" effect="plain">{{ result.kind === 'device' ? '设备诊断' : '终端/地址诊断' }}</el-tag>
          </div>
          <div class="target-chips">
            <span v-if="result.target.ip" class="chip mono">{{ result.target.ip }}</span>
            <span v-if="result.target.mac_display" class="chip mono">MAC {{ result.target.mac_display }}</span>
            <span v-if="result.target.hostname" class="chip">{{ result.target.hostname }}</span>
            <span v-if="result.target.owner" class="chip">使用人 {{ result.target.owner }}</span>
            <span v-if="result.network" class="chip">网络 {{ result.network }}</span>
            <span v-if="result.target.vendor" class="chip">{{ result.target.vendor }} {{ result.target.model }}</span>
          </div>
          <div v-if="result.summary.suggestions?.length" class="suggestion-list">
            <div v-for="(s, i) in result.summary.suggestions" :key="i" class="suggestion-item">
              <el-icon><ArrowRight /></el-icon><span>{{ s }}</span>
            </div>
          </div>
        </div>
      </div>

      <div class="diag-grid">
        <div class="steps-col">
          <div class="card card-pad">
            <div class="card-head">
              <div class="card-title">诊断检查项（{{ result.steps.length }}）</div>
              <span class="muted">按链路顺序逐项检查</span>
            </div>
            <div class="timeline">
              <div v-for="(s, idx) in result.steps" :key="s.key + idx" class="tl-item" :class="'st-' + s.status">
                <div class="tl-marker">
                  <el-icon :size="18"><component :is="statusIcon(s.status)" /></el-icon>
                </div>
                <div class="tl-card">
                  <div class="tl-head">
                    <span class="tl-title">{{ s.title }}</span>
                    <el-tag size="small" :type="statusTagType(s.status)" effect="light">{{ statusLabel(s.status) }}</el-tag>
                  </div>
                  <div class="tl-detail">{{ s.detail }}</div>
                  <ul v-if="s.evidence?.length" class="tl-evidence">
                    <li v-for="(ev, i) in s.evidence" :key="i" class="mono">{{ ev }}</li>
                  </ul>
                  <div v-if="s.suggestion" class="tl-suggestion">
                    <el-icon><InfoFilled /></el-icon><span>{{ s.suggestion }}</span>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <div v-if="result.path && result.path.nodes?.length" class="card card-pad path-card">
            <div class="card-head">
              <div class="card-title">网关路径推演</div>
              <el-tag v-if="result.path.same" size="small" type="info">网关即接入设备</el-tag>
              <el-tag v-else-if="result.path.found" size="small" type="success">{{ result.path.hops }} 跳 LLDP 路径</el-tag>
              <el-tag v-else size="small" type="warning">未找到完整路径</el-tag>
            </div>
            <div v-if="result.path.found" class="path-flow">
              <template v-for="(n, i) in result.path.nodes" :key="i">
                <div class="path-node" :class="{ first: i === 0, last: i === result.path.nodes.length - 1 }">
                  <div class="path-label">{{ n.label }}</div>
                  <div class="path-ip mono">{{ n.ip || '' }}</div>
                </div>
                <el-icon v-if="i < result.path.nodes.length - 1" class="path-arrow"><Right /></el-icon>
              </template>
            </div>
            <div v-else class="muted">{{ result.path.reason || '缺少 LLDP 邻居数据' }}</div>
          </div>
        </div>

        <div class="side-col">
          <div class="card card-pad">
            <div class="card-title" style="margin-bottom: 10px">快速操作</div>
            <div class="quick-actions">
              <el-button v-if="result.kind === 'terminal' && (result.target.ip || result.target.mac)" type="primary" plain @click="goTerminal">
                查看终端接入拓扑
              </el-button>
              <el-button v-if="result.terminal?.switch_ip" plain @click="goPorts">
                打开接入设备端口面板
              </el-button>
              <el-button v-if="result.target.ip" plain @click="goIpam">查看 IP 台账</el-button>
              <el-button v-if="result.network" plain @click="goTopology">打开网络拓扑</el-button>
              <el-button v-if="result.kind === 'device' && result.target.ip" plain @click="goDevicePanel">查看设备端口面板</el-button>
              <el-button v-if="isAdmin && !createdTicket" type="warning" plain :loading="creatingTicket" @click="createTicket">转工单跟进</el-button>
              <el-button v-if="createdTicket" type="success" plain @click="$router.push('/tickets')">查看工单 #{{ createdTicket.id }}</el-button>
            </div>
          </div>

          <div v-if="result.terminal" class="card card-pad">
            <div class="card-title" style="margin-bottom: 10px">接入位置</div>
            <el-descriptions :column="1" border size="small">
              <el-descriptions-item label="接入设备">{{ result.terminal.switch_name }}（{{ result.terminal.switch_ip }}）</el-descriptions-item>
              <el-descriptions-item label="接入端口"><span class="mono">{{ result.terminal.interface || '-' }}</span></el-descriptions-item>
              <el-descriptions-item label="判定">
                <el-tag size="small" :type="result.terminal.edge_kind === 'access' ? 'success' : 'warning'">
                  {{ result.terminal.edge_kind === 'unmanaged' ? '对端未纳管设备' : result.terminal.is_edge ? '末端接入端口' : result.terminal.type === 'L3_Gateway' ? '三层网关' : '上联/互联端口' }}
                </el-tag>
              </el-descriptions-item>
              <el-descriptions-item label="VLAN / 模式">{{ result.terminal.vlan || '-' }} · {{ result.terminal.port_mode || '-' }}</el-descriptions-item>
              <el-descriptions-item label="端口描述">{{ result.terminal.port_desc || '-' }}</el-descriptions-item>
              <el-descriptions-item label="端口状态">{{ result.terminal.port_status || '-' }} {{ result.terminal.port_speed || '' }}</el-descriptions-item>
              <el-descriptions-item label="网关">{{ result.terminal.gateway_name || '-' }} {{ result.terminal.gateway_ip || '' }}</el-descriptions-item>
            </el-descriptions>
          </div>

          <div v-if="result.kind === 'terminal'" class="card card-pad">
            <div class="card-title" style="margin-bottom: 10px">IP 台账与冲突</div>
            <div v-if="result.ipam" class="kv-list">
              <div><span>状态</span><b>{{ statusText(result.ipam.status) }}</b></div>
              <div><span>使用人</span><b>{{ result.ipam.owner || '-' }}</b></div>
              <div><span>用途</span><b>{{ result.ipam.purpose || '-' }}</b></div>
              <div><span>绑定 MAC</span><b class="mono">{{ result.ipam.mac_address || '-' }}</b></div>
              <div><span>观测 MAC</span><b class="mono">{{ result.ipam.observed_mac || '-' }}</b></div>
            </div>
            <div v-else class="muted" style="margin-bottom: 6px">未在 IPAM 台账中找到匹配记录</div>
            <div v-if="result.conflicts?.length" class="conflict-list">
              <div v-for="(c, i) in result.conflicts" :key="i" class="conflict-item">
                <el-tag size="small" :type="c.severity === 'error' ? 'danger' : 'warning'">{{ c.label }}</el-tag>
                <span>{{ c.message }}</span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </template>

    <div v-else-if="!loading" class="card card-pad guide-card">
      <div class="guide-title">一键排障说明</div>
      <div class="guide-grid">
        <div class="guide-step"><b>1</b><div><div class="gs-title">输入 IP / MAC / 设备名</div><div class="muted">网络可留空自动识别</div></div></div>
        <div class="guide-step"><b>2</b><div><div class="gs-title">自动检查链路各环节</div><div class="muted">台账 → ARP → 接入端口 → VLAN/STP → 网关路径 → 冲突/漂移</div></div></div>
        <div class="guide-step"><b>3</b><div><div class="gs-title">输出结论与下一步建议</div><div class="muted">可直接跳转拓扑、端口面板、IP 台账继续处理</div></div></div>
      </div>
      <div class="muted" style="margin-top: 12px">
        示例：<el-tag size="small" class="clickable-tag" @click="useHistory('192.0.2.10')">192.0.2.10</el-tag>
        <el-tag size="small" class="clickable-tag" @click="useHistory('198.51.100.2')">198.51.100.2（设备）</el-tag>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  Search, FirstAidKit, CircleCheckFilled, CircleCloseFilled, WarningFilled, InfoFilled, ArrowRight, Right,
} from '@element-plus/icons-vue'
import { get, post, qs } from '../api'
import { appState, refreshOverview, setCurrentNetwork } from '../store'

const HISTORY_KEY = 'netpivot.diagnose.history'
const route = useRoute()
const router = useRouter()
const networks = computed(() => appState.networks || [])
const network = ref(appState.currentNetwork || '')
const query = ref('')
const loading = ref(false)
const result = ref(null)
const creatingTicket = ref(false)
const createdTicket = ref(null)
const isAdmin = computed(() => appState.auth.user?.role === 'admin')
const history = ref(readHistory())
let seq = 0

function readHistory() {
  try {
    const arr = JSON.parse(localStorage.getItem(HISTORY_KEY) || '[]')
    return Array.isArray(arr) ? arr.slice(0, 8) : []
  } catch {
    return []
  }
}
function saveHistory(q) {
  const next = [q, ...history.value.filter((x) => x.toLowerCase() !== q.toLowerCase())].slice(0, 8)
  history.value = next
  localStorage.setItem(HISTORY_KEY, JSON.stringify(next))
}
function clearHistory() {
  history.value = []
  localStorage.removeItem(HISTORY_KEY)
}
function statusIcon(st) {
  return { ok: CircleCheckFilled, warn: WarningFilled, fail: CircleCloseFilled, info: InfoFilled }[st] || InfoFilled
}
function statusLabel(st) {
  return { ok: '通过', warn: '关注', fail: '异常', info: '信息' }[st] || st
}
function statusTagType(st) {
  return { ok: 'success', warn: 'warning', fail: 'danger', info: 'info' }[st] || 'info'
}
function statusText(st) {
  return { free: '空闲', allocated: '已分配', reserved: '保留', observed: '已观测未登记', disabled: '已禁用' }[st] || st
}

async function run(updateUrl = false) {
  const q = query.value.trim()
  if (!q) {
    ElMessage.warning('请输入要诊断的 IP、MAC 或设备名')
    return
  }
  const my = ++seq
  loading.value = true
  createdTicket.value = null
  try {
    const res = await get(`/api/ops/diagnose${qs({ q, network: network.value })}`)
    if (my !== seq) return
    result.value = res
    saveHistory(q)
    if (updateUrl) {
      router.replace({ path: '/diagnose', query: { q, ...(network.value ? { network: network.value } : {}) } })
    }
  } catch (e) {
    if (my === seq) {
      result.value = null
      ElMessage.error(e.message)
    }
  } finally {
    if (my === seq) loading.value = false
  }
}

function useHistory(h) {
  query.value = h
  run(true)
}

function goTerminal() {
  const q = result.value?.target.ip || result.value?.target.mac_display || result.value?.query
  router.push({ path: '/terminal', query: { q, ...(result.value.network ? { network: result.value.network } : {}) } })
}
function goPorts() {
  const sw = result.value?.terminal?.switch_ip
  if (!sw) return
  router.push({ path: '/ports', query: { network: result.value.network, device: sw, ...(result.value.terminal.interface ? { port: result.value.terminal.interface } : {}) } })
}
function goDevicePanel() {
  router.push({ path: '/ports', query: { network: result.value.network, device: result.value.target.ip } })
}
function goIpam() {
  if (!result.value?.target.ip) return
  router.push({ path: '/ipam', query: { q: result.value.target.ip, ...(result.value.network ? { network: result.value.network } : {}) } })
}
async function createTicket() {
  const r = result.value
  if (!r || creatingTicket.value) return
  creatingTicket.value = true
  try {
    const target = r.target || {}
    const name = target.label || target.ip || target.mac_display || query.value
    const stepLines = (r.steps || []).map((s) => `- [${statusLabel(s.status)}] ${s.title}：${s.detail || ''}`)
    const content = [
      `来源：排障向导`,
      `目标：${name}${target.ip ? `（${target.ip}）` : ''}${target.mac_display ? ` MAC ${target.mac_display}` : ''}`,
      `网络：${r.network || '-'}`,
      `结论：${r.summary?.title || '-'}`,
      r.summary?.message ? `说明：${r.summary.message}` : '',
      '',
      ...stepLines,
    ].filter((x) => x !== undefined).join('\n')
    const row = await post('/api/tickets', {
      title: `[排障] ${name} · ${r.summary?.title || '诊断跟进'}`.slice(0, 120),
      content: content.slice(0, 4000),
      priority: r.summary?.status === 'fail' ? 'high' : 'normal',
      network_name: r.network || '',
      ticket_type: 'diagnose',
    })
    createdTicket.value = row
    ElMessage.success(`已创建工单 #${row.id}`)
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    creatingTicket.value = false
  }
}
function goTopology() {
  router.push({ path: '/topology', query: { ...(result.value.network ? { network: result.value.network } : {}) } })
}

watch(network, (val) => {
  if (val) setCurrentNetwork(val)
})

watch(
  () => route.query.q,
  (val) => {
    if (route.path !== '/diagnose') return
    if (typeof val === 'string' && val.trim() && val.trim() !== query.value) {
      query.value = val.trim()
      run(false)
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
  const qNet = typeof route.query.network === 'string' ? route.query.network : ''
  if (qNet && networks.value.some((n) => n.network === qNet)) {
    network.value = qNet
    setCurrentNetwork(qNet)
  }
  const q = typeof route.query.q === 'string' ? route.query.q.trim() : ''
  if (q) {
    query.value = q
    run(false)
  }
})
</script>

<style scoped>
.diagnose-page {
  overflow: auto;
}
.search-card {
  margin-bottom: 14px;
}
.history-row {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px dashed #e5e7eb;
}
.clickable-tag {
  cursor: pointer;
}
.summary-card {
  display: flex;
  align-items: flex-start;
  gap: 16px;
  padding: 18px 20px;
  margin-bottom: 14px;
  border-left: 5px solid #94a3b8;
  background: #fff;
}
.summary-card.st-ok { border-left-color: #16a34a; background: linear-gradient(90deg, #f0fdf4, #fff 55%); }
.summary-card.st-warn { border-left-color: #f59e0b; background: linear-gradient(90deg, #fffbeb, #fff 55%); }
.summary-card.st-fail { border-left-color: #dc2626; background: linear-gradient(90deg, #fef2f2, #fff 55%); }
.summary-card.st-info { border-left-color: #3b82f6; background: linear-gradient(90deg, #eff6ff, #fff 55%); }
.summary-icon { flex-shrink: 0; margin-top: 2px; }
.st-ok .summary-icon { color: #16a34a; }
.st-warn .summary-icon { color: #d97706; }
.st-fail .summary-icon { color: #dc2626; }
.st-info .summary-icon { color: #2563eb; }
.summary-main { flex: 1; min-width: 0; }
.summary-title {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 17px;
  font-weight: 700;
  color: #111827;
}
.target-chips {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 8px;
}
.chip {
  font-size: 12px;
  color: #374151;
  background: #f1f5f9;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  padding: 2px 8px;
}
.suggestion-list {
  margin-top: 10px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.suggestion-item {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  font-size: 12.5px;
  color: #4b5563;
  line-height: 1.6;
}
.suggestion-item .el-icon {
  color: #2563eb;
  margin-top: 3px;
  flex-shrink: 0;
}
.diag-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 340px;
  gap: 14px;
  align-items: start;
}
@media (max-width: 960px) {
  .diag-grid {
    grid-template-columns: 1fr;
  }
}
.steps-col, .side-col {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}
.timeline {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-left: 4px;
}
.tl-item {
  display: flex;
  gap: 12px;
  position: relative;
}
.tl-item:not(:last-child)::before {
  content: '';
  position: absolute;
  left: 15px;
  top: 32px;
  bottom: -12px;
  width: 2px;
  background: #e5e7eb;
}
.tl-marker {
  width: 32px;
  height: 32px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  background: #f1f5f9;
  color: #64748b;
  z-index: 1;
  border: 2px solid #e2e8f0;
}
.tl-item.st-ok .tl-marker { background: #dcfce7; color: #16a34a; border-color: #86efac; }
.tl-item.st-warn .tl-marker { background: #fef3c7; color: #d97706; border-color: #fcd34d; }
.tl-item.st-fail .tl-marker { background: #fee2e2; color: #dc2626; border-color: #fca5a5; }
.tl-item.st-info .tl-marker { background: #dbeafe; color: #2563eb; border-color: #93c5fd; }
.tl-card {
  flex: 1;
  min-width: 0;
  border: 1px solid #e5e7eb;
  border-radius: 9px;
  padding: 10px 12px;
  background: #fff;
}
.tl-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 4px;
}
.tl-title {
  font-size: 13.5px;
  font-weight: 600;
  color: #111827;
}
.tl-detail {
  font-size: 12.5px;
  color: #4b5563;
  line-height: 1.65;
  word-break: break-all;
}
.tl-evidence {
  margin: 6px 0 0;
  padding: 6px 10px 6px 22px;
  background: #f8fafc;
  border-radius: 6px;
  font-size: 11.5px;
  color: #475569;
  line-height: 1.7;
}
.tl-suggestion {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  margin-top: 8px;
  padding: 6px 8px;
  background: #eff6ff;
  border-radius: 6px;
  font-size: 12px;
  color: #1d4ed8;
  line-height: 1.55;
}
.tl-suggestion .el-icon {
  margin-top: 2px;
  flex-shrink: 0;
}
.path-flow {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}
.path-node {
  border: 1px solid #dbeafe;
  background: #f8fbff;
  border-radius: 8px;
  padding: 6px 10px;
  min-width: 110px;
  text-align: center;
}
.path-node.first { border-color: #86efac; background: #f0fdf4; }
.path-node.last { border-color: #93c5fd; background: #eff6ff; }
.path-label {
  font-size: 12px;
  font-weight: 600;
  color: #111827;
  word-break: break-all;
}
.path-ip {
  font-size: 10.5px;
  color: #6b7280;
  margin-top: 2px;
}
.path-arrow {
  color: #94a3b8;
  flex-shrink: 0;
}
.quick-actions {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.quick-actions .el-button {
  margin-left: 0;
  width: 100%;
}
.kv-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: 12.5px;
}
.kv-list > div {
  display: flex;
  justify-content: space-between;
  gap: 10px;
}
.kv-list span {
  color: #6b7280;
  flex-shrink: 0;
}
.kv-list b {
  color: #111827;
  font-weight: 500;
  text-align: right;
  word-break: break-all;
}
.conflict-list {
  margin-top: 8px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.conflict-item {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  font-size: 12px;
  color: #4b5563;
  line-height: 1.55;
}
.guide-card {
  padding: 22px 24px;
}
.guide-title {
  font-size: 15px;
  font-weight: 600;
  color: #111827;
  margin-bottom: 14px;
}
.guide-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 12px;
}
.guide-step {
  display: flex;
  gap: 10px;
  align-items: flex-start;
  border: 1px solid #e5e7eb;
  border-radius: 9px;
  padding: 12px;
  background: #fbfcfe;
}
.guide-step b {
  width: 24px;
  height: 24px;
  border-radius: 50%;
  background: #2563eb;
  color: #fff;
  font-size: 12px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.gs-title {
  font-size: 13px;
  font-weight: 600;
  color: #1f2937;
}
html.dark .summary-title, html.dark .tl-title, html.dark .path-label, html.dark .guide-title, html.dark .kv-list b { color: #f1f5f9; }
html.dark .tl-card, html.dark .path-node, html.dark .guide-step { background: #111827; border-color: #1f2937; }
html.dark .tl-evidence { background: #0f172a; color: #cbd5e1; }
html.dark .summary-card { background: #111827; }
html.dark .chip { background: #1e293b; border-color: #334155; color: #cbd5e1; }
</style>
