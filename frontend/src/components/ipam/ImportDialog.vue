<template>
  <el-dialog v-model="visible" title="导入 IP 台账（CSV）" width="620px">
    <el-form label-width="90px">
      <el-form-item label="目标网段">
        <el-select v-model="subnetId" placeholder="选择网段" style="width: 100%">
          <el-option v-for="s in subnets" :key="s.id" :label="`${s.network_name} / ${s.name || s.cidr}（${s.cidr}）`" :value="s.id" />
        </el-select>
      </el-form-item>
      <el-form-item label="选择文件">
        <input type="file" accept=".csv,.tsv,.txt,text/csv,text/tab-separated-values" @change="onImportFile" />
      </el-form-item>
      <el-form-item label="CSV 内容">
        <el-input v-model="csv" type="textarea" :rows="9" class="mono"
                  placeholder="IP地址,MAC地址,设备名称,使用人,所属部门,联系电话&#10;10.0.0.10,00-e0-fc-00-00-10,host-a,张三,信息部,13800000000" />
        <div class="hint">
          自动识别表头（支持中英文列名与任意列顺序，如 IP地址 / MAC地址 / 设备名称 / 使用人 / 所属部门 / 联系电话，多余列自动忽略）与分隔符（逗号或 Excel 制表符），无需表头时按固定顺序 ip,mac,hostname,owner,org,purpose,note。导入数据作为「参考登记」，不会直接视为已分配/占用（是否占用以设备快照观测为准）；重复导入不会重复新增，已存在的 IP 会更新非空字段并计入「更新」；不在已配置网段内的 IP 仍会导入并作为提醒（不归属网段）；MAC 地址格式不正确会自动置空并继续导入；已被保留的 IP 会跳过并提醒。导入的使用人信息会同步到「IP-使用者对应」表。
        </div>
        <div class="hint">
          仅需导入 IP-使用者对应关系（无需选择网段、不影响 IP 分配状态）？
          <el-button link type="primary" size="small" @click="switchToMappingImport">前往「IP-使用者对应」导入</el-button>
        </div>
      </el-form-item>
    </el-form>
    <el-alert v-if="result" :type="result.failed ? 'warning' : 'success'" :closable="false" show-icon
      :title="importSummaryText(result)"
      :description="(result.errors || []).slice(0, 5).join('；')" style="margin-bottom: 8px" />
    <el-alert v-if="result?.warnings?.length" type="info" :closable="false" show-icon
      :title="`提醒 ${result.warning_count} 条（不影响导入）`"
      :description="result.warnings.slice(0, 5).join('；')" style="margin-bottom: 8px" />
    <template #footer>
      <el-button @click="visible = false">关闭</el-button>
      <el-button type="primary" :loading="saving" @click="doImport">开始导入</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { post, readTextFileAuto } from '../../api'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  subnets: { type: Array, default: () => [] },
  defaultSubnetId: { type: [Number, String], default: null },
})
const emit = defineEmits(['update:modelValue', 'saved', 'switch-mapping'])

const visible = computed({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v),
})
const subnetId = ref(null)
const csv = ref('')
const result = ref(null)
const saving = ref(false)

watch(() => props.modelValue, (v) => {
  if (!v) return
  subnetId.value = props.defaultSubnetId
  csv.value = ''
  result.value = null
})

function importSummaryText(r) {
  if (!r) return ''
  const parts = [`新增 ${r.imported ?? 0} 条`, `更新 ${r.updated ?? 0} 条`]
  if (r.skipped) parts.push(`跳过 ${r.skipped} 条`)
  parts.push(`失败 ${r.failed ?? 0} 条`)
  if (r.warning_count) parts.push(`提醒 ${r.warning_count} 条`)
  return `导入完成：${parts.join('，')}`
}

function switchToMappingImport() {
  emit('switch-mapping', csv.value)
}

async function onImportFile(ev) {
  const file = ev.target.files?.[0]
  if (!file) return
  try {
    csv.value = await readTextFileAuto(file)
  } catch (e) {
    ElMessage.error(`读取文件失败：${e.message || e}`)
  }
  ev.target.value = ''
}
async function doImport() {
  if (!subnetId.value) {
    ElMessage.warning('请选择目标网段')
    return
  }
  if (!csv.value.trim()) {
    ElMessage.warning('请粘贴 CSV 内容或选择文件')
    return
  }
  saving.value = true
  try {
    result.value = await post('/api/ipam/ips/import', { subnet_id: subnetId.value, csv: csv.value })
    emit('saved')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    saving.value = false
  }
}
</script>
