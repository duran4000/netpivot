<template>
  <div class="page">
    <div class="page-header">
      <div>
        <h2 class="page-title">快照管理</h2>
        <div class="page-subtitle">原始快照文件查看与解析入库 · 快照根目录：<span class="mono">{{ root }}</span></div>
      </div>
      <div class="page-actions">
        <el-select v-model="filterNetwork" placeholder="全部网络" clearable style="width: 160px">
          <el-option v-for="n in tree" :key="n.network" :label="n.network" :value="n.network" />
        </el-select>
        <el-button :icon="Refresh" @click="load">刷新</el-button>
        <el-button v-if="canManage && tree.length" type="danger" plain :icon="Delete" :loading="deleting" @click="clearAllSnapshots">一键清空快照</el-button>
        <el-button v-if="canManage" type="primary" :icon="MagicStick" :loading="parsing" @click="parseLatest()">解析全部最新快照</el-button>
      </div>
    </div>

    <template v-if="tree.length">
      <div class="stat-grid" style="margin-bottom: 14px">
        <div class="stat-card">
          <div class="stat-label">网络数量</div>
          <div class="stat-value">{{ tree.length }}</div>
          <div class="stat-hint">共 {{ totalBatches }} 个快照批次</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">最新批次设备文件</div>
          <div class="stat-value">{{ latestDeviceCount }}</div>
          <div class="stat-hint">位于各网络最新批次目录</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">已解析设备</div>
          <div class="stat-value">{{ parsedDeviceCount }}</div>
          <div class="stat-hint">{{ parsedDeviceCount }} / {{ latestDeviceCount }} 已入库</div>
        </div>
      </div>
    </template>

    <div v-if="!loading && !tree.length" class="card card-pad empty-guide">
      <el-empty description="快照目录为空" :image-size="78">
        <template v-if="canManage">
          <div class="muted" style="margin-bottom: 12px">请先在「采集中心」采集设备，或在「系统设置」中确认快照根目录</div>
          <el-button @click="$router.push('/settings')">检查快照目录</el-button>
          <el-button type="primary" @click="$router.push('/collect')">前往采集中心</el-button>
        </template>
        <div v-else class="muted">请联系管理员完成设备采集</div>
      </el-empty>
    </div>

    <el-collapse v-else v-model="activeNames" v-loading="loading">
      <el-collapse-item v-for="net in filteredTree" :key="net.network" :name="net.network">
        <template #title>
          <div class="net-title-row">
            <span class="net-title">{{ net.network }}</span>
            <el-tag size="small" type="info">{{ net.batches.length }} 个批次</el-tag>
            <el-tag size="small" :type="parsedCount(net) > 0 ? 'success' : 'warning'">
              已解析 {{ parsedCount(net) }} / {{ latestDevices(net).length }}
            </el-tag>
            <div class="flex1"></div>
            <template v-if="canManage">
              <el-button size="small" type="primary" plain :loading="parsing" @click.stop="parseLatest(net.network)">解析最新</el-button>
              <el-button size="small" :loading="parsing" @click.stop="parseAllHistory(net.network)">解析全部批次</el-button>
              <el-button size="small" type="danger" plain :loading="deleting" @click.stop="clearNetworkSnapshots(net.network)">清空本网络</el-button>
            </template>
          </div>
        </template>

        <div class="batch-picker">
          <div class="batch-picker-head">
            <el-icon><FolderOpened /></el-icon>
            <span>选择快照批次</span>
            <el-tag size="small" type="info" effect="plain">共 {{ net.batches.length }} 个</el-tag>
            <span class="muted batch-picker-tip">点击批次，下方查看该批次的设备文件与解析状态</span>
          </div>
          <div class="batch-picker-list">
            <div
              v-for="(batch, bi) in net.batches"
              :key="batch.name"
              class="batch-option"
              :class="{ active: activeBatchName(net) === batch.name }"
              @click="selectBatch(net, batch)"
            >
              <span class="batch-radio" :class="{ checked: activeBatchName(net) === batch.name }"></span>
              <span class="batch-option-name mono">{{ batch.name }}</span>
              <el-tag v-if="bi === 0" size="small" type="success" effect="plain">最新</el-tag>
              <span class="batch-option-meta muted">{{ batch.devices.length }} 个设备文件 · 已解析 {{ parsedInBatch(batch) }}</span>
              <div class="flex1"></div>
              <el-button v-if="canManage && bi === 0" link type="primary" size="small" :loading="parsing" @click.stop="parseLatest(net.network)">
                解析本批
              </el-button>
              <el-button v-if="canManage" link type="danger" size="small" :loading="deleting" @click.stop="deleteBatch(net, batch)">
                删除本批
              </el-button>
            </div>
          </div>
        </div>

        <div v-if="activeBatch(net)" class="batch-detail card">
          <div class="batch-detail-head">
            <div class="batch-detail-title">
              <el-icon><Tickets /></el-icon>
              <span>批次设备明细</span>
              <span class="mono batch-detail-name">{{ activeBatch(net).name }}</span>
              <el-tag v-if="activeBatch(net).name === net.batches[0]?.name" size="small" type="success">最新</el-tag>
              <el-tag v-else size="small" type="warning" effect="plain">历史批次</el-tag>
            </div>
            <div class="flex1"></div>
            <span class="muted">{{ activeBatch(net).devices.length }} 个设备文件</span>
            <el-button v-if="canManage && activeBatch(net).name === net.batches[0]?.name" link type="primary" size="small" :loading="parsing" @click="parseLatest(net.network)">
              解析本批
            </el-button>
            <el-button v-if="canManage && selectedPaths.length" link type="danger" size="small" :loading="deleting" @click="deleteSelected">
              删除所选 ({{ selectedPaths.length }})
            </el-button>
          </div>
          <el-table :data="activeBatch(net).devices" size="small">
            <el-table-column width="42">
              <template #default="{ row }">
                <el-checkbox :model-value="selectedPaths.includes(row.path)" @change="(v) => togglePath(row.path, v)" />
              </template>
            </el-table-column>
            <el-table-column prop="ip" label="设备 IP" width="140" />
            <el-table-column prop="file" label="文件名" min-width="160" show-overflow-tooltip />
            <el-table-column label="大小" width="80">
              <template #default="{ row }">{{ fmtSize(row.size) }}</template>
            </el-table-column>
            <el-table-column label="解析状态" width="92">
              <template #default="{ row }">
                <el-tag size="small" :type="row.parsed ? 'success' : 'info'">{{ row.parsed ? '已解析' : '未解析' }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="hostname" label="主机名" min-width="160" show-overflow-tooltip />
            <el-table-column label="厂商 / 型号" min-width="160" show-overflow-tooltip>
              <template #default="{ row }">{{ row.vendor ? `${row.vendor} ${row.model || ''}` : '-' }}</template>
            </el-table-column>
            <el-table-column label="操作" width="116" fixed="right">
              <template #default="{ row }">
                <el-button size="small" link type="primary" @click="preview(row)">查看</el-button>
                <el-button v-if="canManage" size="small" link type="danger" @click="deleteSingle(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
        </div>
      </el-collapse-item>
      <el-empty v-if="!filteredTree.length" description="该网络暂无快照" :image-size="64" />
    </el-collapse>

    <el-dialog v-model="previewVisible" :title="previewData?.name || '快照预览'" width="920px" top="4vh">
      <div class="toolbar-row" style="margin-bottom: 8px">
        <span class="muted ellipsis flex1" :title="previewData?.path">{{ previewData?.path }}</span>
        <el-button size="small" :icon="CopyDocument" @click="copyPreview">复制全文</el-button>
        <template v-if="canManage">
          <el-switch v-model="previewEdit" active-text="编辑模式" />
          <el-button v-if="previewEdit" size="small" type="primary" @click="savePreview">保存修改</el-button>
        </template>
      </div>
      <el-input v-if="previewEdit" v-model="previewData.content" type="textarea" :rows="26" class="mono" />
      <pre v-else class="snapshot-pre mono">{{ previewData?.content }}</pre>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh, MagicStick, CopyDocument, FolderOpened, Tickets, Delete } from '@element-plus/icons-vue'
