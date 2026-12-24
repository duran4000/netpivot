<template>
  <div class="page">
    <div class="page-header">
      <div>
        <h2 class="page-title">工单中心</h2>
        <div class="page-subtitle">告警转工单与人工工单，跟踪处理进度与闭环结果</div>
      </div>
      <div class="toolbar-row">
        <el-button :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
        <el-button v-if="canManage" type="primary" :icon="Plus" @click="openCreate">新建工单</el-button>
      </div>
    </div>

    <div class="stat-grid" style="margin-bottom: 12px">
      <div class="stat-card"><div class="stat-label">待处理</div><div class="stat-value">{{ counts.open || 0 }}</div></div>
      <div class="stat-card"><div class="stat-label">处理中</div><div class="stat-value">{{ counts.in_progress || 0 }}</div></div>
      <div class="stat-card"><div class="stat-label">已解决</div><div class="stat-value">{{ counts.resolved || 0 }}</div></div>
      <div class="stat-card"><div class="stat-label">已关闭</div><div class="stat-value">{{ counts.closed || 0 }}</div></div>
    </div>

    <load-error :message="loadError" @retry="load" />

    <div class="card card-pad">
      <div class="toolbar-row" style="margin-bottom: 10px">
        <el-select v-model="filters.status" placeholder="全部状态" clearable style="width: 140px" @change="load">
          <el-option label="待处理" value="open" />
          <el-option label="处理中" value="in_progress" />
          <el-option label="已解决" value="resolved" />
          <el-option label="已关闭" value="closed" />
          <el-option label="进行中（待处理+处理中）" value="active" />
        </el-select>
        <el-select v-model="filters.priority" placeholder="优先级" clearable style="width: 120px" @change="load">
          <el-option label="紧急" value="urgent" />
          <el-option label="高" value="high" />
          <el-option label="普通" value="normal" />
          <el-option label="低" value="low" />
        </el-select>
        <el-select v-model="filters.network" placeholder="全部网络" clearable style="width: 170px" @change="load">
          <el-option v-for="n in networks" :key="n.network" :label="n.network" :value="n.network" />
        </el-select>
        <recent-search-input v-model="filters.q" history-key="tickets.q" placeholder="搜索标题 / 内容 / 处理人 / 编号" clearable style="width: 240px" @keyup.enter="load" @select="load()" />
        <el-button type="primary" plain @click="load">查询</el-button>
      </div>
      <el-table :data="items" size="small" v-loading="loading" max-height="calc(100vh - 360px)">
        <el-table-column prop="id" label="#" width="70" />
        <el-table-column label="标题" min-width="220" show-overflow-tooltip>
          <template #default="{ row }">
            <span>{{ row.title }}</span>
            <el-tag v-if="row.source_type === 'alert'" size="small" type="danger" effect="plain" style="margin-left: 6px">告警 #{{ row.source_id }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="优先级" width="90">
          <template #default="{ row }">
            <el-tag size="small" :type="row.priority === 'urgent' ? 'danger' : row.priority === 'high' ? 'warning' : 'info'" effect="plain">{{ row.priority_label }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag size="small" :type="row.status === 'open' ? 'danger' : row.status === 'in_progress' ? 'warning' : 'success'">{{ row.status_label }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="network_name" label="网络" width="110" />
        <el-table-column prop="assignee" label="处理人" width="100"><template #default="{ row }">{{ row.assignee || '-' }}</template></el-table-column>
        <el-table-column prop="created_by" label="创建人" width="100" />
        <el-table-column prop="created_at" label="创建时间" width="160" />
        <el-table-column v-if="canManage" label="操作" width="90" fixed="right">
          <template #default="{ row }"><el-button link type="primary" size="small" @click="openEdit(row)">处理</el-button></template>
        </el-table-column>
      </el-table>
    </div>

    <el-dialog v-model="createDlg.visible" title="新建工单" width="520px">
      <el-form label-width="80px">
        <el-form-item label="标题"><el-input v-model="createDlg.title" maxlength="120" /></el-form-item>
        <el-form-item label="网络">
          <el-select v-model="createDlg.network_name" placeholder="可选" clearable style="width: 100%">
            <el-option v-for="n in networks" :key="n.network" :label="n.network" :value="n.network" />
          </el-select>
        </el-form-item>
        <el-form-item label="优先级">
          <el-select v-model="createDlg.priority" style="width: 160px">
            <el-option label="紧急" value="urgent" /><el-option label="高" value="high" /><el-option label="普通" value="normal" /><el-option label="低" value="low" />
          </el-select>
        </el-form-item>
        <el-form-item label="处理人"><el-input v-model="createDlg.assignee" placeholder="可选" /></el-form-item>
        <el-form-item label="内容"><el-input v-model="createDlg.content" type="textarea" :rows="4" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="createDlg.visible = false">取消</el-button>
        <el-button type="primary" :loading="createDlg.saving" @click="submitCreate">创建</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="editDlg.visible" :title="`处理工单 #${editDlg.id}`" width="560px">
      <el-form label-width="80px">
        <el-form-item label="标题"><el-input v-model="editDlg.title" /></el-form-item>
        <el-form-item label="状态">
          <el-select v-model="editDlg.status" style="width: 160px">
            <el-option label="待处理" value="open" /><el-option label="处理中" value="in_progress" /><el-option label="已解决" value="resolved" /><el-option label="已关闭" value="closed" />
          </el-select>
        </el-form-item>
        <el-form-item label="优先级">
          <el-select v-model="editDlg.priority" style="width: 160px">
            <el-option label="紧急" value="urgent" /><el-option label="高" value="high" /><el-option label="普通" value="normal" /><el-option label="低" value="low" />
          </el-select>
        </el-form-item>
        <el-form-item label="处理人"><el-input v-model="editDlg.assignee" /></el-form-item>
        <el-form-item label="内容"><el-input v-model="editDlg.content" type="textarea" :rows="3" /></el-form-item>
        <el-form-item label="处理结果"><el-input v-model="editDlg.resolution" type="textarea" :rows="2" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editDlg.visible = false">取消</el-button>
        <el-button type="primary" :loading="editDlg.saving" @click="submitEdit">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Refresh, Plus } from '@element-plus/icons-vue'
import { api, get, post, qs } from '../api'
import { appState } from '../store'

const route = useRoute()
const canManage = computed(() => appState.auth.user?.role === 'admin')
const networks = computed(() => appState.networks || [])
const loading = ref(false)
const loadError = ref('')
const items = ref([])
const counts = ref({})
const filters = reactive({
  status: '', priority: '', network: '',
  q: typeof route.query.q === 'string' ? route.query.q : '',
})
const createDlg = reactive({ visible: false, title: '', content: '', priority: 'normal', network_name: '', assignee: '', saving: false })
const editDlg = reactive({ visible: false, id: 0, title: '', content: '', status: 'open', priority: 'normal', assignee: '', resolution: '', saving: false })

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await get(`/api/tickets${qs({ ...filters, page_size: 100 })}`)
    items.value = res.items || []
    counts.value = res.counts || {}
  } catch (e) {
    loadError.value = e.message || '加载失败'
  } finally {
    loading.value = false
  }
}
function openCreate() {
  Object.assign(createDlg, { visible: true, title: '', content: '', priority: 'normal', network_name: appState.currentNetwork || '', assignee: '', saving: false })
}
async function submitCreate() {
  if (!createDlg.title.trim()) return ElMessage.warning('请填写工单标题')
  createDlg.saving = true
  try {
    await post('/api/tickets', { title: createDlg.title, content: createDlg.content, priority: createDlg.priority, network_name: createDlg.network_name, assignee: createDlg.assignee })
    ElMessage.success('工单已创建')
    createDlg.visible = false
    load()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    createDlg.saving = false
  }
}
function openEdit(row) {
  Object.assign(editDlg, { visible: true, id: row.id, title: row.title, content: row.content, status: row.status, priority: row.priority, assignee: row.assignee || '', resolution: row.resolution || '', saving: false })
}
async function submitEdit() {
  editDlg.saving = true
  try {
    await api(`/api/tickets/${editDlg.id}`, { method: 'PATCH', body: { title: editDlg.title, content: editDlg.content, status: editDlg.status, priority: editDlg.priority, assignee: editDlg.assignee, resolution: editDlg.resolution } })
    ElMessage.success('工单已更新')
    editDlg.visible = false
    load()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    editDlg.saving = false
  }
}
onMounted(load)
</script>
