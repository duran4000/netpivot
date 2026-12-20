<template>
  <el-dialog
    :model-value="modelValue"
    title="补充链路（跨传输电路）"
    width="920px"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <el-alert type="info" :closable="false" show-icon style="margin-bottom: 12px">
      <template #title>
        用于登记 LLDP 无法自动发现的跨传输设备逻辑直连（例如 A — 传输 C/D — B，A、B 邻居表只能看到 C、D）：
        选择 A、B 两端实际接入端口并保存后，拓扑图会生成一条“经传输”虚线链路，并参与路径高亮与终端追踪。
      </template>
    </el-alert>

    <el-form label-width="78px" size="small">
      <div class="ml-row">
        <el-form-item label="A 端设备">
          <el-select v-model="form.a_ip" filterable placeholder="选择设备" style="width: 100%" @change="form.a_port = ''">
            <el-option v-for="d in devices" :key="d.ip" :label="`${d.hostname} · ${d.ip}`" :value="d.ip" />
          </el-select>
        </el-form-item>
        <el-form-item label="A 端端口">
          <el-select v-model="form.a_port" filterable placeholder="选择物理端口" style="width: 100%" :disabled="!form.a_ip">
            <el-option v-for="p in portsOf(form.a_ip)" :key="p.name" :label="portLabel(p)" :value="p.name">
              <div class="ml-opt">
                <span class="mono">{{ shortPort(p.name) }}</span>
                <el-tag v-if="p.neighbor && !p.neighbor.managed" size="small" type="warning" effect="plain">对端未纳管 {{ p.neighbor.device }}</el-tag>
                <el-tag v-else-if="p.neighbor" size="small" type="success" effect="plain">对端 {{ p.neighbor.device }}</el-tag>
                <span class="muted ml-opt-desc">{{ p.description }}</span>
              </div>
            </el-option>
          </el-select>
        </el-form-item>
      </div>
      <div class="ml-row">
        <el-form-item label="B 端设备">
          <el-select v-model="form.b_ip" filterable placeholder="选择设备" style="width: 100%" @change="form.b_port = ''">
            <el-option v-for="d in devices" :key="d.ip" :label="`${d.hostname} · ${d.ip}`" :value="d.ip" />
          </el-select>
        </el-form-item>
        <el-form-item label="B 端端口">
          <el-select v-model="form.b_port" filterable placeholder="选择物理端口" style="width: 100%" :disabled="!form.b_ip">
            <el-option v-for="p in portsOf(form.b_ip)" :key="p.name" :label="portLabel(p)" :value="p.name">
              <div class="ml-opt">
                <span class="mono">{{ shortPort(p.name) }}</span>
                <el-tag v-if="p.neighbor && !p.neighbor.managed" size="small" type="warning" effect="plain">对端未纳管 {{ p.neighbor.device }}</el-tag>
                <el-tag v-else-if="p.neighbor" size="small" type="success" effect="plain">对端 {{ p.neighbor.device }}</el-tag>
                <span class="muted ml-opt-desc">{{ p.description }}</span>
              </div>
            </el-option>
          </el-select>
        </el-form-item>
      </div>
      <div class="ml-row">
        <el-form-item label="链路标签">
          <el-input v-model="form.label" placeholder="如：4L 楼传输电路" maxlength="120" />
        </el-form-item>
        <el-form-item label="电路编号">
          <el-input v-model="form.circuit_no" placeholder="如：OTN-2026-001" maxlength="120" />
        </el-form-item>
      </div>
      <div class="ml-row">
        <el-form-item label="传输说明">
          <el-input v-model="form.transport_desc" placeholder="如：经传输设备 C(GE0/1) → D(GE0/2)" maxlength="200" />
        </el-form-item>
        <el-form-item label="带宽">
          <el-input v-model="form.bandwidth" placeholder="如：1G / 10G" maxlength="60" />
        </el-form-item>
      </div>
      <el-form-item label="备注">
        <el-input v-model="form.remark" type="textarea" :rows="2" maxlength="500" placeholder="可选：传输运营商、维护联系人等" />
      </el-form-item>
      <div class="ml-actions">
        <el-button type="primary" :loading="saving" :disabled="!form.a_ip || !form.a_port || !form.b_ip || !form.b_port" @click="submit">
          保存补充链路
        </el-button>
        <el-button @click="resetForm">清空</el-button>
        <span class="muted ml-hint">提示：端口下拉中已优先排列“对端未纳管”的端口（通常是连接传输设备的端口）</span>
      </div>
    </el-form>

    <div class="ml-list-head">
      <span>已登记的补充链路（{{ links.length }}）</span>
      <el-button size="small" text :loading="loading" @click="loadAll">刷新</el-button>
    </div>
    <el-table :data="links" size="small" v-loading="loading" max-height="250">
      <el-table-column label="A 端" min-width="190">
        <template #default="{ row }">
          {{ row.a_device_name }}
          <div class="muted mono">{{ row.a_device_ip }} · {{ shortPort(row.a_port) }}</div>
        </template>
      </el-table-column>
      <el-table-column label="B 端" min-width="190">
        <template #default="{ row }">
          {{ row.b_device_name }}
          <div class="muted mono">{{ row.b_device_ip }} · {{ shortPort(row.b_port) }}</div>
        </template>
      </el-table-column>
      <el-table-column label="标签 / 电路" min-width="150">
        <template #default="{ row }">
          <el-tag size="small" :type="row.link_type === 'manual' ? 'primary' : 'warning'" effect="plain">
            {{ row.link_type === 'manual' ? '手工' : '经传输' }} · {{ row.label || '-' }}
          </el-tag>
          <div class="muted">{{ row.circuit_no || '-' }}<template v-if="row.bandwidth"> · {{ row.bandwidth }}</template></div>
        </template>
      </el-table-column>
      <el-table-column label="传输说明 / 备注" min-width="190" show-overflow-tooltip>
        <template #default="{ row }">
          {{ row.transport_desc || '-' }}
          <div class="muted">{{ row.remark || (row.created_by + ' ' + (row.created_at || '')) }}</div>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="72" fixed="right">
        <template #default="{ row }">
          <el-button link type="danger" size="small" @click="remove(row)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>
  </el-dialog>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { get, post, del, shortPort } from '../api'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  network: { type: String, default: '' },
})
const emit = defineEmits(['update:modelValue', 'changed'])

