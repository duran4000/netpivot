<template>
  <el-dialog v-model="visible" title="自动发现未纳管设备" width="760px">
    <div class="toolbar-row" style="margin-bottom: 10px">
      <el-select v-model="networkId" placeholder="选择所属网络（必选）" style="width: 200px" :disabled="scanning" @change="onNetworkChange">
        <el-option v-for="n in networks" :key="n.id" :label="n.name" :value="n.id" />
      </el-select>
      <el-tooltip content="每个端口 TCP 建连的最长等待时间（0.1～10 秒，默认 1 秒）。数值越小扫描越快，但网络慢时可能漏报。" placement="top">
        <span style="display: inline-flex; align-items: center; gap: 6px">
          <span class="muted">超时（秒）</span>
          <el-input v-model="timeout" placeholder="1" style="width: 76px" :disabled="scanning" />
        </span>
      </el-tooltip>
      <el-tooltip content="同时进行的连接探测数量（1～1024，默认 16）。开得过大时部分交换机/防火墙会限速或丢弃新连接，导致整段漏报；实测局域网 16 较稳定，建议 8～32。" placement="top">
        <span style="display: inline-flex; align-items: center; gap: 6px">
          <span class="muted">并发数</span>
          <el-input v-model="workers" placeholder="16" style="width: 86px" :disabled="scanning" />
        </span>
      </el-tooltip>
      <el-button v-if="!scanning" type="primary" @click="runDiscover">开始扫描</el-button>
      <el-button v-else type="danger" plain @click="cancelScan">停止扫描</el-button>
    </div>
    <div v-if="subnets.length" style="margin-bottom: 8px; display: flex; flex-wrap: wrap; align-items: center; gap: 6px">
      <span class="muted">IPAM 子网（可多选）：</span>
      <el-checkbox-group v-model="selectedSubnetCidrs" :disabled="scanning" style="display: inline-flex; flex-wrap: wrap; gap: 4px 14px">
        <el-checkbox v-for="s in subnets" :key="s.cidr" :value="s.cidr" :disabled="s.enabled === false">{{ s.cidr }}</el-checkbox>
      </el-checkbox-group>
    </div>
    <el-input
      v-model="cidr"
      type="textarea"
      :rows="2"
      style="margin-bottom: 8px"
      :disabled="scanning"
      placeholder="也可手动填写 CIDR 网段，多个用逗号/空格/换行分隔，例如 172.31.9.0/24, 172.31.10.0/24；全部留空则扫描所选网络下全部启用的 IPAM 子网"
    />
    <div style="margin-bottom: 8px; display: flex; flex-wrap: wrap; align-items: center; gap: 8px">
      <span class="muted">扫描端口：</span>
      <el-radio-group v-model="portMode" size="small" :disabled="scanning">
        <el-radio-button value="preset">预设勾选</el-radio-button>
        <el-radio-button value="custom">自定义</el-radio-button>
        <el-radio-button value="full">全端口</el-radio-button>
      </el-radio-group>
      <template v-if="portMode === 'preset'">
        <el-checkbox-group v-model="presetPorts" :disabled="scanning" style="display: inline-flex; flex-wrap: wrap; gap: 2px 12px">
          <el-checkbox v-for="p in PORT_PRESETS" :key="p.port" :value="p.port">{{ p.label }}</el-checkbox>
        </el-checkbox-group>
      </template>
      <template v-else-if="portMode === 'custom'">
        <el-input
          v-model="customPorts"
          placeholder="如 22,80,8000-8010"
          style="width: 280px"
          :disabled="scanning"
        />
      </template>
      <template v-else>
        <el-tag size="small" type="warning" effect="plain">扫描 1-65535 全部端口，耗时很长；仅支持最多 64 个地址，且不做补扫</el-tag>
      </template>
    </div>
    <div style="margin-bottom: 8px; display: flex; flex-wrap: wrap; align-items: center; gap: 14px">
      <el-tooltip content="允许扫描的最大地址总数（默认 4096）。多网段会按去重后的总地址数一并限制。" placement="top">
        <span style="display: inline-flex; align-items: center; gap: 6px">
          <span class="muted">最大地址数</span>
          <el-input v-model="maxHosts" placeholder="4096" style="width: 86px" :disabled="scanning" />
        </span>
      </el-tooltip>
      <el-tooltip content="首轮未命中的主机用 1.5 倍超时再补扫的轮数（0～3，默认 1），用于减少高并发下的偶发漏报；全端口模式不补扫。" placement="top">
        <span style="display: inline-flex; align-items: center; gap: 6px">
          <span class="muted">补扫轮数</span>
          <el-input v-model="retries" placeholder="1" style="width: 70px" :disabled="scanning" />
        </span>
      </el-tooltip>
      <el-tooltip content="扫描端口后，对未发现开放端口的主机再做一次 ICMP Ping；能响应 Ping 的主机也会列出（显示“仅 ICMP 存活”）。需要系统允许 ping 命令。" placement="top">
        <el-checkbox v-model="pingEnabled" :disabled="scanning">Ping 探测（包含无开放端口但 ICMP 可达的主机）</el-checkbox>
      </el-tooltip>
    </div>
    <div class="muted" style="margin-bottom: 8px">扫描方式：对每个网段内主机并发建立 TCP 连接探测所选端口（可选 Ping 探测），并与设备台账比对；不会对设备做登录或修改。</div>
    <div v-if="scanning || progress.total" style="margin-bottom: 10px">
      <el-progress :percentage="progressPercent()" :status="progressStatus()" :duration="0" />
      <div class="muted" style="margin-top: 4px">
        <template v-if="progress.state === 'running'">
          正在{{ progress.stage || '扫描' }}：已探测 {{ progress.scanned }} / {{ progress.total }} 个地址<template v-if="progress.probes_total">（连接尝试 {{ progress.probes_done }} / {{ progress.probes_total }}）</template>，发现存活 {{ progress.found }} 台
        </template>
        <template v-else-if="progress.state === 'cancelled'">已停止：共探测 {{ progress.scanned }} / {{ progress.total }} 个地址，发现存活 {{ progress.found }} 台</template>
        <template v-else-if="progress.state === 'error'">扫描出错：{{ progress.message }}</template>
        <template v-else>扫描完成：共探测 {{ progress.scanned }} / {{ progress.total }} 个地址，发现存活 {{ progress.found }} 台</template>
      </div>
    </div>
    <template v-if="result">
      <div class="toolbar-row" style="margin-bottom: 8px">
        <span>
          网段 <b class="mono">{{ result.cidr }}</b>：存活 {{ (result.items || []).length }} 台，已纳管 {{ managedCount() }} 台，未纳管 {{ unknownCount() }} 台
        </span>
        <el-tag v-if="result.imported" size="small" type="success" effect="plain">本次已纳管 {{ result.imported }} 台</el-tag>
        <el-button v-if="unknownCount()" size="small" type="primary" plain @click="importDiscovered">
          将未纳管设备批量导入台账（{{ unknownCount() }} 台）
        </el-button>
      </div>
      <div v-if="result.per_cidr" class="muted" style="margin-bottom: 8px">
        各网段命中：
        <span v-for="(n, c) in result.per_cidr" :key="c" style="margin-right: 10px">
          <span class="mono">{{ c }}</span> → {{ n }} 台
        </span>
      </div>
      <el-table :data="result.items" size="small" max-height="340">
        <el-table-column prop="ip" label="IP" width="140" />
        <el-table-column label="开放端口" min-width="140">
          <template #default="{ row }">
            <span v-if="(row.ports || []).length">{{ (row.ports || []).join(', ') }}</span>
            <el-tag v-else-if="row.ping" size="small" type="info" effect="plain">仅 ICMP 存活</el-tag>
            <span v-else>-</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="110">
          <template #default="{ row }">
            <el-tag size="small" :type="row.managed ? 'success' : 'warning'">{{ row.attached_to ? `附属 ${row.attached_to}` : (row.managed ? (row.imported ? '本次已纳管' : '已纳管') : '未纳管') }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="推测类型" width="110"><template #default="{ row }">{{ row.guess || '-' }}</template></el-table-column>
        <el-table-column prop="mac" label="ARP MAC" width="150" />
        <el-table-column prop="vendor" label="厂商" width="100" />
      </el-table>
    </template>
    <template #footer><el-button @click="visible = false">关闭</el-button></template>
  </el-dialog>
</template>

<script setup>
import { computed, onUnmounted, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { get, post, qs } from '../../api'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  networks: { type: Array, default: () => [] },
  defaultNetworkId: { type: [Number, String], default: '' },
})
const emit = defineEmits(['update:modelValue', 'saved'])

