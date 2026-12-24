<template>
  <el-drawer v-model="visible" title="IP 详情" size="520px" destroy-on-close>
    <div v-if="data" class="detail-body">
      <div class="detail-ip">
        <span class="mono">{{ data.ip.ip_address }}</span>
        <el-tag size="small" :type="statusType(data.ip.status)">{{ data.ip.status_label }}</el-tag>
        <el-tag v-for="c in data.ip.conflict_messages" :key="c" size="small" type="danger" effect="plain">{{ c }}</el-tag>
      </div>
      <el-descriptions :column="1" border size="small">
        <el-descriptions-item label="网络 / 网段">{{ data.ip.network_name }} · {{ data.ip.subnet_name || data.ip.subnet_cidr || '未归属网段' }}</el-descriptions-item>
        <el-descriptions-item label="VLAN / VRF">
          <template v-if="data.ip.vlan_cidr">
            {{ data.ip.vlan_interface || '-' }}<span v-if="data.ip.vlan_id">（VLAN {{ data.ip.vlan_id }}）</span> · VRF {{ data.ip.vlan_vrf || '默认' }}
          </template>
          <span v-else class="muted">未从快照识别到 VLAN 接口</span>
        </el-descriptions-item>
        <el-descriptions-item label="子网范围">
          <template v-if="data.ip.vlan_cidr">
            {{ data.ip.vlan_cidr }}<span class="muted">（网关 {{ data.ip.vlan_gateway }}）</span>
          </template>
          <template v-else>{{ data.ip.subnet_cidr || '-' }}<span v-if="data.ip.subnet_gateway" class="muted">（网关 {{ data.ip.subnet_gateway }}）</span></template>
        </el-descriptions-item>
        <el-descriptions-item label="登记 MAC">{{ data.ip.mac_display || '-' }}</el-descriptions-item>
        <el-descriptions-item label="主机名">{{ data.ip.hostname || '-' }}</el-descriptions-item>
        <el-descriptions-item label="使用人 / 单位">{{ [data.ip.owner, data.ip.org].filter(Boolean).join(' / ') || '-' }}</el-descriptions-item>
        <el-descriptions-item label="联系电话">{{ data.ip.phone || '-' }}</el-descriptions-item>
        <el-descriptions-item label="用途 / 备注">{{ [data.ip.purpose, data.ip.note].filter(Boolean).join(' · ') || '-' }}</el-descriptions-item>
        <el-descriptions-item label="来源 / 关联申请">{{ data.ip.source_label || '-' }}<span v-if="data.ip.request_id"> · 申请 #{{ data.ip.request_id }}</span></el-descriptions-item>
        <el-descriptions-item label="快照观测">
          {{ data.ip.observed_macs?.length ? data.ip.observed_macs.join(' / ') : (data.ip.observed_mac_display || '无观测 MAC') }}
          <span v-if="data.ip.observed_hostname"> / {{ data.ip.observed_hostname }}</span>
          <span v-if="data.ip.observed_at" class="muted">（{{ data.ip.observed_at }}）</span>
        </el-descriptions-item>
        <el-descriptions-item label="分配 / 更新时间">{{ data.ip.assigned_at || '-' }} / {{ data.ip.updated_at || '-' }}（{{ data.ip.updated_by || '-' }}）</el-descriptions-item>
      </el-descriptions>

      <div class="detail-sub">接入定位与快捷操作</div>
      <div v-if="terminal" class="detail-terminal">
        <div class="dt-line">
          <el-tag size="small" :type="terminal.edge_kind === 'access' ? 'success' : 'warning'">
            {{ terminal.edge_kind === 'unmanaged' ? '对端未纳管设备' : terminal.is_edge ? '末端接入端口' : terminal.type === 'L3_Gateway' ? '三层网关' : '上联/互联端口' }}
          </el-tag>
          <span><b>{{ terminal.switch_name }}</b>（<span class="mono">{{ terminal.switch_ip }}</span>）</span>
          <span class="mono">{{ terminal.interface || '-' }}</span>
          <span class="muted">VLAN {{ terminal.vlan || '-' }}</span>
        </div>
        <div v-if="terminal.port_desc" class="muted">端口描述：{{ terminal.port_desc }}</div>
      </div>
      <div v-else class="muted" style="margin-bottom: 8px">未从快照定位到接入端口（可能未对账或该 IP 未接入纳管设备）</div>
      <div class="toolbar-row" style="margin-bottom: 6px">
        <el-button size="small" plain type="primary" @click="goTerminalFromDetail">终端接入拓扑</el-button>
        <el-button size="small" plain @click="goDiagnoseFromDetail">一键排障</el-button>
        <el-button v-if="terminal?.switch_ip" size="small" plain @click="goPortsFromDetail">设备端口面板</el-button>
        <el-button size="small" plain @click="goTopologyFromDetail">打开网络拓扑</el-button>
      </div>

      <template v-if="data.request">
        <div class="detail-sub">关联网络申请</div>
        <el-descriptions :column="1" border size="small">
          <el-descriptions-item label="申请编号">#{{ data.request.id }}（{{ data.request.status }}）</el-descriptions-item>
          <el-descriptions-item label="申请人">{{ data.request.requester_name }}（{{ data.request.requester_username }}）</el-descriptions-item>
          <el-descriptions-item label="类型">{{ data.request.request_type }} · {{ data.request.network_name }}</el-descriptions-item>
          <el-descriptions-item label="用途">{{ data.request.purpose || '-' }}</el-descriptions-item>
          <el-descriptions-item label="审批意见">{{ data.request.review_note || '-' }}</el-descriptions-item>
        </el-descriptions>
      </template>

      <div class="detail-sub">操作历史</div>
      <div v-if="data.history.length" class="history-list">
        <div v-for="h in data.history" :key="h.id" class="history-item">
          <div class="history-head">
            <el-tag size="small" effect="plain">{{ historyActionLabel(h.action) }}</el-tag>
            <span class="muted">{{ h.created_at }} · {{ h.operator || 'system' }}</span>
          </div>
          <div class="history-detail">{{ h.detail }}</div>
        </div>
      </div>
      <div v-else class="muted">暂无操作历史</div>
    </div>
    <el-empty v-else description="加载中..." />
  </el-drawer>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { get, qs } from '../../api'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  ipId: { type: [Number, String], default: null },
})
const emit = defineEmits(['update:modelValue'])

