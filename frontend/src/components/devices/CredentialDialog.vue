<template>
  <el-dialog v-model="visible" :title="form.id ? '编辑凭证' : '新增凭证'" width="500px">
    <el-form label-width="90px">
      <el-form-item label="名称"><el-input v-model="form.name" placeholder="例如 default" /></el-form-item>
      <el-form-item label="协议">
        <el-radio-group v-model="form.protocol">
          <el-radio-button value="ssh">SSH</el-radio-button>
          <el-radio-button value="telnet">Telnet</el-radio-button>
        </el-radio-group>
      </el-form-item>
      <el-form-item label="用户名"><el-input v-model="form.username" /></el-form-item>
      <el-form-item label="密码"><el-input v-model="form.password" type="password" show-password /></el-form-item>
      <el-form-item label="Secret"><el-input v-model="form.secret" type="password" show-password placeholder="提权密码（可空）" /></el-form-item>
      <el-form-item label="描述"><el-input v-model="form.description" /></el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="saveCred">保存</el-button>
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
const emit = defineEmits(['update:modelValue', 'saved'])

const visible = computed({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v),
})

const saving = ref(false)
const form = ref({})

function open() {
  form.value = props.row ? { ...props.row } : { name: '', protocol: 'ssh', username: '', password: '', secret: '', description: '' }
}

async function saveCred() {
  saving.value = true
  try {
    if (form.value.id) await put(`/api/credentials/${form.value.id}`, form.value)
    else await post('/api/credentials', form.value)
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