const visible = computed({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v),
})

const PORT_PRESETS = [
  { port: 22, label: '22 SSH' },
  { port: 23, label: '23 Telnet' },
  { port: 80, label: '80 HTTP' },
  { port: 443, label: '443 HTTPS' },
  { port: 161, label: '161 SNMP' },
  { port: 3389, label: '3389 RDP' },
  { port: 8080, label: '8080 HTTP 备用' },
]

const cidr = ref('')
const timeout = ref('1')
const workers = ref('16')
const maxHosts = ref('4096')
const retries = ref('1')
const pingEnabled = ref(true)
const portMode = ref('preset')
const presetPorts = ref([22, 23])
const customPorts = ref('')
const networkId = ref(null)
const scanning = ref(false)
const result = ref(null)
const subnets = ref([])
const selectedSubnetCidrs = ref([])
const progress = reactive({
  total: 0, scanned: 0, found: 0, probes_done: 0, probes_total: 0,
  stage: '', state: '', message: '',
})
let jobId = ''
let pollTimer = null
let polling = false

function networkName() {
  return props.networks.find((n) => n.id === networkId.value)?.name || ''
}
function unknownCount() {
  return (result.value?.items || []).filter((x) => !x.managed).length
}
function managedCount() {
  return (result.value?.items || []).filter((x) => x.managed).length
}

