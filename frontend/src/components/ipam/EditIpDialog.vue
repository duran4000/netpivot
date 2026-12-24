<template>
  <el-dialog v-model="visible" title="编辑 IP 台账" width="560px">
    <el-form label-width="96px">
      <el-form-item label="IP 地址"><el-input :model-value="form.ip_address" disabled class="mono" /></el-form-item>
      <el-form-item label="登记 MAC">
        <div class="toolbar-row" style="width: 100%">
          <el-input v-model="form.mac_address" class="mono" placeholder="00e0-fc09-bcf9" style="flex: 1" />
          <el-button v-if="originalMac" type="danger" plain @click="unbindInEdit">解绑 MAC</el-button>
        </div>
      </el-form-item>
      <el-form-item label="主机名"><el-input v-model="form.hostname" /></el-form-item>
      <el-form-item label="使用人"><el-input v-model="form.owner" /></el-form-item>
      <el-form-item label="单位/部门"><el-input v-model="form.org" /></el-form-item>
      <el-form-item label="联系电话"><el-input v-model="form.phone" /></el-form-item>
      <el-form-item label="用途"><el-input v-model="form.purpose" /></el-form-item>
      <el-form-item label="到期时间">
        <el-date-picker v-model="form.expires_at" type="datetime" value-format="YYYY-MM-DD HH:mm:ss"
                        placeholder="可选，清空表示长期有效" style="width: 100%" clearable />
      </el-form-item>
      <el-form-item label="备注"><el-input v-model="form.note" type="textarea" :rows="2" /></el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="saveEdit">保存</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { post, put } from '../../api'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  row: { type: Object, default: null },
})
const emit = defineEmits(['update:modelValue', 'saved', 'changed'])

const visible = computed({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v),
})
const form = ref({})
const originalMac = ref('')
const saving = ref(false)

watch(() => props.modelValue, (v) => {
  if (!v || !props.row) return
  const row = props.row
  form.value = {
    id: row.id, ip_address: row.ip_address, mac_address: row.mac_display || '',
    hostname: row.hostname, owner: row.owner, org: row.org, phone: row.phone, purpose: row.purpose, note: row.note,
    expires_at: row.expires_at || '',
  }
  originalMac.value = row.mac_display || ''
})

async function saveEdit() {
  const f = form.value
  if (!f.id) return
  saving.value = true
  try {
    await put(`/api/ipam/ips/${f.id}`, {
      mac_address: f.mac_address, hostname: f.hostname, owner: f.owner,
      org: f.org, phone: f.phone, purpose: f.purpose, note: f.note, expires_at: f.expires_at || '',
    })
    ElMessage.success('已保存')
    visible.value = false
    emit('saved', f.id)
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    saving.value = false
  }
}
async function unbindInEdit() {
  if (!form.value.id) return
  try {
    await post(`/api/ipam/ips/${form.value.id}/unbind`, {})
    ElMessage.success('已解绑 MAC')
    form.value.mac_address = ''
    originalMac.value = ''
    emit('changed')
  } catch (e) {
    ElMessage.error(e.message)
  }
}
</script>
