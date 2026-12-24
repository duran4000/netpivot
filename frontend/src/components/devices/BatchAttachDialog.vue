<template>
  <el-dialog v-model="visible" title="标记为设备附属 IP" width="520px">
    <div class="muted" style="margin-bottom: 10px; line-height: 1.6">
      已选择 {{ selectedDevices.length }} 台设备（{{ selectedDevices.map((d) => d.ip).join('、') }}）。<br />
      标记为附属 IP 后：这些 IP 归属于所选的主设备，不再参与采集与快照分析，不在网络拓扑图中单独成节点，而是在该主设备节点上显示（主 IP 后面附带附属 IP）。
    </div>
    <el-form label-width="96px">
      <el-form-item label="所属主设备">
        <el-select v-model="parentIp" filterable allow-create default-first-option
          placeholder="选择或输入主设备的 IP" style="width: 100%">
          <el-option v-for="d in parentOptions" :key="d.ip" :label="`${d.alias || d.name || d.ip} (${d.ip})`" :value="d.ip" />
        </el-select>
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button plain type="warning" :loading="saving" @click="clearAttach">取消附属标记</el-button>
      <el-button type="primary" :loading="saving" @click="submitBatchAttach">设为附属 IP</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { post } from '../../api'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  selectedDevices: { type: Array, default: () => [] },
  devices: { type: Array, default: () => [] },
})
const emit = defineEmits(['update:modelValue', 'saved'])

const visible = computed({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v),
})

const saving = ref(false)
const parentIp = ref('')

const parentOptions = computed(() => {
  const ids = new Set(props.selectedDevices.map((d) => d.id))
  return props.devices.filter((d) => d.id && !d.parent_ip && !ids.has(d.id))
})

async function submitBatchAttach() {
  const parent = String(parentIp.value || '').trim()
  if (!parent) return ElMessage.warning('请选择或输入主 IP')
  saving.value = true
  try {
    await post('/api/devices/batch', {
      action: 'attach',
      ids: props.selectedDevices.map((d) => d.id),
      value: parent,
    })
    ElMessage.success(`已将 ${props.selectedDevices.length} 台设备标记为 ${parent} 的附属 IP`)
    visible.value = false
    emit('saved')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    saving.value = false
  }
}

async function clearAttach() {
  saving.value = true
  try {
    await post('/api/devices/batch', {
      action: 'detach',
      ids: props.selectedDevices.map((d) => d.id),
    })
    ElMessage.success(`已取消 ${props.selectedDevices.length} 台设备的附属 IP 标记`)
    visible.value = false
    emit('saved')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    saving.value = false
  }
}

watch(
  () => props.modelValue,
  (v) => {
    if (v) {
      saving.value = false
      parentIp.value = ''
    }
  },
)
</script>
