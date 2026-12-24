<template>
  <el-dialog v-model="visible" title="自动发现未纳管设备" width="720px">
    <div class="toolbar-row" style="margin-bottom: 10px">
      <el-select v-model="networkId" placeholder="选择所属网络（必选）" style="width: 200px" @change="onNetworkChange">
        <el-option v-for="n in networks" :key="n.id" :label="n.name" :value="n.id" />
      </el-select>
      <el-input v-model="timeout" placeholder="超时秒" style="width: 90px" />
      <el-button type="primary" :loading="scanning" @click="runDiscover">开始扫描</el-button>
    </div>
    <div v-if="subnets.length" style="margin-bottom: 8px; display: flex; flex-wrap: wrap; align-items: center; gap: 6px">
      <span class="muted">IPAM 子网（可多选）：</span>
      <el-checkbox-group v-model="selectedSubnetCidrs" style="display: inline-flex; flex-wrap: wrap; gap: 4px 14px">
        <el-checkbox v-for="s in subnets" :key="s.cidr" :value="s.cidr" :disabled="s.enabled === false">{{ s.cidr }}</el-checkbox>
      </el-checkbox-group>
    </div>
    <el-input
      v-model="cidr"
      type="textarea"
      :rows="2"
      style="margin-bottom: 8px"
      placeholder="也可手动填写 CIDR 网段，多个用逗号/空格/换行分隔，例如 172.31.9.0/24, 172.31.10.0/24；全部留空则扫描所选网络下全部启用的 IPAM 子网"
    />
    <div class="muted" style="margin-bottom: 8px">扫描方式：对每个网段内主机并发探测 TCP 22/23/80/443/161 端口，并与设备台账比对；不会对设备做登录或修改。</div>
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
      <el-table :data="result.items" size="small" max-height="340">
        <el-table-column prop="ip" label="IP" width="140" />
        <el-table-column label="开放端口" min-width="140"><template #default="{ row }">{{ (row.ports || []).join(', ') }}</template></el-table-column>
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
import { computed, ref, watch } from 'vue'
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

const cidr = ref('')
const timeout = ref('0.6')
const networkId = ref(null)
const scanning = ref(false)
const result = ref(null)
const subnets = ref([])
const selectedSubnetCidrs = ref([])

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
  loadSubnets()
}

async function runDiscover() {
  const net = networkName()
  if (!net) return ElMessage.warning('请先选择设备所属网络')
  const cidrs = [...new Set([...selectedSubnetCidrs.value, ...parseCidrs(cidr.value)])]
  scanning.value = true
  result.value = null
  try {
    result.value = await post('/api/discovery/scan', {
      network: net, cidr: '', cidrs, timeout: Number(timeout.value) || 0.6,
    })
    if (!result.value.found) ElMessage.info('扫描完成，未发现存活主机')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    scanning.value = false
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
      result.value = null
      cidr.value = ''
      timeout.value = '0.6'
      selectedSubnetCidrs.value = []
      networkId.value = props.defaultNetworkId || (props.networks[0] ? props.networks[0].id : null)
      loadSubnets()
    }
  },
)
</script>
