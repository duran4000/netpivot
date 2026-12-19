<template>
  <div class="page audit-page">
    <div class="page-header">
      <div>
        <h2 class="page-title">操作审计</h2>
        <div class="page-subtitle">记录登录、用户审批、IPAM 变更、网络申请审批、配置修改、告警处理与系统维护等关键操作</div>
      </div>
      <div class="page-actions">
        <el-button :icon="Download" @click="exportCsv">导出当前页 CSV</el-button>
        <el-button :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
      </div>
    </div>

    <div class="toolbar-row filter-row card card-pad">
      <el-select v-model="filters.action" placeholder="全部动作" clearable filterable style="width: 170px" @change="onFilter">
        <el-option v-for="a in actions" :key="a" :label="a" :value="a" />
      </el-select>
      <el-input v-model="filters.username" placeholder="操作人" clearable style="width: 140px" @keyup.enter="onFilter" @clear="onFilter" />
      <el-input v-model="filters.q" placeholder="搜索目标 / 详情 / 动作" clearable style="width: 220px" @keyup.enter="onFilter" @clear="onFilter">
        <template #prefix><el-icon><Search /></el-icon></template>
      </el-input>
      <el-date-picker
        v-model="dateRange"
        type="daterange"
        value-format="YYYY-MM-DD"
        start-placeholder="开始日期"
        end-placeholder="结束日期"
        style="width: 240px"
        @change="onFilter"
      />
      <el-button size="small" @click="onFilter">查询</el-button>
      <div class="flex1"></div>
      <span class="muted">共 {{ total }} 条记录</span>
    </div>

    <div class="card card-pad">
      <el-table v-if="items.length" :data="items" size="small" v-loading="loading" stripe>
        <el-table-column prop="ts" label="时间" width="156" />
        <el-table-column label="操作人" width="132">
          <template #default="{ row }">
            <span>{{ row.username || '-' }}</span>
            <el-tag v-if="row.role" size="small" type="info" effect="plain" style="margin-left: 4px">{{ roleLabel(row.role) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="动作" width="132">
          <template #default="{ row }">
            <el-tag size="small" :type="actionType(row.action)" effect="light">{{ row.action }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="target" label="对象" min-width="170" show-overflow-tooltip />
        <el-table-column prop="detail" label="详情" min-width="280" show-overflow-tooltip />
        <el-table-column prop="ip" label="来源 IP" width="120" />
      </el-table>
      <el-empty v-else-if="!loading" description="暂无审计记录" :image-size="66" />
      <div v-if="total > pageSize" class="pager-row">
        <el-pagination
          v-model:current-page="page"
          :page-size="pageSize"
          :total="total"
          layout="prev, pager, next, total"
          background
          @current-change="load"
        />
      </div>
    </div>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Refresh, Search, Download } from '@element-plus/icons-vue'
import { get, qs } from '../api'

const items = ref([])
const actions = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = 30
const loading = ref(false)
const dateRange = ref([])
const filters = reactive({ action: '', username: '', q: '' })

const ROLE_LABELS = { admin: '管理员', maintainer: '维护人员', requester: '申请人员' }
function roleLabel(r) {
  return ROLE_LABELS[r] || r
}
function actionType(action) {
  if (/失败|删除|清空|重置/.test(action)) return 'danger'
  if (/审批|确认|关闭/.test(action)) return 'warning'
  if (/登录|退出/.test(action)) return 'info'
  return 'primary'
}

async function load() {
  loading.value = true
  try {
    const res = await get(`/api/audit${qs({
      action: filters.action, username: filters.username, q: filters.q,
      start: dateRange.value?.[0] || '', end: dateRange.value?.[1] || '',
      page: page.value, page_size: pageSize,
    })}`)
    items.value = res.items || []
    total.value = res.total || 0
    actions.value = res.actions || []
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

function onFilter() {
  page.value = 1
  load()
}

function exportCsv() {
  if (!items.value.length) {
    ElMessage.warning('当前页没有可导出的记录')
    return
  }
  const headers = ['时间', '操作人', '角色', '动作', '对象', '详情', '来源IP']
  const rows = items.value.map((r) => [r.ts, r.username, roleLabel(r.role), r.action, r.target, r.detail, r.ip])
  const esc = (v) => `"${String(v ?? '').replace(/"/g, '""')}"`
  const csv = '\ufeff' + [headers, ...rows].map((r) => r.map(esc).join(',')).join('\n')
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `netpivot-audit-${new Date().toISOString().slice(0, 10)}.csv`
  a.click()
  URL.revokeObjectURL(url)
}

onMounted(load)
</script>

<style scoped>
.audit-page {
  overflow: auto;
}
.filter-row {
  margin-bottom: 12px;
  padding: 10px 14px;
}
.pager-row {
  display: flex;
  justify-content: flex-end;
  margin-top: 12px;
}
</style>
