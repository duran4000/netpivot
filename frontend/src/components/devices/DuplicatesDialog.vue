<template>
  <el-dialog v-model="visible" title="疑似重复设备（硬件指纹匹配）" width="860px">
    <div class="muted" style="margin-bottom: 10px">
      系统通过序列号 / LLDP 机箱 ID / ARP 管理 MAC 判断不同设备记录是否属于同一台硬件（IP 与 sysname 同时变化也能识别）。合并后保留旧设备的唯一标识，并将其 IP、名称更新为新设备的最新值。
    </div>
    <div v-if="loading" class="muted" style="padding: 12px 0">正在检测...</div>
    <el-empty v-else-if="!items.length" description="未检测到重复设备" :image-size="60" />
    <div v-for="(it, i) in items" :key="i" class="dup-card">
      <div class="dup-head">
        <b>{{ it.existing.name }}</b>
        <span class="mono muted">{{ it.existing.ip }}</span>
        <el-tag size="small" type="info" effect="plain">{{ it.existing.device_uid }}</el-tag>
        <span class="muted">⇄</span>
        <b>{{ it.duplicate.name }}</b>
        <span class="mono muted">{{ it.duplicate.ip }}</span>
        <el-tag size="small" type="info" effect="plain">{{ it.duplicate.device_uid }}</el-tag>
        <el-tag size="small" :type="it.confidence === 'high' ? 'danger' : 'warning'" effect="dark">{{ it.confidence === 'high' ? '高置信' : '中置信' }}</el-tag>
      </div>
      <div class="dup-fp">
        匹配指纹：
        <el-tag v-for="m in it.matched" :key="m.kind + m.value" size="small" effect="plain" style="margin-right: 6px">{{ m.label }}: {{ m.value }}</el-tag>
      </div>
      <el-button size="small" type="primary" plain :loading="merging === it.duplicate.id" @click="mergeDup(it)">
        合并到旧设备（保留 {{ it.existing.name }} 的设备标识）
      </el-button>
    </div>
    <template #footer><el-button @click="visible = false">关闭</el-button></template>
  </el-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { get, post, qs } from '../../api'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  network: { type: String, default: '' },
})
const emit = defineEmits(['update:modelValue', 'saved'])

const visible = computed({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v),
})

const loading = ref(false)
const items = ref([])
const merging = ref(0)

async function loadDuplicates() {
  loading.value = true
  items.value = []
  try {
    const res = await get(`/api/devices/duplicates${qs({ network: props.network })}`)
    items.value = res.items || []
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

async function mergeDup(it) {
  try {
    await ElMessageBox.confirm(
      `确定将「${it.duplicate.name}」（${it.duplicate.ip}）合并到「${it.existing.name}」吗？将保留旧设备标识 ${it.existing.device_uid}，并把旧设备的 IP/名称更新为最新值。`,
      '合并重复设备', { type: 'warning', confirmButtonText: '确认合并', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  merging.value = it.duplicate.id
  try {
    await post('/api/devices/merge', { keep_id: it.existing.id, drop_id: it.duplicate.id })
    ElMessage.success('已合并为同一台设备')
    emit('saved')
    await loadDuplicates()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    merging.value = 0
  }
}

watch(
  () => props.modelValue,
  (v) => {
    if (v) loadDuplicates()
  },
)
</script>

<style scoped>
.dup-card { border: 1px solid #e5e7eb; border-radius: 8px; padding: 10px 12px; margin-bottom: 10px; }
.dup-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 13px; }
.dup-fp { margin: 8px 0; font-size: 13px; }
</style>