const loading = ref(false)
const saving = ref(false)
const devices = ref([])
const links = ref([])
const form = reactive({
  a_ip: '', a_port: '', b_ip: '', b_port: '',
  label: '', circuit_no: '', transport_desc: '', bandwidth: '', remark: '',
})

const deviceMap = computed(() => Object.fromEntries(devices.value.map((d) => [d.ip, d])))

function portsOf(ip) {
  return deviceMap.value[ip]?.ports || []
}
function portLabel(p) {
  const nb = p.neighbor ? ` · 对端 ${p.neighbor.device}${p.neighbor.interface ? ' ' + p.neighbor.interface : ''}${p.neighbor.managed ? '' : '（未纳管）'}` : ''
  return `${shortPort(p.name)}${nb}`
}
function resetForm() {
  Object.assign(form, {
    a_ip: '', a_port: '', b_ip: '', b_port: '',
    label: '', circuit_no: '', transport_desc: '', bandwidth: '', remark: '',
  })
}

async function loadAll() {
  if (!props.network) return
  loading.value = true
  try {
    const net = encodeURIComponent(props.network)
    const [c, l] = await Promise.all([
      get(`/api/topology/${net}/manual-link-candidates`),
      get(`/api/topology/${net}/manual-links`),
    ])
    devices.value = c.devices || []
    links.value = l.items || []
  } catch (e) {
    ElMessage.error(e.message || String(e))
  } finally {
    loading.value = false
  }
}

async function submit() {
  if (!props.network) return
  saving.value = true
  try {
    await post(`/api/topology/${encodeURIComponent(props.network)}/manual-links`, {
      a_device_ip: form.a_ip,
      a_port: form.a_port,
      b_device_ip: form.b_ip,
      b_port: form.b_port,
      label: form.label,
      circuit_no: form.circuit_no,
      transport_desc: form.transport_desc,
      bandwidth: form.bandwidth,
      remark: form.remark,
    })
    ElMessage.success('补充链路已保存，拓扑已更新')
    resetForm()
    await loadAll()
    emit('changed')
  } catch (e) {
    ElMessage.error(e.message || String(e))
  } finally {
    saving.value = false
  }
}

async function remove(row) {
  try {
    await ElMessageBox.confirm(
      `确定删除补充链路 ${row.a_device_name}(${row.a_port}) ⇄ ${row.b_device_name}(${row.b_port}) 吗？`,
      '删除补充链路',
      { type: 'warning' },
    )
  } catch {
    return
  }
  try {
    await del(`/api/topology/${encodeURIComponent(props.network)}/manual-links/${row.id}`)
    ElMessage.success('已删除补充链路')
    await loadAll()
    emit('changed')
  } catch (e) {
    ElMessage.error(e.message || String(e))
  }
}

watch(
  () => props.modelValue,
  (v) => {
    if (v) {
      resetForm()
      loadAll()
    }
  },
)
watch(
  () => props.network,
  () => {
    if (props.modelValue) loadAll()
  },
)
</script>

<style scoped>
.ml-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}
.ml-opt {
  display: flex;
  align-items: center;
  gap: 6px;
  max-width: 520px;
}
.ml-opt-desc {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.ml-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0 0 8px 78px;
  flex-wrap: wrap;
}
.ml-hint {
  font-size: 11.5px;
}
.ml-list-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin: 10px 0 6px;
  font-size: 13px;
  font-weight: 600;
  color: #334155;
  border-top: 1px dashed #e2e8f0;
  padding-top: 10px;
}
html.dark .ml-list-head {
  color: #e2e8f0;
  border-top-color: #1f2937;
}
</style>
