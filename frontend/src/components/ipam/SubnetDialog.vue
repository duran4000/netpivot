<template>
  <el-dialog v-model="visible" :title="form.id ? '编辑网段' : '新增网段'" width="560px">
    <el-form label-width="96px">
      <el-form-item label="所属网络">
        <el-select v-model="form.network_name" placeholder="选择网络" filterable allow-create default-first-option style="width: 100%" :disabled="!!form.id">
          <el-option v-for="n in networks" :key="n" :label="n" :value="n" />
        </el-select>
      </el-form-item>
      <el-form-item label="网段名称">
        <el-input v-model="form.name" placeholder="例如 办公终端网段" />
      </el-form-item>
      <el-form-item label="CIDR">
        <el-input v-model="form.cidr" class="mono" placeholder="例如 192.168.1.0/24（至少 /20，最多 /30）" :disabled="!!form.id" />
        <div class="hint">CIDR 创建后不可修改；网段范围过大可能影响列表性能。</div>
      </el-form-item>
      <el-form-item label="VLAN">
        <el-input v-model="form.vlan" placeholder="例如 10" style="width: 160px" />
      </el-form-item>
      <el-form-item label="网关地址">
        <el-input v-model="form.gateway" class="mono" placeholder="例如 192.168.1.1（自动保留）" />
      </el-form-item>
      <el-form-item label="保留地址">
        <el-input v-model="form.reserved_ranges" placeholder="例如 192.168.1.10-192.168.1.20,192.168.1.254" />
        <div class="hint">多个范围用逗号分隔，支持单 IP 或 start-end 区间。</div>
      </el-form-item>
      <el-form-item label="用途">
        <el-input v-model="form.purpose" placeholder="例如 办公终端 DHCP 段" />
      </el-form-item>
      <el-form-item label="描述">
        <el-input v-model="form.description" type="textarea" :rows="2" />
      </el-form-item>
      <el-form-item label="启用">
        <el-switch v-model="form.enabled" />
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="saveSubnet">保存</el-button>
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
  row: { type: Object, default: null },
  defaultNetwork: { type: String, default: '' },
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
  if (props.row) {
    form.value = { ...props.row }
  } else {
    form.value = {
      network_name: props.defaultNetwork || props.networks[0] || '', name: '', cidr: '', vlan: '', gateway: '',
      reserved_ranges: '', purpose: '', description: '', enabled: true,
    }
  }
})

async function saveSubnet() {
  const f = form.value
  if (!f.network_name || !String(f.cidr || '').trim()) {
    ElMessage.warning('请填写网络与 CIDR')
    return
  }
  saving.value = true
  try {
    if (f.id) await put(`/api/ipam/subnets/${f.id}`, f)
    else await post('/api/ipam/subnets', f)
    ElMessage.success('网段已保存')
    visible.value = false
    emit('saved')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    saving.value = false
  }
}
</script>
