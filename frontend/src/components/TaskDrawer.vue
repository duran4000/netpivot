<template>
  <el-drawer v-model="appState.task.visible" title="任务执行日志" size="600px" destroy-on-close>
    <div v-if="task" class="task-body">
      <div class="task-head">
        <div class="task-title">{{ task.title }}</div>
        <el-tag :type="task.status === 'success' ? 'success' : task.status === 'failed' ? 'danger' : 'warning'" effect="dark">
          {{ task.status === 'success' ? '成功' : task.status === 'failed' ? '失败' : '执行中' }}
        </el-tag>
      </div>
      <el-progress :percentage="task.progress || 0" :status="task.status === 'failed' ? 'exception' : task.status === 'success' ? 'success' : undefined" />
      <div v-if="task.message" class="task-msg">{{ task.message }}</div>
      <div ref="logBox" class="log-box task-log">
        <div v-for="(line, i) in task.logs || []" :key="i" :class="'log-line-' + line.level">
          <span class="log-time">{{ fmtTime(line.ts) }}</span> {{ line.text }}
        </div>
        <div v-if="!task.logs || !task.logs.length" class="muted">暂无日志输出</div>
      </div>
      <div v-if="task.status !== 'running'" class="task-actions">
        <template v-if="task.status === 'success' && task.type === 'collect'">
          <el-button type="primary" :loading="parsing" :icon="MagicStick" @click="parseAfterCollect">解析本次快照</el-button>
          <el-button @click="goSnapshots">前往快照管理</el-button>
        </template>
        <template v-else-if="task.status === 'success' && task.type === 'parse'">
          <el-button type="primary" :icon="Share" @click="goAfterParse('/topology')">查看拓扑视图</el-button>
          <el-button v-if="isAdmin" @click="goAfterParse('/dashboard')">返回总览</el-button>
        </template>
        <template v-else-if="task.status === 'failed'">
          <span class="muted">任务执行失败，可查看上方日志定位原因后重试。</span>
        </template>
      </div>
    </div>
    <el-empty v-else description="加载中..." />
  </el-drawer>
</template>

<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { MagicStick, Share } from '@element-plus/icons-vue'
import { get, post } from '../api'
import { appState, notifyTaskFinished, openTask, setCurrentNetwork } from '../store'

const router = useRouter()
const logBox = ref(null)
const task = computed(() => appState.task.data)
const parsing = ref(false)
const isAdmin = computed(() => appState.auth.user?.role === 'admin')
let timer = null

async function parseAfterCollect() {
  if (!task.value) return
  parsing.value = true
  try {
    const network = task.value.meta?.network || undefined
    const res = await post('/api/snapshots/parse', { network, only_latest: true })
    openTask(res.task_id)
    ElMessage.success('已开始解析本次采集的快照')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    parsing.value = false
  }
}

function closeAndGo(location) {
  appState.task.visible = false
  router.push(location)
}

function goSnapshots() {
  const network = task.value?.meta?.network || undefined
  closeAndGo({ path: '/snapshots', query: network ? { network } : {} })
}

function goAfterParse(path) {
  const network = task.value?.meta?.network
  if (network) setCurrentNetwork(network)
  closeAndGo(path)
}

function fmtTime(ts) {
  if (!ts) return ''
  const d = new Date(ts * 1000)
  return d.toTimeString().slice(0, 8)
}

async function poll() {
  if (!appState.task.id) return
  try {
    const data = await get(`/api/tasks/${appState.task.id}`)
    appState.task.data = data
    if (data.status !== 'running') {
      stopPolling()
      notifyTaskFinished()
    }
    await nextTick()
    if (logBox.value) logBox.value.scrollTop = logBox.value.scrollHeight
  } catch {
    /* ignore */
  }
}

function stopPolling() {
  if (timer) {
    clearInterval(timer)
    timer = null
  }
}

watch(
  () => [appState.task.visible, appState.task.id],
  ([visible, id]) => {
    stopPolling()
    if (visible && id) {
      poll()
      timer = setInterval(poll, 700)
    }
  },
)
</script>

<style scoped>
.task-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.task-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.task-title {
  font-size: 15px;
  font-weight: 600;
}
.task-msg {
  font-size: 13px;
  color: #374151;
}
.task-log {
  max-height: 62vh;
  min-height: 240px;
}
.log-time {
  color: #6b7280;
  margin-right: 4px;
}
.task-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding-top: 4px;
}
</style>
