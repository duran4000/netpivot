<template>
  <el-dialog v-model="visible" :title="form.id ? '编辑网络' : '新建网络'" width="460px">
    <el-form label-width="90px">
      <el-form-item label="网络名称"><el-input v-model="form.name" placeholder="例如 OA" /></el-form-item>
      <el-form-item label="描述"><el-input v-model="form.description" type="textarea" :rows="2" /></el-form-item>
      <el-form-item label="根设备">
        <el-select v-model="form.root_ip" filterable clearable :disabled="!form.id"
          placeholder="可不设置，留空则按设备角色自动分层" style="width: 100%">
          <el-option v-for="d in deviceOptions" :key="d.ip"
            :label="`${d.alias || d.name || d.ip} (${d.ip})`" :value="d.ip" />
        </el-select>
        <div class="muted" style="font-size: 12px; line-height: 1.5; margin-top: 4px">
          网络拓扑以该设备为根进行分层布局，终端追踪也以它为参照展示接入路径；请先保存网络并添加设备后再设置。
        </div>
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="saveNetwork">保存</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { get, post, put, qs } from '../../api'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  row: { type: Object, default: null },
})
const emit = defineEmits(['update:modelValue', 'saved'])

const visible = computed({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v),
})

const saving = ref(false)
const form = ref({})
const deviceOptions = ref([])

async function open() {
  form.value = props.row ? { ...props.row, root_ip: props.row.root_ip || '' } : { name: '', description: '', root_ip: '' }
  deviceOptions.value = []
  if (props.row?.id) {
    try {
      const list = await get(`/api/devices${qs({ network_id: props.row.id })}`)
      deviceOptions.value = (list || []).filter((d) => d.ip && !d.parent_ip)
    } catch {
      deviceOptions.value = []
    }
  }
}

async function saveNetwork() {
  if (!String(form.value.name || '').trim()) {
    ElMessage.warning('请输入网络名称')
    return
  }
  saving.value = true
  try {
    if (form.value.id) await put(`/api/networks/${form.value.id}`, form.value)
    else await post('/api/networks', form.value)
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
