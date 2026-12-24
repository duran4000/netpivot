<template>
  <el-dialog v-model="visible" :title="form.id ? '编辑 IP-使用者对应' : '新增 IP-使用者对应'" width="520px">
    <el-form label-width="90px">
      <el-form-item label="网络">
        <el-select v-model="form.network_name" placeholder="留空表示不限网络（全局）" clearable filterable allow-create style="width: 100%">
          <el-option v-for="n in networks" :key="n" :label="n" :value="n" />
        </el-select>
      </el-form-item>
      <el-form-item label="IP 地址"><el-input v-model="form.ip_address" class="mono" placeholder="例如 192.168.1.10" /></el-form-item>
      <el-form-item label="MAC 地址"><el-input v-model="form.mac_address" class="mono" placeholder="例如 00e0-fc09-bcf9（可空）" /></el-form-item>
      <el-form-item label="使用人"><el-input v-model="form.owner" placeholder="使用人姓名" /></el-form-item>
      <el-form-item label="单位"><el-input v-model="form.org" placeholder="使用人单位 / 部门" /></el-form-item>
      <el-form-item label="联系电话"><el-input v-model="form.phone" /></el-form-item>
      <el-form-item label="备注"><el-input v-model="form.note" type="textarea" :rows="2" /></el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="saveMapping">保存</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { post, put } from '../../api'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  networks: { type: Array, default: () => [] },
  initial: { type: Object, default: () => ({}) },
})
const emit = defineEmits(['update:modelValue', 'saved'])

const visible = computed({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v),
})
const form = ref({})
const saving = ref(false)

watch(() => props.modelValue, (v) => {
  if (!v) return
  form.value = { ...(props.initial || {}) }
})

async function saveMapping() {
  const f = form.value
  if (!String(f.ip_address || '').trim()) {
    ElMessage.warning('请填写 IP 地址')
    return
  }
  saving.value = true
  try {
    if (f.id) await put(`/api/ipam/user-mappings/${f.id}`, f)
    else await post('/api/ipam/user-mappings', f)
    ElMessage.success('已保存')
    visible.value = false
    emit('saved')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    saving.value = false
  }
}
</script>
