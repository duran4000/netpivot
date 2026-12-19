<template>
  <div class="page">
    <div class="page-header">
      <div>
        <h2 class="page-title">资产盘点</h2>
        <div class="page-subtitle">来源于已解析快照的设备版本、型号、序列号与运行时间</div>
      </div>
      <div class="toolbar-row">
        <el-select v-model="network" placeholder="全部网络" clearable style="width: 170px" @change="load">
          <el-option v-for="n in networks" :key="n.network" :label="n.network" :value="n.network" />
        </el-select>
        <el-input v-model="keyword" placeholder="搜索 IP / 主机名 / 型号" clearable style="width: 220px">
          <template #prefix><el-icon><Search /></el-icon></template>
        </el-input>
        <el-button :icon="Refresh" @click="load">刷新</el-button>
        <el-button type="primary" plain :icon="Download" @click="exportCsv">导出 CSV</el-button>
      </div>
    </div>

    <div class="stat-grid" style="margin-bottom: 14px">
      <div class="stat-card">
        <div class="stat-label">设备总数</div>
        <div class="stat-value">{{ data.total }}</div>
        <div class="stat-hint">来源于已解析快照</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">覆盖网络</div>
        <div class="stat-value">{{ Object.keys(data.networks || {}).length }}</div>
        <div class="stat-hint">{{ Object.keys(data.networks || {}).join('、') || '-' }}</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">设备型号数量</div>
        <div class="stat-value">{{ Object.keys(data.models || {}).length }}</div>
        <div class="stat-hint">按型号去重统计</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">厂商分布</div>
        <div class="vendor-list">
          <el-tag v-for="(count, name) in data.vendors" :key="name" size="small" effect="plain" style="margin: 3px 5px 0 0">
            {{ vendorLabel(name) }}: {{ count }}
          </el-tag>
          <span v-if="!Object.keys(data.vendors || {}).length" class="muted">暂无数据</span>
        </div>
      </div>
    </div>

    <div class="card card-pad">
      <div class="card-head" style="margin-bottom: 10px">
        <div class="card-title">
          设备清单
          <el-tag size="small" type="info">{{ filtered.length }} / {{ data.total }} 台</el-tag>
        </div>
        <span class="muted">点击右上角「导出 CSV」可按当前筛选结果导出</span>
      </div>
      <el-table v-if="filtered.length" :data="filtered" size="small" v-loading="loading" max-height="calc(100vh - 360px)">
        <el-table-column prop="network_name" label="网络" width="100" />
        <el-table-column prop="device_ip" label="IP 地址" width="136" />
        <el-table-column prop="hostname" label="主机名" min-width="180" show-overflow-tooltip />
        <el-table-column prop="vendor" label="厂商" width="96">
          <template #default="{ row }">{{ vendorLabel(row.vendor) }}</template>
        </el-table-column>
        <el-table-column prop="model" label="型号" min-width="145" show-overflow-tooltip />
        <el-table-column prop="software_version" label="软件版本" min-width="165" show-overflow-tooltip />
        <el-table-column label="序列号" min-width="125">
          <template #default="{ row }">{{ row.serial_number || '-' }}</template>
        </el-table-column>
        <el-table-column prop="uptime" label="运行时间" min-width="180" show-overflow-tooltip />
        <el-table-column prop="updated_at" label="更新时间" width="156" fixed="right" />
      </el-table>
      <el-empty v-else-if="!loading" :description="data.total ? '没有匹配当前筛选条件的结果' : '暂无资产数据，请先解析快照'" :image-size="70">
        <el-button v-if="!data.total && isAdmin" type="primary" @click="$router.push('/snapshots')">前往快照管理</el-button>
      </el-empty>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Refresh, Search, Download } from '@element-plus/icons-vue'
import { get, qs } from '../api'
import { appState } from '../store'

const VENDOR_NAMES = {
  huawei: '华为', hikvision: '海康', h3c: 'H3C', cisco: '思科', zte: '中兴', tplink: 'TP-Link', linux: 'Linux',
}
const isAdmin = computed(() => appState.auth.user?.role === 'admin')
const networks = computed(() => appState.networks || [])
function vendorLabel(v) {
  if (!v) return '-'
  return VENDOR_NAMES[String(v).toLowerCase()] || v
}
const network = ref('')
const keyword = ref('')
const data = ref({ total: 0, vendors: {}, models: {}, networks: {}, items: [] })
const loading = ref(false)

const filtered = computed(() => {
  const k = keyword.value.trim().toLowerCase()
  const items = data.value.items || []
  if (!k) return items
  return items.filter((r) =>
    [r.device_ip, r.hostname, r.vendor, r.model, r.software_version, r.network_name]
      .some((v) => String(v || '').toLowerCase().includes(k)))
})

async function load() {
  loading.value = true
  try {
    data.value = await get(`/api/analysis/inventory${qs({ network: network.value })}`)
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

function exportCsv() {
  const rows = filtered.value
  if (!rows.length) {
    ElMessage.warning('没有可导出的数据')
    return
  }
  const headers = ['网络', 'IP', '主机名', '厂商', '型号', '软件版本', '序列号', '运行时间', '更新时间']
  const keys = ['network_name', 'device_ip', 'hostname', 'vendor', 'model', 'software_version', 'serial_number', 'uptime', 'updated_at']
  const esc = (v) => `"${String(v ?? '').replace(/"/g, '""')}"`
  const csv = '\ufeff' + [headers.map(esc).join(','), ...rows.map((r) => keys.map((k) => esc(r[k])).join(','))].join('\n')
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = `netpivot-assets-${new Date().toISOString().slice(0, 10)}.csv`
  a.click()
  URL.revokeObjectURL(a.href)
}

onMounted(load)
</script>

<style scoped>
.vendor-list {
  margin-top: 6px;
  max-height: 46px;
  overflow: auto;
  line-height: 1.4;
}
</style>
