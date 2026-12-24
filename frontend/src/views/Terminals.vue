<template>
  <div class="page" :class="{ 'embedded-page': props.embedded }">
    <div v-if="!props.embedded" class="page-header">
      <div>
        <h2 class="page-title">终端画像</h2>
        <div class="page-subtitle">IP-MAC-交换机端口四位一体台账，识别 OUI 厂商、终端类型与异常（IP 冲突、未登记、绑定不一致、随机 MAC、多接入点）</div>
      </div>
      <div class="toolbar-row">
        <el-button :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
      </div>
    </div>

    <div class="stat-grid" style="margin-bottom: 12px">
      <div class="stat-card"><div class="stat-label">终端总数</div><div class="stat-value">{{ data.summary?.total || 0 }}</div><div class="stat-hint">按 MAC 去重</div></div>
      <div class="stat-card"><div class="stat-label">异常终端</div><div class="stat-value">{{ data.summary?.with_anomaly || 0 }}</div><div class="stat-hint">存在至少一项异常</div></div>
      <div class="stat-card"><div class="stat-label">IP 冲突</div><div class="stat-value">{{ anomalyCount('ip_conflict') }}</div><div class="stat-hint">同一 IP 对应多 MAC</div></div>
      <div class="stat-card"><div class="stat-label">未登记 IP</div><div class="stat-value">{{ anomalyCount('unregistered_ip') }}</div><div class="stat-hint">IPAM 无记录</div></div>
      <div class="stat-card"><div class="stat-label">绑定不一致</div><div class="stat-value">{{ anomalyCount('ipam_mac_mismatch') }}</div><div class="stat-hint">与 IPAM 绑定 MAC 不符</div></div>
    </div>

    <load-error :message="loadError" @retry="load" />

    <div class="card card-pad">
      <div class="toolbar-row" style="margin-bottom: 10px">
        <el-select v-model="network" placeholder="全部网络" clearable style="width: 180px" @change="load">
          <el-option v-for="n in networks" :key="n.network" :label="n.network" :value="n.network" />
        </el-select>
        <recent-search-input v-model="keyword" history-key="terminals.keyword" placeholder="搜索 MAC / IP / 主机名 / 交换机 / 端口 / 责任人" clearable style="width: 300px" @keyup.enter="reloadPage" @select="reloadPage()">
          <template #prefix><el-icon><Search /></el-icon></template>
        </recent-search-input>
        <el-checkbox v-model="onlyAnomaly" @change="reloadPage">仅看异常终端</el-checkbox>
        <el-button type="primary" plain @click="reloadPage">查询</el-button>
        <span class="muted">共 {{ data.total || 0 }} 条</span>
      </div>
      <el-table :data="data.items || []" size="small" v-loading="loading" :max-height="props.embedded ? 'calc(100vh - 460px)' : 'calc(100vh - 380px)'">
        <el-table-column label="IP" width="135">
          <template #default="{ row }"><span class="mono">{{ row.ip || '-' }}</span></template>
        </el-table-column>
        <el-table-column label="MAC" width="150">
          <template #default="{ row }"><span class="mono">{{ row.mac_display }}</span></template>
        </el-table-column>
        <el-table-column label="主机名" min-width="150" show-overflow-tooltip>
          <template #default="{ row }">
            <span>{{ row.hostname || '-' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="责任人" width="84" show-overflow-tooltip>
          <template #default="{ row }">
            <span v-if="row.owner">{{ row.owner }}</span>
            <span v-else class="muted">-</span>
          </template>
        </el-table-column>
        <el-table-column label="厂商" width="96" show-overflow-tooltip>
          <template #default="{ row }">
            <span v-if="row.vendor">{{ row.vendor }}</span>
            <span v-else class="muted">-</span>
          </template>
        </el-table-column>
        <el-table-column label="类型" width="100" show-overflow-tooltip>
          <template #default="{ row }">
            <span>{{ row.kind || '-' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="接入设备" min-width="120" show-overflow-tooltip>
          <template #default="{ row }">
            <span v-if="row.switch_ip">{{ row.switch_name || row.switch_ip }}</span>
            <span v-else class="muted">未定位</span>
          </template>
        </el-table-column>
        <el-table-column label="端口" min-width="90" show-overflow-tooltip>
          <template #default="{ row }">
            <span v-if="row.switch_ip" class="mono">{{ shortPort(row.interface) || '-' }}</span>
            <span v-else class="muted">-</span>
          </template>
        </el-table-column>
        <el-table-column label="VLAN" min-width="70" show-overflow-tooltip>
          <template #default="{ row }">
            <span v-if="row.switch_ip">{{ row.vlan || '-' }}</span>
            <span v-else class="muted">-</span>
          </template>
        </el-table-column>
        <el-table-column label="IPAM 状态" width="100">
          <template #default="{ row }">
            <el-tag size="small" effect="plain" :type="row.ipam_status === 'allocated' ? 'success' : row.ipam_status === 'observed' ? 'info' : 'warning'">{{ row.ipam_status || '-' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="异常" min-width="240">
          <template #default="{ row }">
            <el-tag v-for="a in row.anomalies" :key="a.key" size="small" :type="a.severity === 'critical' ? 'danger' : a.severity === 'warning' ? 'warning' : 'info'" effect="plain" style="margin: 2px 4px 2px 0">{{ a.label }}</el-tag>
            <span v-if="!row.anomalies.length" class="muted">正常</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="86" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="goTrack(row)">追踪</el-button>
          </template>
        </el-table-column>
      </el-table>
      <div class="toolbar-row" style="justify-content: flex-end; margin-top: 10px">
        <el-pagination
          background layout="prev, pager, next, total" :total="data.total || 0"
          :page-size="pageSize" :current-page="page" @current-change="onPage" />
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Refresh, Search } from '@element-plus/icons-vue'
import { get, qs, shortPort } from '../api'
import { appState } from '../store'

const props = defineProps({
  embedded: { type: Boolean, default: false },
})
const router = useRouter()
const networks = computed(() => appState.networks || [])
const network = ref('')
const keyword = ref('')
const onlyAnomaly = ref(false)
const page = ref(1)
const pageSize = 100
const loading = ref(false)
const loadError = ref('')
const data = ref({ items: [], total: 0, summary: {} })

function anomalyCount(key) {
  return data.value.summary?.anomaly_counts?.[key] || 0
}

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    data.value = await get(`/api/terminals${qs({
      network: network.value, q: keyword.value.trim(),
      only_anomaly: onlyAnomaly.value ? 1 : '', page: page.value, page_size: pageSize,
    })}`)
  } catch (e) {
    loadError.value = e.message || '加载失败'
  } finally {
    loading.value = false
  }
}
function reloadPage() {
  page.value = 1
  load()
}
function onPage(p) {
  page.value = p
  load()
}
function goTrack(row) {
  const q = row.ip || row.mac_display || row.mac || ''
  if (!q) return
  router.push({ path: '/terminal', query: { q, ...(network.value ? { network: network.value } : {}) } })
}
onMounted(load)
</script>

<style scoped>
.embedded-page {
  padding: 0;
  height: auto;
  overflow: visible;
}
</style>