import { del, get, post, put, qs } from '../api'
import { appState, openTask, setCurrentNetwork } from '../store'

const route = useRoute()
const canManage = computed(() => appState.auth.user?.role === 'admin')
const root = ref('')
const tree = ref([])
const loading = ref(false)
const parsing = ref(false)
const filterNetwork = ref('')
const selectedBatch = reactive({})
const activeNames = ref([])
const previewVisible = ref(false)
const previewData = ref(null)
const previewEdit = ref(false)
const deleting = ref(false)
const selectedPaths = ref([])

const DELETE_HINT = '删除仅移除快照目录中的原始文件（已解析入库的数据不受影响），文件会先移入 data/backups/snapshot_trash/ 备份。'

function togglePath(path, checked) {
  if (checked) {
    if (!selectedPaths.value.includes(path)) selectedPaths.value = [...selectedPaths.value, path]
  } else {
    selectedPaths.value = selectedPaths.value.filter((p) => p !== path)
  }
}

async function confirmDelete(text) {
  try {
    await ElMessageBox.confirm(text, '删除快照确认', {
      type: 'warning', confirmButtonText: '确认删除', cancelButtonText: '取消',
    })
    return true
  } catch {
    return false
  }
}

async function deleteSingle(row) {
  if (!(await confirmDelete(`确定删除快照文件「${row.file}」？${DELETE_HINT}`))) return
  deleting.value = true
  try {
    await del(`/api/snapshots/file${qs({ path: row.path })}`)
    ElMessage.success('已删除快照文件')
    selectedPaths.value = selectedPaths.value.filter((p) => p !== row.path)
    if (previewData.value?.path === row.path) previewVisible.value = false
    await load()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    deleting.value = false
  }
}

