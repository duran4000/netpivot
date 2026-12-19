<template>
  <div class="page">
    <div class="page-header">
      <div>
        <h2 class="page-title">采集中心</h2>
        <div class="page-subtitle">通过 SSH / Telnet 并发采集设备快照（需安装 netmiko），支持手动、每日定时与周期任务；采集完成后可一键解析入库</div>
      </div>
      <div class="page-actions">
        <el-button :icon="Refresh" @click="loadAll">刷新</el-button>
        <el-button :icon="VideoPlay" @click="openRunDialog">立即采集</el-button>
        <el-button type="primary" :icon="Plus" @click="openTaskDialog()">新建采集任务</el-button>
      </div>
    </div>

    <div class="card card-pad" style="margin-bottom: 14px">
      <div class="card-head" style="margin-bottom: 10px">
        <div class="card-title">
          采集任务
          <el-tag v-if="tasks.length" size="small" type="info">{{ tasks.length }} 个</el-tag>
        </div>
        <span class="muted">任务执行进度与日志会在右侧抽屉中实时显示</span>
      </div>
      <el-table v-if="tasks.length" :data="tasks" size="small" v-loading="loading">
        <el-table-column prop="network_name" label="网络" min-width="130" />
        <el-table-column prop="profile_name" label="命令模板" width="130" />
        <el-table-column label="类型" width="86">
          <template #default="{ row }">{{ typeLabel(row.backup_type) }}</template>
        </el-table-column>
        <el-table-column label="计划" min-width="120">
          <template #default="{ row }">
            <span v-if="row.backup_type === 'daily'">每日 {{ row.schedule_time || '-' }}</span>
            <span v-else-if="row.backup_type === 'interval'">每 {{ row.interval_minutes || 0 }} 分钟</span>
            <span v-else class="muted">手动</span>
          </template>
        </el-table-column>
        <el-table-column label="最近运行" width="160">
          <template #default="{ row }">{{ row.last_run || '-' }}</template>
        </el-table-column>
        <el-table-column label="启用" width="76">
          <template #default="{ row }">
            <el-switch :model-value="!!row.enabled" :loading="row._toggling" @change="(val) => toggleTask(row, val)" />
          </template>
        </el-table-column>
        <el-table-column label="操作" width="190" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="runTask(row)">立即运行</el-button>
            <el-button link size="small" @click="openTaskDialog(row)">编辑</el-button>
            <el-button link type="danger" size="small" @click="removeTask(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-empty v-else-if="!loading" description="暂无采集任务，可新建定时任务，或使用右上角「立即采集」" :image-size="64">
        <el-button type="primary" :icon="Plus" @click="openTaskDialog()">新建采集任务</el-button>
      </el-empty>
    </div>

    <div class="card card-pad" style="margin-bottom: 14px">
      <div class="card-head" style="margin-bottom: 10px">
        <div class="card-title">
          采集日志
          <el-tag v-if="logs.length" size="small" type="info">最近 {{ logs.length }} 条</el-tag>
        </div>
        <el-button link type="primary" size="small" :icon="Refresh" @click="loadLogs">刷新日志</el-button>
      </div>
      <el-table v-if="logs.length" :data="logs" size="small" max-height="300">
        <el-table-column prop="network_name" label="网络" width="120" />
        <el-table-column prop="start_time" label="开始时间" width="158" />
        <el-table-column prop="end_time" label="结束时间" width="158" />
        <el-table-column label="状态" width="92">
          <template #default="{ row }">
            <el-tag size="small" :type="logStatusType(row.status)">{{ logStatusLabel(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="details" label="详情" min-width="260" show-overflow-tooltip />
      </el-table>
      <div v-else class="muted" style="padding: 8px 2px">暂无采集日志，执行采集后可在这里查看结果。</div>
    </div>

    <div class="card card-pad">
      <div class="card-head" style="margin-bottom: 0">
        <div class="card-title">
          命令模板说明
          <span class="muted" style="font-weight: 400">不同厂商的命令映射，采集时自动按设备厂商选择</span>
        </div>
      </div>
      <el-collapse v-model="profileCollapse" style="margin-top: 6px">
        <el-collapse-item v-for="p in profiles" :key="p.key" :name="p.key">
          <template #title>
            <span style="font-weight: 600">{{ p.name }}</span>
            <span class="muted" style="margin-left: 8px">{{ p.key }} · {{ p.commands.length }} 条命令</span>
          </template>
          <el-table :data="profileCommandRows(p)" size="small">
            <el-table-column prop="key" label="抽象命令" width="180" />
            <el-table-column prop="huwei" label="华为 / H3C" min-width="200" />
            <el-table-column prop="cisco" label="思科 / 中兴" min-width="200" />
            <el-table-column prop="other" label="TP-Link / Linux" min-width="200" />
          </el-table>
        </el-collapse-item>
      </el-collapse>
    </div>

    <el-dialog v-model="taskDialog.visible" :title="taskDialog.form.id ? '编辑采集任务' : '新建采集任务'" width="520px">
      <el-form label-width="100px" size="default">
        <el-form-item label="目标网络">
          <el-select v-model="taskDialog.form.network_id" placeholder="选择网络" style="width: 100%">
            <el-option v-for="n in allNetworks" :key="n.id" :label="`${n.name}（${n.device_count} 台设备）`" :value="n.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="命令模板">
          <el-select v-model="taskDialog.form.command_profile" style="width: 100%">
            <el-option v-for="p in profiles" :key="p.key" :label="`${p.name} (${p.key})`" :value="p.key" />
          </el-select>
        </el-form-item>
        <el-form-item label="备份类型">
          <el-radio-group v-model="taskDialog.form.backup_type">
            <el-radio-button value="manual">手动</el-radio-button>
            <el-radio-button value="daily">每日定时</el-radio-button>
            <el-radio-button value="interval">周期执行</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item v-if="taskDialog.form.backup_type === 'daily'" label="执行时间">
          <el-input v-model="taskDialog.form.schedule_time" placeholder="HH:MM:SS，例如 02:00:00" />
        </el-form-item>
        <el-form-item v-if="taskDialog.form.backup_type === 'interval'" label="间隔分钟">
          <el-input-number v-model="taskDialog.form.interval_minutes" :min="1" :max="10080" />
        </el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="taskDialog.form.enabled" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="taskDialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="taskDialog.saving" @click="saveTask">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="runDialog.visible" title="立即采集" width="480px">
      <el-form label-width="90px">
        <el-form-item label="目标网络">
          <el-select v-model="runDialog.network" placeholder="选择网络" style="width: 100%">
            <el-option v-for="n in configuredNetworks" :key="n.id" :label="`${n.name}（${n.device_count} 台设备）`" :value="n.name" />
          </el-select>
        </el-form-item>
        <el-form-item label="命令模板">
          <el-select v-model="runDialog.profile" style="width: 100%">
            <el-option v-for="p in profiles" :key="p.key" :label="`${p.name} (${p.key})`" :value="p.key" />
          </el-select>
        </el-form-item>
      </el-form>
      <el-alert v-if="!configuredNetworks.length" type="warning" :closable="false" show-icon
        title="尚未配置网络与设备，请先前往「网络与设备」完成配置。" />
      <el-alert v-else type="info" :closable="false" show-icon
        title="采集将并发登录网络中的设备（跳过已锁定设备）并写入快照目录；完成后可在任务结果中一键解析入库。" />
      <template #footer>
        <el-button @click="runDialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="runDialog.loading" :disabled="!configuredNetworks.length" @click="startRun">开始采集</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh, Plus, VideoPlay } from '@element-plus/icons-vue'
import { get, post, put, del } from '../api'
import { appState, openTask } from '../store'

const tasks = ref([])
const logs = ref([])
const profiles = ref([])
const commands = ref({})
const configuredNetworks = ref([])
const loading = ref(false)
const profileCollapse = ref([])

const taskDialog = reactive({ visible: false, saving: false, form: {} })
const runDialog = reactive({ visible: false, network: '', profile: 'full_snapshot', loading: false })

const allNetworks = ref([])

function typeLabel(t) {
  return { manual: '手动', daily: '每日', interval: '周期' }[t] || t
}
function logStatusLabel(s) {
  return { success: '成功', partial: '部分成功', failed: '失败', running: '执行中' }[s] || s
}
function logStatusType(s) {
  return s === 'success' ? 'success' : s === 'partial' ? 'warning' : s === 'running' ? '' : 'danger'
}

function profileCommandRows(p) {
  const vc = commands.value
  return p.commands.map((k) => ({
    key: k,
    huwei: (vc.huawei || {})[k] || '',
    cisco: (vc.cisco || {})[k] || '',
    other: [(vc.tplink || {})[k], (vc.linux || {})[k]].filter(Boolean).join(' / '),
  }))
}

async function loadLogs() {
  try {
    logs.value = await get('/api/backups/logs?limit=50')
  } catch (e) {
    ElMessage.error(e.message)
  }
}

async function loadAll() {
  loading.value = true
  try {
    const [t, l, p, nets] = await Promise.all([
      get('/api/backups/tasks'),
      get('/api/backups/logs?limit=50'),
      get('/api/backups/profiles'),
      get('/api/networks'),
    ])
    tasks.value = t.map((row) => ({ ...row, _toggling: false }))
    logs.value = l
    profiles.value = p.profiles || []
    commands.value = p.commands || {}
    allNetworks.value = nets
    configuredNetworks.value = nets
    if (!runDialog.network || !nets.some((n) => n.name === runDialog.network)) {
      runDialog.network = nets[0]?.name || ''
    }
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

function openTaskDialog(row) {
  if (row) {
    taskDialog.form = { ...row, enabled: !!row.enabled }
  } else {
    taskDialog.form = {
      network_id: allNetworks.value[0]?.id || null, command_profile: 'full_snapshot',
      backup_type: 'manual', schedule_time: '02:00:00', interval_minutes: 60, enabled: true,
    }
  }
  taskDialog.visible = true
}

async function saveTask() {
  const f = taskDialog.form
  if (!f.network_id) {
    ElMessage.warning('请选择目标网络')
    return
  }
  taskDialog.saving = true
  try {
    if (f.id) await put(`/api/backups/tasks/${f.id}`, f)
    else await post('/api/backups/tasks', f)
    ElMessage.success('已保存')
    taskDialog.visible = false
    loadAll()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    taskDialog.saving = false
  }
}

async function toggleTask(row, val) {
  row._toggling = true
  try {
    const { _toggling, ...payload } = row
    await put(`/api/backups/tasks/${row.id}`, { ...payload, enabled: val })
    row.enabled = val ? 1 : 0
    ElMessage.success(val ? '任务已启用' : '任务已停用')
  } catch (e) {
    ElMessage.error(e.message)
    loadAll()
  } finally {
    row._toggling = false
  }
}

async function removeTask(row) {
  try {
    await ElMessageBox.confirm(`确定删除采集任务「${row.network_name} / ${row.profile_name || row.command_profile}」吗？`, '删除确认', { type: 'warning' })
    await del(`/api/backups/tasks/${row.id}`)
    ElMessage.success('已删除')
    loadAll()
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error(e.message || String(e))
  }
}

async function runTask(row) {
  try {
    const res = await post(`/api/backups/tasks/${row.id}/run`, {})
    openTask(res.task_id)
  } catch (e) {
    ElMessage.error(e.message)
  }
}

function openRunDialog() {
  if (!runDialog.network) runDialog.network = configuredNetworks.value[0]?.name || ''
  runDialog.visible = true
}

async function startRun() {
  if (!runDialog.network) {
    ElMessage.warning('请选择目标网络')
    return
  }
  runDialog.loading = true
  try {
    const res = await post('/api/backups/run', { network: runDialog.network, profile: runDialog.profile })
    runDialog.visible = false
    openTask(res.task_id)
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    runDialog.loading = false
  }
}

watch(
  () => appState.taskRefreshKey,
  () => loadAll(),
)

onMounted(loadAll)
</script>
