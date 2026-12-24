<template>
  <el-dialog v-model="visible" title="批量设置登录凭证" width="460px">
    <div class="muted" style="margin-bottom: 10px">已选择 {{ selectedDevices.length }} 台设备。留空表示清除单独指定的凭证，回退使用 default 凭证。</div>
    <el-select v-model="credentialId" placeholder="使用 default 凭证" clearable style="width: 100%">
      <el-option v-for="c in credentials" :key="c.id" :label="`${c.name} (${c.protocol})`" :value="c.id" />
    </el-select>
    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="submitBatchCred">应用</el-button>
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
  credentials: { type: Array, default: () => [] },
})
const emit = defineEmits(['update:modelValue', 'saved'])

const visible = computed({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v),
})

const saving = ref(false)
const credentialId = ref(null)

async function submitBatchCred() {
  saving.value = true
  try {
    await post('/api/devices/batch', {
      action: 'credential',
      ids: props.selectedDevices.map((d) => d.id),
      value: credentialId.value || null,
    })
    ElMessage.success(`已为 ${props.selectedDevices.length} 台设备更新登录凭证`)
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
      credentialId.value = null
    }
  },
)
</script>