async function deleteSelected() {
  const paths = [...selectedPaths.value]
  if (!paths.length) {
    ElMessage.warning('请先勾选要删除的快照文件')
    return
  }
  if (!(await confirmDelete(`确定删除所选共 ${paths.length} 个快照文件？${DELETE_HINT}`))) return
  deleting.value = true
  try {
    const res = await post('/api/snapshots/delete', { paths })
    ElMessage.success(`已删除 ${res.deleted || paths.length} 个快照文件`)
    selectedPaths.value = []
    await load()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    deleting.value = false
  }
}

async function deleteBatch(net, batch) {
  const paths = (batch.devices || []).map((d) => d.path)
  if (!paths.length) {
    ElMessage.warning('该批次没有可删除的快照文件')
    return
  }
  if (!(await confirmDelete(`确定删除「${net.network} / ${batch.name}」批次的 ${paths.length} 个快照文件？${DELETE_HINT}`))) return
  deleting.value = true
  try {
    const res = await post('/api/snapshots/delete', { paths })
    ElMessage.success(`已删除批次，共 ${res.deleted || paths.length} 个文件`)
    selectedPaths.value = []
    await load()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    deleting.value = false
  }
}

async function clearNetworkSnapshots(network) {
  if (!(await confirmDelete(`确定清空网络「${network}」的全部快照文件？${DELETE_HINT}`))) return
  deleting.value = true
  try {
    const res = await post('/api/snapshots/clear', { network })
    ElMessage.success(`已清空该网络快照，共删除 ${res.deleted || 0} 个文件`)
    selectedPaths.value = []
    await load()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    deleting.value = false
  }
}

async function clearAllSnapshots() {
  if (!(await confirmDelete(`确定一键清空全部网络的快照文件？${DELETE_HINT}`))) return
  deleting.value = true
  try {
    const res = await post('/api/snapshots/clear', {})
    ElMessage.success(`已清空全部快照，共删除 ${res.deleted || 0} 个文件`)
    selectedPaths.value = []
    activeNames.value = []
    await load()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    deleting.value = false
  }
}

const filteredTree = computed(() => {
  return tree.value.filter((n) => !filterNetwork.value || n.network === filterNetwork.value)
})
const totalBatches = computed(() => tree.value.reduce((sum, n) => sum + (n.batches?.length || 0), 0))
const latestDeviceCount = computed(() => tree.value.reduce((sum, n) => sum + latestDevices(n).length, 0))
const parsedDeviceCount = computed(() => tree.value.reduce((sum, n) => sum + parsedCount(n), 0))

function latestDevices(net) {
  return net.batches[0]?.devices || []
}
function parsedCount(net) {
  return latestDevices(net).filter((d) => d.parsed).length
}
function activeBatchName(net) {
  const picked = selectedBatch[net.network]
  if (picked && (net.batches || []).some((b) => b.name === picked)) return picked
  return net.batches?.[0]?.name || ''
}
function activeBatch(net) {
  const name = activeBatchName(net)
  return (net.batches || []).find((b) => b.name === name) || net.batches?.[0] || null
}
function selectBatch(net, batch) {
  if (batch?.name) selectedBatch[net.network] = batch.name
}
function parsedInBatch(batch) {
  return (batch?.devices || []).filter((d) => d.parsed).length
}
function fmtSize(n) {
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  return `${(n / 1024 / 1024).toFixed(1)} MB`
}

