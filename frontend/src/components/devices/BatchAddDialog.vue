<template>
  <el-dialog v-model="visible" title="批量添加设备（IP 列表 / 地址段）" width="660px">
    <div class="muted" style="margin-bottom: 8px">
      支持混合输入：单个 IP、逗号/换行分隔列表、末段范围 <span class="mono">192.168.1.3-6</span>、完整范围 <span class="mono">192.168.1.3-192.168.1.6</span>、CIDR 网段 <span class="mono">192.168.1.0/28</span> 或 <span class="mono">192.168.1.3/28</span>（按所在网段展开可用主机地址）。已存在的 IP 自动跳过。
    </div>
    <el-input
      v-model="form.ips_text"
      type="textarea"
      :rows="6"
      class="mono"
      placeholder="例如：&#10;192.168.1.1,192.168.1.4,192.168.1.200&#10;192.168.1.3-6&#10;192.168.10.0/29"
    />
    <el-form label-width="96px" style="margin-top: 12px">
      <el-form-item label="厂商">
        <el-select v-model="form.vendor" filterable allow-create default-first-option style="width: 100%">
          <el-option v-for="v in vendorOptions" :key="v.value" :label="v.label" :value="v.value" />
        </el-select>
      </el-form-item>
      <el-form-item label="设备角色">
        <el-select v-model="form.device_type" style="width: 100%">
          <el-option v-for="(label, key) in roleLabels" :key="key" :label="label" :value="key" />
        </el-select>
      </el-form-item>
      <el-form-item label="登录凭证">
        <el-select v-model="form.credential_id" placeholder="使用 default 凭证" clearable style="width: 100%">
          <el-option v-for="c in credentials" :key="c.id" :label="`${c.name} (${c.protocol})`" :value="c.id" />
        </el-select>
      </el-form-item>
      <el-form-item label="所属网络">
        <el-select v-model="form.network_ids" multiple placeholder="可多选，之后按网络采集" style="width: 100%">
          <el-option v-for="n in networks" :key="n.id" :label="n.name" :value="n.id" />
        </el-select>
      </el-form-item>
      <el-form-item label="描述"><el-input v-model="form.description" placeholder="可选，批量写入所有新设备" /></el-form-item>
    </el-form>
    <div v-if="result" class="batch-result">
      <div>
        解析到 {{ result.ips.length }} 个 IP：新增 <b>{{ result.created }}</b> 台，已存在跳过 <b>{{ result.existing.length }}</b> 个<span v-if="result.errors.length">，无效 <b>{{ result.errors.length }}</b> 项</span>
      </div>
      <div v-if="result.errors.length" class="muted" style="margin-top: 4px">
        无效项：<span v-for="(e, i) in result.errors.slice(0, 8)" :key="i" style="margin-right: 8px"><span class="mono">{{ e.token }}</span>（{{ e.reason }}）</span>
        <span v-if="result.errors.length > 8">…</span>
      </div>
    </div>
    <template #footer>
      <el-button @click="visible = false">关闭</el-button>
      <el-button type="primary" :loading="saving" @click="submitBatchAdd">开始添加</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { post, ROLE_LABELS } from '../../api'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  networks: { type: Array, default: () => [] },
  credentials: { type: Array, default: () => [] },
  vendorOptions: { type: Array, default: () => [] },
  defaultNetworkId: { type: [Number, String], default: '' },
})
const emit = defineEmits(['update:modelValue', 'saved'])

const visible = computed({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v),
})

const roleLabels = ROLE_LABELS
const saving = ref(false)
const result = ref(null)
const form = reactive({
  ips_text: '', vendor: 'huawei', device_type: 'access',
  credential_id: null, network_ids: [], description: '',
})

function open() {
  Object.assign(form, {
    ips_text: '', vendor: 'huawei', device_type: 'access',
    credential_id: null, description: '',
    network_ids: props.defaultNetworkId
      ? [props.defaultNetworkId]
      : (props.networks[0] ? [props.networks[0].id] : []),
  })
  saving.value = false
  result.value = null
}

async function submitBatchAdd() {
  if (!form.ips_text.trim()) return ElMessage.warning('请输入 IP 地址或地址段')
  saving.value = true
  result.value = null
  try {
    const res = await post('/api/devices/batch-add', {
      ips_text: form.ips_text,
      vendor: form.vendor || 'huawei',
      device_type: form.device_type || 'access',
      credential_id: form.credential_id || null,
      network_ids: form.network_ids,
      description: form.description,
    })
    result.value = res
    ElMessage.success(`批量添加完成：新增 ${res.created} 台，跳过已存在 ${res.existing.length} 个`)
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
    if (v) open()
  },
)
</script>

<style scoped>
.batch-result { margin-top: 10px; padding: 8px 10px; border-radius: 6px; background: #f0fdf4; border: 1px solid #bbf7d0; font-size: 13px; }
</style>
