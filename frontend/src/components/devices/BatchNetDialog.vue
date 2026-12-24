<template>
  <el-dialog v-model="visible" title="批量设置所属网络" width="500px">
    <div class="muted" style="margin-bottom: 10px">已选择 {{ selectedDevices.length }} 台设备。可用于给“所属网络为空”的设备补齐网络归属。</div>
    <el-form label-width="96px">
      <el-form-item label="网络">
        <el-select v-model="form.network_ids" multiple placeholder="选择网络（可多选）" style="width: 100%">
          <el-option v-for="n in networks" :key="n.id" :label="n.name" :value="n.id" />
        </el-select>
      </el-form-item>
      <el-form-item label="方式">
        <el-radio-group v-model="form.mode">
          <el-radio value="set">仅保留所选网络（替换原归属，默认）</el-radio>
          <el-radio value="add">加入所选网络（保留原有归属）</el-radio>
        </el-radio-group>
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="submitBatchNet">应用</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { post } from '../../api'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  networks: { type: Array, default: () => [] },
  selectedDevices: { type: Array, default: () => [] },
  defaultNetworkId: { type: [Number, String], default: '' },
})
const emit = defineEmits(['update:modelValue', 'saved'])

const visible = computed({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v),
})

const saving = ref(false)
const form = reactive({ network_ids: [], mode: 'set' })

function open() {
  Object.assign(form, {
    mode: 'set',
    network_ids: props.defaultNetworkId ? [props.defaultNetworkId] : [],
  })
  saving.value = false
}

async function submitBatchNet() {
  if (!form.network_ids.length) return ElMessage.warning('请至少选择一个网络')
  saving.value = true
  try {
    await post('/api/devices/batch', {
      action: 'network',
      ids: props.selectedDevices.map((d) => d.id),
      network_ids: form.network_ids,
      mode: form.mode,
    })
    ElMessage.success(`已为 ${props.selectedDevices.length} 台设备更新所属网络`)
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