function parseCidrs(text) {
  return [...new Set(String(text || '').split(/[,，;；\s]+/).map((x) => x.trim()).filter(Boolean))]
}

async function loadSubnets() {
  const net = networkName()
  subnets.value = []
  selectedSubnetCidrs.value = []
  if (!net) return
  try {
    const res = await get('/api/ipam/subnets' + qs({ network: net }))
    subnets.value = (res.subnets || []).filter((s) => s.cidr)
  } catch (e) {
    subnets.value = []
  }
}

function onNetworkChange() {
  result.value = null
  resetProgress()
  loadSubnets()
}

function resetProgress() {
  progress.total = 0
  progress.scanned = 0
  progress.found = 0
  progress.probes_done = 0
  progress.probes_total = 0
  progress.stage = ''
  progress.state = ''
  progress.message = ''
}

function progressPercent() {
  if (progress.state === 'done') return 100
  if (progress.probes_total > 0 && progress.stage !== 'Ping 探测') {
    return Math.min(99, Math.round((progress.probes_done * 100) / progress.probes_total))
  }
  if (progress.total > 0) return Math.min(99, Math.round((progress.scanned * 100) / progress.total))
  return 0
}

function progressStatus() {
  if (progress.state === 'error') return 'exception'
  if (progress.state === 'done') return 'success'
  return undefined
}

function applyJob(job) {
  progress.total = job.total || 0
  progress.scanned = job.scanned || 0
  progress.found = job.found || 0
  progress.probes_done = job.probes_done || 0
  progress.probes_total = job.probes_total || 0
  progress.stage = job.stage || ''
  progress.state = job.state || ''
  progress.message = job.message || ''
}

function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = null
  }
}

async function pollJob() {
  if (!jobId || polling) return
  polling = true
  try {
    const job = await get('/api/discovery/scan/progress' + qs({ job_id: jobId }))
    applyJob(job)
    if (job.state === 'done') {
      stopPolling()
      scanning.value = false
      result.value = job.result
      if (!job.result?.found) ElMessage.info('扫描完成，未发现存活主机')
    } else if (job.state === 'error') {
      stopPolling()
      scanning.value = false
      ElMessage.error(job.message || '扫描失败')
    } else if (job.state === 'cancelled') {
      stopPolling()
      scanning.value = false
      ElMessage.info('扫描已停止')
    }
  } catch (e) {
    stopPolling()
    scanning.value = false
    progress.state = 'error'
    progress.message = e.message
    ElMessage.error(e.message)
  } finally {
    polling = false
  }
}

