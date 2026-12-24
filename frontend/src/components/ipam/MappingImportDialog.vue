<template>
  <el-dialog v-model="visible" title="导入 IP-使用者对应关系（CSV）" width="680px">
    <div class="muted" style="margin-bottom: 8px">
      自动识别表头与分隔符（逗号 / Excel 制表符）：表头支持中英文 <span class="mono">IP、MAC、使用人、所属部门/单位、联系电话、网络、备注</span>（如 IP地址 / MAC地址 / 设备名称 / 使用人 / 所属部门 等任意列顺序均可识别，未知列如「是否开机」自动忽略；也支持无表头固定列顺序 <span class="mono">ip,mac,owner,org,phone,network,note</span>）。重复导入同一文件不会重复新增：同一网络下同一 IP 再次导入会更新非空字段（计入「更新」），并同步到 IP 台账中的使用人信息。选择文件时自动识别 UTF-8 / GBK（Excel 默认 ANSI 编码）避免乱码。
    </div>
    <el-form label-width="90px">
      <el-form-item label="默认网络">
        <el-select v-model="network" placeholder="留空表示不限网络（全局对应）" clearable filterable allow-create style="width: 100%">
          <el-option v-for="n in networks" :key="n" :label="n" :value="n" />
        </el-select>
        <div class="hint">CSV 中「网络」列优先；未填写时使用此处所选网络，留空则为全局对应关系（适用于任意网络）。</div>
      </el-form-item>
      <el-form-item label="选择文件">
        <input type="file" accept=".csv,.tsv,.txt,text/csv,text/tab-separated-values" @change="onMappingImportFile" />
      </el-form-item>
      <el-form-item label="CSV 内容">
        <el-input v-model="csv" type="textarea" :rows="9" class="mono"
                  placeholder="是否开机&#9;IP地址&#9;MAC地址&#9;设备名称&#9;使用人&#9;所属部门&#9;联系电话&#10;开机&#9;192.168.1.10&#9;00e0-fc09-bcf9&#9;PC-A&#9;张三&#9;信息部&#9;13800000000" />
        <div class="hint">支持直接粘贴 Excel 表格（制表符分隔）或 CSV（逗号分隔）；「是否开机」「设备名称」等无关列会自动忽略。</div>
      </el-form-item>
    </el-form>
    <el-alert v-if="result" :type="result.failed ? 'warning' : 'success'" :closable="false" show-icon
      :title="`导入完成：共 ${result.total} 行，新增 ${result.created}，更新 ${result.updated}，失败 ${result.failed}${result.warning_count ? `，提醒 ${result.warning_count} 条` : ''}`"
      :description="(result.errors || []).slice(0, 5).join('；')" style="margin-bottom: 8px" />
    <el-alert v-if="result?.warnings?.length" type="info" :closable="false" show-icon
      :title="`提醒 ${result.warning_count} 条（不影响导入）`"
      :description="result.warnings.slice(0, 5).join('；')" style="margin-bottom: 8px" />
    <template #footer>
      <el-button @click="visible = false">关闭</el-button>
      <el-button type="primary" :loading="saving" @click="doMappingImport">开始导入</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { post, readTextFileAuto } from '../../api'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  networks: { type: Array, default: () => [] },
  initialNetwork: { type: String, default: '' },
  initialCsv: { type: String, default: '' },
})
const emit = defineEmits(['update:modelValue', 'saved'])

const visible = computed({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v),
})
const network = ref('')
const csv = ref('')
const result = ref(null)
const saving = ref(false)

watch(() => props.modelValue, (v) => {
  if (!v) return
  network.value = props.initialNetwork || ''
  csv.value = props.initialCsv || ''
  result.value = null
})

async function onMappingImportFile(ev) {
  const file = ev.target.files?.[0]
  if (!file) return
  try {
    csv.value = await readTextFileAuto(file)
  } catch (e) {
    ElMessage.error(`读取文件失败：${e.message || e}`)
  }
  ev.target.value = ''
}
async function doMappingImport() {
  if (!csv.value.trim()) {
    ElMessage.warning('请粘贴 CSV 内容或选择文件')
    return
  }
  saving.value = true
  try {
    result.value = await post('/api/ipam/user-mappings/import', {
      csv: csv.value, network: network.value || undefined,
    })
    const r = result.value
    ElMessage.success(`导入完成：新增 ${r.created}，更新 ${r.updated}，失败 ${r.failed}`)
    emit('saved')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    saving.value = false
  }
}
</script>
