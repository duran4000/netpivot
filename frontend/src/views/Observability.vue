<template>
  <div class="page">
    <div class="page-header">
      <div>
        <h2 class="page-title">可观测性</h2>
        <div class="page-subtitle">Syslog 集中接收、主动探测（Ping / TCP）、SNMP 轮询与端口历史指标趋势</div>
      </div>
      <div class="toolbar-row">
        <el-button :icon="Refresh" :loading="loading" @click="refreshAll">刷新</el-button>
      </div>
    </div>

    <el-tabs v-model="tab" class="card card-pad">
      <!-- 主动探测 -->
      <el-tab-pane label="主动探测" name="probes">
        <div v-if="canManage" class="toolbar-row" style="margin-bottom: 10px">
          <el-input v-model="probeForm.name" placeholder="名称（可选）" style="width: 150px" />
          <recent-search-input v-model="probeForm.target" history-key="observability.probe.target" placeholder="目标 IP / 主机名" style="width: 200px" />
          <el-select v-model="probeForm.method" style="width: 100px">
            <el-option label="Ping" value="ping" /><el-option label="TCP" value="tcp" />
          </el-select>
          <el-input-number v-if="probeForm.method === 'tcp'" v-model="probeForm.port" :min="1" :max="65535" :controls="false" placeholder="端口" style="width: 100px" />
          <el-button @click="addProbe">添加目标</el-button>
          <span class="muted">采集间隔(分钟)</span>
          <el-input-number v-model="probeInterval" :min="1" :max="1440" size="small" />
          <el-button :type="probeEnabled ? 'warning' : 'success'" plain :loading="probeToggling" @click="toggleProbeSchedule">
            {{ probeEnabled ? '暂停定时探测' : '恢复定时探测' }}
          </el-button>
          <el-button type="primary" plain :loading="probeSaving" @click="saveProbes">保存配置</el-button>
          <el-button type="primary" :loading="probing" @click="runProbes">立即探测</el-button>
        </div>
        <div v-else class="muted" style="margin-bottom: 10px">只读模式：仅管理员可修改探测目标、采集间隔与执行探测。</div>
        <el-table :data="probeData.targets || []" size="small" style="margin-bottom: 10px">
          <el-table-column label="名称" min-width="130"><template #default="{ row }">{{ row.name }}</template></el-table-column>
          <el-table-column label="目标" min-width="160"><template #default="{ row }"><span class="mono">{{ row.target }}</span></template></el-table-column>
          <el-table-column label="方式" width="110"><template #default="{ row }">{{ row.method === 'tcp' ? 'TCP ' + row.port : 'Ping' }}</template></el-table-column>
          <el-table-column label="最近结果" width="110">
            <template #default="{ row }">
              <el-tag v-if="!row.latest" size="small" type="info" effect="plain">未探测</el-tag>
              <el-tag v-else size="small" :type="row.latest.ok ? 'success' : 'danger'">{{ row.latest.ok ? '可达' : '不可达' }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="延迟 / 原因" min-width="200">
            <template #default="{ row }">
              <span v-if="row.latest">{{ row.latest.ok ? row.latest.latency_ms + ' ms' : row.latest.detail }}</span>
              <span v-else class="muted">-</span>
            </template>
          </el-table-column>
          <el-table-column label="最近探测时间" width="160"><template #default="{ row }">{{ row.latest?.checked_at || '-' }}</template></el-table-column>
          <el-table-column v-if="canManage" label="操作" width="70">
            <template #default="{ $index }"><el-button link type="danger" size="small" @click="removeProbe($index)">删除</el-button></template>
          </el-table-column>
        </el-table>
        <div class="muted" style="margin-bottom: 6px">最近探测记录（{{ probeData.last_run || '尚未执行' }}）</div>
        <el-table :data="(probeData.history || []).slice(0, 20)" size="small" max-height="260">
          <el-table-column prop="checked_at" label="时间" width="160" />
          <el-table-column prop="name" label="名称" width="140" />
          <el-table-column prop="target" label="目标" width="150" />
          <el-table-column label="方式" width="100"><template #default="{ row }">{{ row.method === 'tcp' ? 'TCP ' + row.port : 'Ping' }}</template></el-table-column>
          <el-table-column label="结果" width="80"><template #default="{ row }"><el-tag size="small" :type="row.ok ? 'success' : 'danger'">{{ row.ok ? '可达' : '不可达' }}</el-tag></template></el-table-column>
          <el-table-column prop="latency_ms" label="延迟(ms)" width="90" />
          <el-table-column prop="detail" label="说明" min-width="200" show-overflow-tooltip />
        </el-table>
      </el-tab-pane>

      <!-- Syslog -->
      <el-tab-pane label="Syslog" name="syslog">
        <div class="toolbar-row" style="margin-bottom: 10px">
          <template v-if="canManage">
            <el-switch v-model="sysForm.enabled" active-text="启用 UDP 接收" />
            <span class="muted">监听端口</span>
            <el-input-number v-model="sysForm.port" :min="1" :max="65535" size="small" />
            <span class="muted">告警关键字（逗号分隔）</span>
            <el-input v-model="sysForm.keywordsText" style="width: 260px" />
            <el-button type="primary" plain :loading="sysSaving" @click="saveSyslog">保存</el-button>
          </template>
          <span v-else class="muted">只读模式</span>
          <el-tag :type="sysStatus.running ? 'success' : 'info'" effect="plain">{{ sysStatus.running ? '监听中 :' + sysStatus.listen_port : '未监听' }}</el-tag>
          <span v-if="sysStatus.error" class="muted">（{{ sysStatus.error }}）</span>
        </div>
        <div class="toolbar-row" style="margin-bottom: 10px">
          <recent-search-input v-model="sysFilter.q" history-key="observability.syslog.q" placeholder="搜索日志内容 / 应用" clearable style="width: 220px" @keyup.enter="loadSyslog" @select="loadSyslog()" />
          <recent-search-input v-model="sysFilter.host" history-key="observability.syslog.host" placeholder="主机名" clearable style="width: 160px" @keyup.enter="loadSyslog" @select="loadSyslog()" />
          <el-button @click="loadSyslog">查询</el-button>
          <el-button type="primary" plain @click="loadSyslog">刷新日志</el-button>
          <span class="muted">共 {{ sysTotal }} 条</span>
        </div>
        <el-table :data="sysItems" size="small" max-height="calc(100vh - 400px)">
          <el-table-column prop="received_at" label="接收时间" width="160" />
          <el-table-column label="级别" width="90">
            <template #default="{ row }"><el-tag size="small" :type="row.severity <= 3 ? 'danger' : row.severity <= 4 ? 'warning' : 'info'" effect="plain">{{ severityLabel(row.severity) }}</el-tag></template>
          </el-table-column>
          <el-table-column prop="host" label="主机" width="150" show-overflow-tooltip />
          <el-table-column prop="app" label="应用" width="110" show-overflow-tooltip />
          <el-table-column prop="message" label="内容" min-width="360" show-overflow-tooltip />
          <el-table-column prop="source_ip" label="来源 IP" width="120" />
        </el-table>
      </el-tab-pane>

      <!-- SNMP -->
      <el-tab-pane label="SNMP" name="snmp">
        <div v-if="canManage" class="toolbar-row" style="margin-bottom: 10px">
          <el-input v-model="snmpForm.name" placeholder="名称（可选）" style="width: 140px" />
          <el-input v-model="snmpForm.host" placeholder="设备 IP" style="width: 150px" />
          <el-input v-model="snmpForm.community" placeholder="团体字" style="width: 130px" />
          <el-input-number v-model="snmpForm.port" :min="1" :max="65535" :controls="false" style="width: 90px" />
          <el-button @click="addSnmp">添加目标</el-button>
          <span class="muted">间隔(分钟)</span>
          <el-input-number v-model="snmpInterval" :min="1" :max="1440" size="small" />
          <el-button type="primary" plain :loading="snmpSaving" @click="saveSnmp">保存配置</el-button>
          <el-button type="primary" :loading="snmpPolling" @click="pollSnmp">立即采集</el-button>
        </div>
        <div v-else class="muted" style="margin-bottom: 10px">只读模式：仅管理员可修改 SNMP 采集目标与执行采集。</div>
        <div class="muted" style="margin-bottom: 8px">默认采集 sysDescr / sysUpTime / sysName。最近采集：{{ snmpData.last_run || '尚未执行' }}</div>
        <el-table :data="snmpData.targets || []" size="small">
          <el-table-column label="名称" width="140"><template #default="{ row }">{{ row.name }}</template></el-table-column>
          <el-table-column label="地址" width="180"><template #default="{ row }"><span class="mono">{{ row.host }}:{{ row.port }}</span></template></el-table-column>
          <el-table-column label="最新指标" min-width="360">
            <template #default="{ row }">
              <div v-for="m in row.metrics" :key="m.key" class="metric-line">
                <b>{{ m.key }}</b>:
                <span v-if="m.sample">{{ m.sample.text_value || m.sample.value }} <span class="muted">({{ m.sample.created_at }})</span></span>
                <span v-else class="muted">暂无</span>
              </div>
            </template>
          </el-table-column>
          <el-table-column v-if="canManage" label="操作" width="70">
            <template #default="{ $index }"><el-button link type="danger" size="small" @click="removeSnmp($index)">删除</el-button></template>
          </el-table-column>
        </el-table>
      </el-tab-pane>

      <!-- 端口趋势 -->
      <el-tab-pane label="端口趋势" name="ports">
        <div class="toolbar-row" style="margin-bottom: 10px">
          <span class="muted">当前网络：{{ network || '全部' }}（每次解析快照后自动记录有流量/错包的端口指标）</span>
          <el-button :icon="Refresh" @click="loadTopPorts">刷新排行</el-button>
        </div>
        <el-table :data="topPorts" size="small" max-height="300" highlight-current-row @current-change="pickPort">
          <el-table-column prop="device_ip" label="设备 IP" width="140" />
          <el-table-column prop="interface" label="端口" min-width="180" />
          <el-table-column label="入向利用率 %" width="120"><template #default="{ row }">{{ Number(row.in_util || 0).toFixed(1) }}</template></el-table-column>
          <el-table-column label="出向利用率 %" width="120"><template #default="{ row }">{{ Number(row.out_util || 0).toFixed(1) }}</template></el-table-column>
          <el-table-column label="错包(入/出)" width="110"><template #default="{ row }">{{ row.in_errors || 0 }} / {{ row.out_errors || 0 }}</template></el-table-column>
          <el-table-column prop="phy_status" label="状态" width="80" />
        </el-table>
        <div v-if="trend.selected" class="trend-card">
          <div class="trend-head">
            <b>{{ trend.selected.device_ip }} · {{ trend.selected.interface }}</b>
            <span class="muted">最近 {{ trend.items.length }} 个采样点</span>
          </div>
          <svg v-if="trend.items.length" :viewBox="`0 0 ${SVG_W} ${SVG_H}`" class="spark">
            <polyline :points="trendPoints('in_util')" fill="none" stroke="#2563eb" stroke-width="2" />
            <polyline :points="trendPoints('out_util')" fill="none" stroke="#16a34a" stroke-width="2" />
            <text x="6" y="14" font-size="11" fill="#2563eb">入向</text>
            <text x="44" y="14" font-size="11" fill="#16a34a">出向</text>
          </svg>
          <div v-else class="muted">暂无历史采样，下一次解析快照后自动生成</div>
          <el-table v-if="trend.items.length" :data="trend.items" size="small" max-height="200" style="margin-top: 8px">
            <el-table-column prop="created_at" label="采样时间" width="170" />
            <el-table-column prop="in_util" label="入向利用率 %" width="130" />
            <el-table-column prop="out_util" label="出向利用率 %" width="130" />
            <el-table-column prop="in_errors" label="入向错包" width="100" />
            <el-table-column prop="out_errors" label="出向错包" width="100" />
          </el-table>
        </div>
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { Refresh } from '@element-plus/icons-vue'
import { get, post, put, qs } from '../api'
import { appState } from '../store'

const network = computed(() => appState.currentNetwork || '')
const canManage = computed(() => appState.auth.user?.role === 'admin')
const loading = ref(false)
const tab = ref('probes')

// ---------- 主动探测 ----------
const probeData = ref({ targets: [], history: [], enabled: true })
const probeInterval = ref(5)
const probeEnabled = ref(true)
const probing = ref(false)
const probeSaving = ref(false)
const probeToggling = ref(false)
const probeForm = reactive({ name: '', target: '', method: 'ping', port: 23 })
async function loadProbes() {
  const res = await get('/api/observability/probes')
  probeData.value = res
  probeInterval.value = res.interval_minutes || 5
  probeEnabled.value = res.enabled !== false
}
function addProbe() {
  const target = probeForm.target.trim()
  if (!target) return ElMessage.warning('请填写探测目标')
  if (probeForm.method === 'tcp' && (!probeForm.port || probeForm.port < 1 || probeForm.port > 65535)) {
    return ElMessage.warning('请填写 1-65535 的 TCP 端口')
  }
  const duplicated = (probeData.value.targets || []).some((t) => (
    t.target === target && t.method === probeForm.method &&
    (probeForm.method !== 'tcp' || Number(t.port) === Number(probeForm.port))
  ))
  if (duplicated) return ElMessage.warning('该探测目标已存在')
  probeData.value.targets = [
    ...(probeData.value.targets || []),
    {
      name: probeForm.name.trim() || target,
      target,
      method: probeForm.method,
      port: probeForm.method === 'tcp' ? probeForm.port : 0,
      latest: null,
    },
  ]
  probeForm.name = ''
  probeForm.target = ''
  ElMessage.info('已添加到列表，点击「保存配置」或「立即探测」生效')
}
function removeProbe(idx) {
  probeData.value.targets.splice(idx, 1)
}
async function saveProbes() {
  probeSaving.value = true
  try {
    const targets = (probeData.value.targets || []).map((t) => ({ name: t.name, target: t.target, method: t.method, port: t.port }))
    await put('/api/observability/probes', { targets, interval_minutes: probeInterval.value, enabled: probeEnabled.value })
    ElMessage.success('探测配置已保存')
    await loadProbes()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    probeSaving.value = false
  }
}
async function toggleProbeSchedule() {
  const next = !probeEnabled.value
  probeToggling.value = true
  try {
    const targets = (probeData.value.targets || []).map((t) => ({ name: t.name, target: t.target, method: t.method, port: t.port }))
    const res = await put('/api/observability/probes', { targets, interval_minutes: probeInterval.value, enabled: next })
    probeEnabled.value = res.enabled !== false
    ElMessage.success(next ? '已恢复定时探测' : '已暂停定时探测，仍可手动立即探测')
    await loadProbes()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    probeToggling.value = false
  }
}
async function runProbes() {
  const targets = (probeData.value.targets || []).map((t) => ({
    name: t.name, target: t.target, method: t.method, port: t.port,
  }))
  if (!targets.length) return ElMessage.warning('请先添加探测目标')
  probing.value = true
  try {
    // 先保存当前列表，确保刚添加但未单独保存的目标也能立即探测并参与定时探测
    await put('/api/observability/probes', { targets, interval_minutes: probeInterval.value, enabled: probeEnabled.value })
    const res = await post('/api/observability/probes/run', {})
    ElMessage.success(`探测完成：可达 ${res.ok}，不可达 ${res.failed}`)
    await loadProbes()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    probing.value = false
  }
}

// ---------- Syslog ----------
const sysForm = reactive({ enabled: true, port: 5514, keywordsText: '' })
const sysStatus = reactive({ running: false, listen_port: 0, error: '' })
const sysSaving = ref(false)
const sysFilter = reactive({ q: '', host: '' })
const sysItems = ref([])
const sysTotal = ref(0)
const SEV = ['紧急', '警报', '严重', '错误', '警告', '通知', '信息', '调试']
const severityLabel = (s) => SEV[s] || String(s)
async function loadSyslogSettings() {
  const res = await get('/api/observability/syslog/settings')
  sysForm.enabled = !!res.enabled
  sysForm.port = res.port || 5514
  sysForm.keywordsText = (res.keywords || []).join(',')
  Object.assign(sysStatus, { running: res.running, listen_port: res.listen_port, error: res.error || '' })
}
async function saveSyslog() {
  sysSaving.value = true
  try {
    const res = await put('/api/observability/syslog/settings', {
      enabled: sysForm.enabled, port: sysForm.port, keywords: sysForm.keywordsText,
    })
    Object.assign(sysStatus, { running: res.running, listen_port: res.listen_port, error: res.error || '' })
    ElMessage.success(res.running ? `已保存并开始监听 UDP ${res.listen_port}` : '已保存（已停止监听）')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    sysSaving.value = false
  }
}
async function loadSyslog() {
  try {
    const res = await get(`/api/observability/syslog${qs({ q: sysFilter.q.trim(), host: sysFilter.host.trim(), limit: 200 })}`)
    sysItems.value = res.items || []
    sysTotal.value = res.total || 0
  } catch (e) {
    ElMessage.error(e.message)
  }
}

// ---------- SNMP ----------
const snmpData = ref({ targets: [] })
const snmpInterval = ref(10)
const snmpSaving = ref(false)
const snmpPolling = ref(false)
const snmpForm = reactive({ name: '', host: '', community: 'public', port: 161 })
async function loadSnmp() {
  const res = await get('/api/observability/snmp')
  snmpData.value = res
  snmpInterval.value = res.interval_minutes || 10
}
function addSnmp() {
  if (!snmpForm.host.trim()) return ElMessage.warning('请填写设备 IP')
  const list = [...(snmpData.value.targets || []).map((t) => ({ name: t.name, host: t.host, community: t.community, port: t.port, oids: t.oids }))]
  list.push({ name: snmpForm.name || snmpForm.host, host: snmpForm.host.trim(), community: snmpForm.community || 'public', port: snmpForm.port || 161, oids: [], metrics: [] })
  snmpData.value.targets = list
  snmpForm.name = ''
  snmpForm.host = ''
  ElMessage.info('已添加到列表，点击「保存配置」生效')
}
function removeSnmp(idx) {
  snmpData.value.targets.splice(idx, 1)
}
async function saveSnmp() {
  snmpSaving.value = true
  try {
    const targets = (snmpData.value.targets || []).map((t) => ({ name: t.name, host: t.host, community: t.community, port: t.port, oids: t.oids || [] }))
    await put('/api/observability/snmp', { targets, interval_minutes: snmpInterval.value })
    ElMessage.success('SNMP 配置已保存')
    await loadSnmp()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    snmpSaving.value = false
  }
}
async function pollSnmp() {
  snmpPolling.value = true
  try {
    const res = await post('/api/observability/snmp/poll', {})
    ElMessage.success(`SNMP 采集完成：成功 ${res.ok}，失败 ${res.failed}`)
    await loadSnmp()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    snmpPolling.value = false
  }
}

// ---------- 端口趋势 ----------
const topPorts = ref([])
const SVG_W = 620
const SVG_H = 140
const trend = reactive({ selected: null, items: [] })
async function loadTopPorts() {
  try {
    const res = await get(`/api/observability/ports/top${qs({ network: network.value, limit: 20 })}`)
    topPorts.value = res.items || []
  } catch (e) {
    ElMessage.error(e.message)
  }
}
async function pickPort(row) {
  if (!row) return
  trend.selected = row
  try {
    const res = await get(`/api/observability/ports/trend${qs({
      network: network.value, device_ip: row.device_ip, interface: row.interface, limit: 60,
    })}`)
    trend.items = res.items || []
  } catch (e) {
    ElMessage.error(e.message)
  }
}
function trendPoints(key) {
  const items = trend.items || []
  if (!items.length) return ''
  const maxVal = Math.max(10, ...items.map((x) => Number(x[key] || 0)))
  return items.map((x, i) => {
    const px = items.length === 1 ? SVG_W / 2 : 10 + (i / (items.length - 1)) * (SVG_W - 20)
    const py = SVG_H - 14 - (Number(x[key] || 0) / maxVal) * (SVG_H - 30)
    return `${px.toFixed(1)},${py.toFixed(1)}`
  }).join(' ')
}

async function refreshAll() {
  loading.value = true
  try {
    await Promise.all([loadProbes(), loadSyslogSettings(), loadSyslog(), loadSnmp(), loadTopPorts()])
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

watch(network, () => loadTopPorts())
onMounted(refreshAll)
</script>

<style scoped>
.metric-line { line-height: 1.7; font-size: 12px; }
.trend-card { margin-top: 12px; border: 1px solid #e5e7eb; border-radius: 8px; padding: 12px; }
.trend-head { display: flex; justify-content: space-between; margin-bottom: 8px; font-size: 13px; }
.spark { width: 100%; height: 150px; background: #0f172a0a; border-radius: 6px; }
</style>
