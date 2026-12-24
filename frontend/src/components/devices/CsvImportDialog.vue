<template>
  <el-dialog v-model="visible" title="导入设备 CSV" width="640px">
    <div class="muted" style="margin-bottom: 8px">
      表头支持：<span class="mono">device_uid,ip,name,alias,vendor,device_type,description,network,is_locked,parent_ip</span>（ip 必填，其余可选；alias 为设备别名/友好中文名称；parent_ip 填写所属主设备的 IP 后，该 IP 作为附属 IP 挂到该主设备；优先按 device_uid、其次按 IP 匹配已有设备，因此 IP 或名称变化仍更新同一设备；network 不存在时自动创建并关联）。
    </div>
    <div class="toolbar-row" style="margin-bottom: 8px">
      <input type="file" accept=".csv,text/csv" @change="onCsvFile" />
      <span class="muted">或直接粘贴 CSV 内容到下方</span>
    </div>
    <el-input v-model="text" type="textarea" :rows="10" class="mono" placeholder="ip,name,alias,vendor,device_type,description,network&#10;10.0.0.1,SW-1,一楼接入交换机,huawei,access,接入交换机,OA" />
    <div v-if="result" class="muted" style="margin-top: 8px">
      导入完成：新增 {{ result.created }}，更新 {{ result.updated }}，关联网络 {{ result.linked }}，新建网络 {{ result.networks_created }}<span v-if="result.errors?.length">，错误 {{ result.errors.length }} 行（如第 {{ result.errors[0].line }} 行：{{ result.errors[0].error }}）</span>
    </div>
    <template #footer>
      <el-button @click="visible = false">关闭</el-button>
      <el-button type="primary" :loading="saving" @click="submitCsv">开始导入</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { post, readTextFileAuto } from '../../api'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  network: { type: String, default: '' },
})
const emit = defineEmits(['update:modelValue', 'saved'])

const visible = computed({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v),
})

const saving = ref(false)
const text = ref('')
const result = ref(null)

async function onCsvFile(ev) {
  const file = ev.target.files?.[0]
  if (!file) return
  try {
    text.value = await readTextFileAuto(file)
  } catch (e) {
    ElMessage.error(`读取文件失败：${e.message || e}`)
  }
  ev.target.value = ''
}

async function submitCsv() {
  if (!text.value.trim()) return ElMessage.warning('请选择文件或粘贴 CSV 内容')
  saving.value = true
  result.value = null
  try {
    const res = await post('/api/assets/devices/import', { csv: text.value, network: props.network })
    result.value = res
    ElMessage.success(`导入完成：新增 ${res.created}，更新 ${res.updated}`)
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
      text.value = ''
      result.value = null
    }
  },
)
</script>
