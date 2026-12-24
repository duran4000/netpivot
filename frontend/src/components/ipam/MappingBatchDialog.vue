<template>
  <el-dialog v-model="visible" title="批量修改所属单位" width="460px">
    <div class="muted" style="margin-bottom: 10px">
      已选择 {{ count }} 条对应关系，将统一修改其「所属单位 / 部门」，并同步更新 IP 台账中的单位信息。
    </div>
    <el-form label-width="90px">
      <el-form-item label="所属单位">
        <el-input v-model="org" placeholder="请输入单位 / 部门名称" maxlength="200" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="submitBatchMappingOrg">应用</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { post } from '../../api'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  count: { type: Number, default: 0 },
  payload: { type: Object, default: () => ({}) },
})
const emit = defineEmits(['update:modelValue', 'saved'])

const visible = computed({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v),
})
const org = ref('')
const saving = ref(false)

watch(() => props.modelValue, (v) => {
  if (!v) return
  org.value = ''
})

async function submitBatchMappingOrg() {
  if (!org.value.trim()) {
    ElMessage.warning('请输入所属单位 / 部门名称')
    return
  }
  saving.value = true
  try {
    const res = await post('/api/ipam/user-mappings/batch', {
      action: 'update',
      ...(props.payload || {}),
      fields: { org: org.value.trim() },
    })
    ElMessage.success(`已修改 ${res.affected ?? 0} 条对应关系的所属单位`)
    visible.value = false
    emit('saved')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    saving.value = false
  }
}
</script>
