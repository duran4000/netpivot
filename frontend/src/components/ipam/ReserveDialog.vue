<template>
  <el-dialog v-model="visible" title="保留 IP" width="500px">
    <el-form label-width="90px">
      <el-form-item label="IP 地址"><el-input :model-value="form.ip_address" disabled class="mono" /></el-form-item>
      <el-form-item label="保留给"><el-input v-model="form.owner" placeholder="使用人 / 保留对象（可空）" /></el-form-item>
      <el-form-item label="单位"><el-input v-model="form.org" /></el-form-item>
      <el-form-item label="用途"><el-input v-model="form.purpose" placeholder="例如 扩容预留 / 打印机固定地址" /></el-form-item>
      <el-form-item label="到期时间">
        <el-date-picker v-model="form.expires_at" type="datetime" value-format="YYYY-MM-DD HH:mm:ss"
                        placeholder="可选，到期后提示回收" style="width: 100%" clearable />
      </el-form-item>
      <el-form-item label="备注"><el-input v-model="form.note" type="textarea" :rows="2" /></el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="saveReserve">确认保留</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { post } from '../../api'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  initial: { type: Object, default: () => ({}) },
})
const emit = defineEmits(['update:modelValue', 'saved'])

const visible = computed({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v),
})
const form = ref({ network_name: '', ip_address: '', owner: '', org: '', purpose: '', note: '', expires_at: '' })
const saving = ref(false)

watch(() => props.modelValue, (v) => {
  if (!v) return
  form.value = { ...(props.initial || {}) }
})

async function saveReserve() {
  saving.value = true
  try {
    await post('/api/ipam/ips/reserve', form.value)
    ElMessage.success('已保留')
    visible.value = false
    emit('saved')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    saving.value = false
  }
}
</script>
