<template>
  <el-dialog v-model="visible" title="批量设置厂商" width="460px">
    <div class="muted" style="margin-bottom: 10px">
      已选择 {{ selectedDevices.length }} 台设备。厂商会影响采集/命令执行时采用的设备驱动与命令模板（例如华为 Telnet 使用 huawei_telnet）。
    </div>
    <el-select v-model="vendor" filterable allow-create default-first-option placeholder="选择或输入厂商" style="width: 100%">
      <el-option v-for="v in vendorOptions" :key="v.value" :label="v.label" :value="v.value" />
    </el-select>
    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="submitBatchVendor">应用</el-button>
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
  vendorOptions: { type: Array, default: () => [] },
})
const emit = defineEmits(['update:modelValue', 'saved'])

const visible = computed({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v),
})

const saving = ref(false)
const vendor = ref('huawei')

async function submitBatchVendor() {
  const val = String(vendor.value || '').trim()
  if (!val) return ElMessage.warning('请选择或填写厂商')
  saving.value = true
  try {
    await post('/api/devices/batch', {
      action: 'vendor',
      ids: props.selectedDevices.map((d) => d.id),
      value: val,
    })
    ElMessage.success(`已为 ${props.selectedDevices.length} 台设备更新厂商`)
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
      vendor.value = 'huawei'
    }
  },
)
</script>
