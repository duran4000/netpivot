<template>
  <el-dialog v-model="visible" :title="form.id ? '编辑设备' : '新建设备'" width="560px">
    <el-form label-width="96px">
      <el-form-item v-if="form.id" label="设备标识">
        <el-input :model-value="form.device_uid" readonly class="mono" title="设备唯一标识（不可修改），点击可复制" @focus="copyUid(form.device_uid)" />
      </el-form-item>
      <el-form-item label="设备名称"><el-input v-model="form.name" placeholder="设备名称（留空使用 IP；采集解析后自动替换为 sysname）" /></el-form-item>
      <el-form-item label="设备别名"><el-input v-model="form.alias" maxlength="100" placeholder="友好的中文名称，例如 一楼机房核心交换机（可空；展示时优先使用）" /></el-form-item>
      <el-form-item label="IP 地址"><el-input v-model="form.ip" placeholder="192.168.1.1" /></el-form-item>
      <el-form-item label="所属主设备">
        <el-select v-model="form.parent_ip" clearable filterable allow-create default-first-option
          placeholder="独立设备请留空；指定后本 IP 作为附属 IP 挂到该主设备，不参与采集与分析" style="width: 100%">
          <el-option v-for="d in parentOptions" :key="d.ip" :label="`${d.alias || d.name || d.ip} (${d.ip})`" :value="d.ip" />
        </el-select>
      </el-form-item>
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
        <el-select v-model="form.network_ids" multiple placeholder="可多选" style="width: 100%">
          <el-option v-for="n in networks" :key="n.id" :label="n.name" :value="n.id" />
        </el-select>
      </el-form-item>
      <el-form-item label="跳过采集">
        <el-switch v-model="form.is_locked" active-text="锁定，不参与采集" />
      </el-form-item>
      <el-form-item label="IP-MAC 绑定">
        <el-switch v-model="form.arp_bind_enforce" active-text="作为 IP-MAC 绑定生效设备" />
        <div class="muted" style="font-size: 12px; line-height: 1.5; margin-top: 4px; width: 100%">
          开启后，解析该设备 ARP 表时会检查是否存在动态 ARP 表项（未静态绑定），存在则产生告警。
        </div>
      </el-form-item>
      <el-form-item label="描述"><el-input v-model="form.description" /></el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="saveDevice">保存</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { post, put, ROLE_LABELS } from '../../api'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  row: { type: Object, default: null },
  networks: { type: Array, default: () => [] },
  credentials: { type: Array, default: () => [] },
  devices: { type: Array, default: () => [] },
  vendorOptions: { type: Array, default: () => [] },
})
const emit = defineEmits(['update:modelValue', 'saved'])

const visible = computed({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v),
})

const roleLabels = ROLE_LABELS
const saving = ref(false)
const form = ref({})

const parentOptions = computed(() =>
  props.devices.filter((d) => d.id && !d.parent_ip && d.id !== form.value.id && d.ip !== form.value.ip),
)

function open() {
  if (props.row) {
    form.value = {
      ...props.row, parent_ip: props.row.parent_ip || '', is_locked: !!props.row.is_locked,
      arp_bind_enforce: !!props.row.arp_bind_enforce, network_ids: [...(props.row.network_ids || [])],
    }
  } else {
    form.value = {
      name: '', alias: '', ip: '', device_uid: '', vendor: 'huawei', device_type: 'access', credential_id: null,
      network_ids: props.networks[0] ? [props.networks[0].id] : [], is_locked: false, description: '', parent_ip: '',
      arp_bind_enforce: false,
    }
  }
}

async function copyUid(uid) {
  if (!uid) return
  try {
    await navigator.clipboard.writeText(uid)
    ElMessage.success(`已复制设备标识：${uid}`)
  } catch {
    ElMessage.info(`设备标识：${uid}`)
  }
}

async function saveDevice() {
  const f = form.value
  if (!String(f.ip || '').trim()) {
    ElMessage.warning('请填写设备 IP')
    return
  }
  // 所属主设备清空时 el-select 会给出 undefined，需显式转成空串，确保后端能收到“置空”而不是沿用旧值
  const payload = { ...f, parent_ip: String(f.parent_ip || '').trim() }
  saving.value = true
  try {
    if (f.id) await put(`/api/devices/${f.id}`, payload)
    else await post('/api/devices', payload)
    ElMessage.success('已保存')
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
    if (v) open()
  },
)
</script>