async function load() {
  loading.value = true
  try {
    const res = await get('/api/snapshots/tree')
    root.value = res.root
    tree.value = res.tree || []
    selectedPaths.value = []
    if (route.query.network && tree.value.some((t) => t.network === route.query.network)) {
      filterNetwork.value = route.query.network
    }
    const keep = activeNames.value.filter((n) => tree.value.some((t) => t.network === n))
    if (keep.length) {
      activeNames.value = keep
    } else {
      const target = filterNetwork.value || appState.currentNetwork
      activeNames.value = tree.value.length
        ? [tree.value.some((t) => t.network === target) ? target : tree.value[0].network]
        : []
    }
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

async function parseLatest(network) {
  parsing.value = true
  try {
    const body = network ? { network, only_latest: true } : { only_latest: true }
    const res = await post('/api/snapshots/parse', body)
    openTask(res.task_id)
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    parsing.value = false
  }
}

async function parseAllHistory(network) {
  parsing.value = true
  try {
    const res = await post('/api/snapshots/parse', { network, only_latest: false })
    openTask(res.task_id)
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    parsing.value = false
  }
}

async function preview(dev) {
  try {
    const res = await get(`/api/snapshots/file${qs({ path: dev.path })}`)
    previewData.value = { ...res, path: dev.path }
    previewEdit.value = false
    previewVisible.value = true
  } catch (e) {
    ElMessage.error(e.message)
  }
}

async function copyPreview() {
  try {
    await navigator.clipboard.writeText(previewData.value?.content || '')
    ElMessage.success('已复制到剪贴板')
  } catch {
    ElMessage.warning('复制失败，请手动选择内容复制')
  }
}

async function savePreview() {
  try {
    await put('/api/snapshots/file', { path: previewData.value.path, content: previewData.value.content })
    ElMessage.success('已保存')
    previewEdit.value = false
    load()
  } catch (e) {
    ElMessage.error(e.message)
  }
}

watch(filterNetwork, (val) => {
  if (val) {
    activeNames.value = [val]
    setCurrentNetwork(val)
  }
})

watch(
  () => route.query.network,
  (val) => {
    if (val && tree.value.some((t) => t.network === val)) {
      filterNetwork.value = val
      activeNames.value = [val]
    }
  },
)

watch(
  () => appState.taskRefreshKey,
  () => {
    load()
  },
)

onMounted(load)
</script>

<style scoped>
.net-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding-right: 12px;
}
.net-title {
  font-size: 15px;
  font-weight: 600;
  color: #111827;
}
/* 批次选择器：独立于下方明细表的浅灰列表卡片 */
.batch-picker {
  background: #f1f5f9;
  border: 1px solid #cbd5e1;
  border-radius: 10px;
  overflow: hidden;
  margin-bottom: 14px;
}
.batch-picker-head {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  background: #e2e8f0;
  border-bottom: 1px solid #cbd5e1;
  font-size: 13px;
  font-weight: 600;
  color: #334155;
}
.batch-picker-tip {
  font-weight: 400;
  font-size: 12px;
}
.batch-picker-list {
  max-height: 224px;
  overflow: auto;
  padding: 4px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.batch-option {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 10px;
  border-radius: 7px;
  cursor: pointer;
  font-size: 12.5px;
  border: 1px solid transparent;
  transition: background 0.15s, border-color 0.15s;
}
.batch-option:hover {
  background: #ffffff;
  border-color: #dbeafe;
}
.batch-option.active {
  background: #ffffff;
  border-color: #60a5fa;
  box-shadow: 0 1px 4px rgba(37, 99, 235, 0.14);
}
.batch-radio {
  width: 14px;
  height: 14px;
  border-radius: 50%;
  border: 2px solid #94a3b8;
  background: #ffffff;
  flex-shrink: 0;
  position: relative;
}
.batch-radio.checked {
  border-color: #2563eb;
}
.batch-radio.checked::after {
  content: '';
  position: absolute;
  inset: 2px;
  border-radius: 50%;
  background: #2563eb;
}
.batch-option-name {
  font-weight: 600;
  color: #334155;
  font-size: 13px;
}
.batch-option.active .batch-option-name {
  color: #1d4ed8;
}
.batch-option-meta {
  font-size: 11.5px;
  white-space: nowrap;
}
/* 批次明细：白底卡片 + 蓝色左边框 + 明确标题，与上方选择器区分 */
.batch-detail {
  margin-bottom: 12px;
  overflow: hidden;
  border-left: 4px solid #2563eb;
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.06);
}
.batch-detail-head {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 9px 12px;
  background: #f8fafc;
  border-bottom: 1px solid #e5e7eb;
}
.batch-detail-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  font-weight: 600;
  color: #0f172a;
}
.batch-detail-name {
  color: #1d4ed8;
}
.snapshot-pre {
  background: #111827;
  color: #e5e7eb;
  padding: 12px;
  border-radius: 8px;
  max-height: 68vh;
  overflow: auto;
  font-size: 12px;
  line-height: 1.55;
  white-space: pre;
}
.empty-guide {
  display: flex;
  justify-content: center;
}
:deep(.el-collapse-item__header) {
  height: auto;
  padding: 10px 4px;
}
:deep(.el-collapse-item__content) {
  padding-bottom: 4px;
}
</style>
