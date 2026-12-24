<template>
  <el-dialog v-model="visible" :title="title" width="560px">
    <el-form label-width="96px">
      <el-form-item label="网络">
        <el-select v-model="form.network_name" placeholder="选择网络" filterable style="width: 100%" :disabled="locked">
          <el-option v-for="n in networks" :key="n" :label="n" :value="n" />
        </el-select>
      </el-form-item>
      <el-form-item label="IP 地址">
        <el-input v-model="form.ip_address" class="mono" placeholder="例如 192.168.1.100" :disabled="locked" />
      </el-form-item>
      <el-form-item label="MAC 地址">
        <el-input v-model="form.mac_address" class="mono" placeholder="例如 00e0-fc09-bcf9（可空）" />
      </el-form-item>
      <el-form-item label="主机名">
        <el-input v-model="form.hostname" placeholder="主机名 / 设备名（可空）" />
      </el-form-item>
      <el-form-item label="使用人">
        <el-input v-model="form.owner" placeholder="使用人姓名" />
      </el-form-item>
      <el-form-item label="单位/部门">
        <el-input v-model="form.org" placeholder="单位或部门" />
      </el-form-item>
      <el-form-item label="联系电话">
        <el-input v-model="form.phone" placeholder="联系电话（可空）" />
      </el-form-item>
      <el-form-item label="用途">
        <el-input v-model="form.purpose" placeholder="用途说明" />
      </el-form-item>
      <el-form-item label="到期时间">
        <el-date-picker v-model="form.expires_at" type="datetime" value-format="YYYY-MM-DD HH:mm:ss"
                        placeholder="可选，到期后提示回收" style="width: 100%" clearable />
      </el-form-item>
      <el-form-item label="备注">
        <el-input v-model="form.note" type="textarea" :rows="2" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="saveAllocate">确认分配</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { post } from '../../api'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  networks: { type: Array, default: () => [] },
  title: { type: String, default: '分配 IP' },
  locked: { type: Boolean, default: false },
  initial: { type: Object, default: () => ({}) },
})
const emit = defineEmits(['update:modelValue', 'saved'])

const visible = computed({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v),
})
const form = ref({
  network_name: '', ip_address: '', mac_address: '', hostname: '',
  owner: '', org: '', phone: '', purpose: '', note: '', expires_at: '',
})
const saving = ref(false)

watch(() => props.modelValue, (v) => {
  if (!v) return
  form.value = {
    network_name: '', ip_address: '', mac_address: '', hostname: '',
    owner: '', org: '', phone: '', purpose: '', note: '', expires_at: '',
    ...(props.initial || {}),
  }
})

async function saveAllocate() {
  const f = form.value
  if (!f.network_name || !f.ip_address) {
    ElMessage.warning('请填写网络与 IP 地址')
    return
  }
  saving.value = true
  try {
    await post('/api/ipam/ips/allocate', f)
    ElMessage.success('已写入 IP 台账')
    visible.value = false
    emit('saved')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    saving.value = false
  }
}
</script>