async function runDiscover() {
  const net = networkName()
  if (!net) return ElMessage.warning('请先选择设备所属网络')
  if (portMode.value === 'preset' && !presetPorts.value.length) {
    return ElMessage.warning('请至少勾选一个扫描端口')
  }
  if (portMode.value === 'custom' && !customPorts.value.trim()) {
    return ElMessage.warning('请填写自定义端口，例如 22,80,8000-8010')
  }
  const cidrs = [...new Set([...selectedSubnetCidrs.value, ...parseCidrs(cidr.value)])]
  const num = (v, d) => {
    const n = Number(v)
    return Number.isFinite(n) ? n : d
  }
  stopPolling()
  result.value = null
  resetProgress()
  scanning.value = true
  try {
    const job = await post('/api/discovery/scan/start', {
      network: net,
      cidr: '',
      cidrs,
      timeout: num(timeout.value, 1),
      workers: num(workers.value, 16),
      max_hosts: num(maxHosts.value, 4096),
      retries: num(retries.value, 1),
      ping: pingEnabled.value,
      ports_mode: portMode.value,
      ports: portMode.value === 'preset' ? presetPorts.value.join(',')
        : (portMode.value === 'custom' ? customPorts.value.trim() : ''),
    })
    jobId = job.job_id
    applyJob(job)
    pollTimer = setInterval(pollJob, 800)
  } catch (e) {
    scanning.value = false
    ElMessage.error(e.message)
  }
}

async function cancelScan() {
  if (!jobId) return
  try {
    const job = await post('/api/discovery/scan/cancel', { job_id: jobId })
    applyJob(job)
  } catch (e) {
    ElMessage.error(e.message)
  }
}

async function importDiscovered() {
  const net = networkName()
  if (!net) return ElMessage.warning('请先选择设备所属网络')
  const rows = (result.value?.items || []).filter((x) => !x.managed)
  if (!rows.length) return
  const lines = ['ip,name,vendor,device_type,description,network']
  for (const r of rows) {
    lines.push(`${r.ip},${r.ip},huawei,unknown,自动发现（开放端口 ${(r.ports || []).join('/')}）,${net}`)
  }
  try {
    const res = await post('/api/assets/devices/import', { csv: lines.join('\n'), network: net })
    // 导入完成后不自动重新扫描：直接把本次成功导入的设备在扫描结果里标记为已纳管，保持小结准确
    const errorLines = new Set((res.errors || []).map((e) => e.line))
    let marked = 0
    rows.forEach((row, idx) => {
      if (!errorLines.has(idx + 2)) {
        row.managed = true
        row.imported = true
        marked += 1
      }
    })
    if (result.value) {
      result.value.imported = (result.value.imported || 0) + marked
      result.value.unknown = unknownCount()
    }
    const left = unknownCount()
    ElMessage.success(`本次已纳管 ${marked} 台（新增 ${res.created}，关联网络 ${net} ${res.linked} 台）${left ? `，仍有 ${left} 台未纳管` : ''}`)
    emit('saved')
  } catch (e) {
    ElMessage.error(e.message)
  }
}

watch(
  () => props.modelValue,
  (v) => {
    if (v) {
      stopPolling()
      scanning.value = false
      jobId = ''
      resetProgress()
      result.value = null
      cidr.value = ''
      timeout.value = '1'
      workers.value = '16'
      maxHosts.value = '4096'
      retries.value = '1'
      pingEnabled.value = true
      portMode.value = 'preset'
      presetPorts.value = [22, 23]
      customPorts.value = ''
      selectedSubnetCidrs.value = []
      networkId.value = props.defaultNetworkId || (props.networks[0] ? props.networks[0].id : null)
      loadSubnets()
    } else if (jobId && scanning.value) {
      // 关闭弹窗时仍在扫描：停止后台任务，避免继续占用网络
      const id = jobId
      jobId = ''
      stopPolling()
      scanning.value = false
      post('/api/discovery/scan/cancel', { job_id: id }).catch(() => {})
    }
  },
)

onUnmounted(stopPolling)
</script>