const router = useRouter()
const visible = computed({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v),
})
const data = ref(null)
const terminal = ref(null)

function statusType(s) {
  return { free: 'info', allocated: 'primary', reserved: 'warning', observed: 'warning', registered: 'info', disabled: 'info' }[s] || 'info'
}
function historyActionLabel(a) {
  return {
    allocate: '分配', reserve: '保留', release: '释放', bind: '绑定 MAC', unbind: '解绑 MAC', update: '修改台账',
    register: '登记参考',
  }[a] || a
}

async function loadDetail(id) {
  data.value = null
  terminal.value = null
  try {
    data.value = await get(`/api/ipam/ips/${id}`)
    try {
      const ip = data.value.ip.ip_address
      const net = data.value.ip.network_name
      const q = ip || data.value.ip.observed_mac_display || ''
      if (q) {
        const res = await get(`/api/analysis/terminal${qs({ q, network: net })}`)
        const rows = res.results || []
        terminal.value = rows.find((r) => r.is_edge) || rows[0] || null
      }
    } catch {
      terminal.value = null
    }
  } catch (e) {
    ElMessage.error(e.message)
  }
}

function goTerminalFromDetail() {
  if (!data.value?.ip) return
  router.push({ path: '/terminal', query: { q: data.value.ip.ip_address, network: data.value.ip.network_name } })
}
function goDiagnoseFromDetail() {
  if (!data.value?.ip) return
  router.push({ path: '/diagnose', query: { q: data.value.ip.ip_address, network: data.value.ip.network_name } })
}
function goPortsFromDetail() {
  if (!terminal.value?.switch_ip) return
  router.push({ path: '/ports', query: { network: data.value.ip.network_name, device: terminal.value.switch_ip, ...(terminal.value.interface ? { port: terminal.value.interface } : {}) } })
}
function goTopologyFromDetail() {
  if (!data.value?.ip) return
  router.push({ path: '/topology', query: { network: data.value.ip.network_name, focus: data.value.ip.ip_address } })
}

watch([() => props.modelValue, () => props.ipId], ([isVisible, id]) => {
  if (isVisible && id !== null && id !== undefined) loadDetail(id)
})

async function reloadIfShowing(id) {
  if (!props.modelValue) return
  if (data.value?.ip?.id === id) await loadDetail(id)
}
defineExpose({ reloadIfShowing })
</script>

<style scoped>
.detail-terminal {
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  background: #fbfcfe;
  padding: 8px 10px;
  margin-bottom: 8px;
  font-size: 12px;
}
.dt-line {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-bottom: 3px;
}
.detail-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.detail-ip {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 17px;
  font-weight: 600;
  color: #111827;
}
.detail-sub {
  font-size: 13px;
  font-weight: 600;
  color: #374151;
  margin-top: 4px;
}
.history-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.history-item {
  border: 1px solid #eef1f5;
  border-radius: 8px;
  padding: 8px 10px;
  background: #fbfcfe;
}
.history-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 4px;
  flex-wrap: wrap;
}
.history-detail {
  font-size: 12.5px;
  color: #374151;
  line-height: 1.6;
  word-break: break-all;
}
</style>
