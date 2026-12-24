<template>
  <div class="page">
    <div class="page-header">
      <div>
        <h2 class="page-title">配置治理</h2>
        <div class="page-subtitle">配置基线合规检查、配置全文搜索与快照版本差异对比</div>
      </div>
      <div class="toolbar-row">
        <el-button @click="goChanges">查看变更记录</el-button>
        <el-button :icon="Refresh" :loading="loading" @click="loadCompliance">刷新</el-button>
      </div>
    </div>

    <el-tabs v-model="tab" class="card card-pad">
      <el-tab-pane label="基线合规检查" name="compliance">
        <div class="stat-grid" style="margin-bottom: 12px">
          <div class="stat-card"><div class="stat-label">已检查设备</div><div class="stat-value">{{ comp.summary.devices }}</div><div class="stat-hint">当前网络</div></div>
          <div class="stat-card"><div class="stat-label">平均得分</div><div class="stat-value">{{ comp.summary.average_score }}</div><div class="stat-hint">满分 100</div></div>
          <div class="stat-card"><div class="stat-label">合规设备（≥80 分）</div><div class="stat-value">{{ comp.summary.compliant }}</div><div class="stat-hint">共 {{ comp.summary.devices }} 台</div></div>
          <div class="stat-card"><div class="stat-label">违规项</div><div class="stat-value">{{ comp.summary.violations }}</div><div class="stat-hint">规则 {{ comp.rules.length }} 条</div></div>
        </div>
        <div class="toolbar-row" style="margin-bottom: 10px">
          <recent-search-input v-model="compKeyword" history-key="config.compliance" placeholder="过滤 IP / 主机名" clearable style="width: 220px" />
          <span class="muted">基线规则：</span>
          <el-tag v-for="r in comp.rules" :key="r.key" size="small" :type="r.severity === 'critical' ? 'danger' : r.severity === 'warning' ? 'warning' : 'info'" effect="plain" :title="r.hint">{{ r.label }}</el-tag>
        </div>
        <el-table :data="filteredDevices" size="small" v-loading="loading" max-height="calc(100vh - 400px)">
          <el-table-column type="expand">
            <template #default="{ row }">
              <div v-if="row.violations.length" class="viol-list">
                <div v-for="v in row.violations" :key="v.key" class="viol-item">
                  <el-tag size="small" :type="v.severity === 'critical' ? 'danger' : 'warning'" effect="dark">{{ v.severity === 'critical' ? '严重' : v.severity === 'warning' ? '告警' : '提示' }}</el-tag>
                  <b>{{ v.label }}</b>
                  <span class="muted">{{ v.hint }}</span>
                </div>
              </div>
              <div v-else class="muted" style="padding: 8px 16px">全部基线规则通过</div>
            </template>
          </el-table-column>
          <el-table-column prop="network_name" label="网络" width="110" />
          <el-table-column prop="device_ip" label="IP" width="130" />
          <el-table-column prop="hostname" label="主机名" min-width="170" show-overflow-tooltip />
          <el-table-column prop="vendor" label="厂商" width="90" />
          <el-table-column label="得分" width="160">
            <template #default="{ row }">
              <el-progress :percentage="row.score" :status="row.score >= 80 ? 'success' : row.score >= 60 ? 'warning' : 'exception'" :stroke-width="10" />
            </template>
          </el-table-column>
          <el-table-column label="违规数" width="90">
            <template #default="{ row }">
              <el-tag v-if="row.violations.length" size="small" type="danger" effect="plain">{{ row.violations.length }}</el-tag>
              <el-tag v-else size="small" type="success" effect="plain">通过</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="config_lines" label="配置行数" width="90" />
          <el-table-column prop="updated_at" label="解析时间" width="160" />
        </el-table>
        <el-empty v-if="!loading && !comp.devices.length" description="暂无设备配置数据，请先采集并解析快照" :image-size="60" />
      </el-tab-pane>

      <el-tab-pane label="配置全文搜索" name="search">
        <div class="toolbar-row" style="margin-bottom: 10px">
          <recent-search-input v-model="searchQ" history-key="config.search" placeholder="输入配置关键字，例如 vlan 1288 / acl 3000 / ip route-static（至少 2 个字符）" clearable style="width: 480px" @keyup.enter="doSearch" @select="doSearch()">
            <template #prefix><el-icon><Search /></el-icon></template>
          </recent-search-input>
          <el-button type="primary" :loading="searching" @click="doSearch">搜索</el-button>
          <span class="muted" v-if="searched">共匹配 {{ searchResult.total }} 行{{ searchResult.truncated ? '（仅显示前 ' + searchResult.items.length + ' 行）' : '' }}</span>
        </div>
        <el-table :data="searchResult.items" size="small" max-height="calc(100vh - 360px)">
          <el-table-column prop="network_name" label="网络" width="100" />
          <el-table-column prop="device_ip" label="设备 IP" width="130" />
          <el-table-column prop="hostname" label="主机名" min-width="160" show-overflow-tooltip />
          <el-table-column prop="line_no" label="行号" width="70" />
          <el-table-column label="匹配行" min-width="360" show-overflow-tooltip>
            <template #default="{ row }"><span class="mono">{{ row.line }}</span></template>
          </el-table-column>
        </el-table>
        <el-empty v-if="searched && !searchResult.items.length" description="未找到匹配的配置内容" :image-size="60" />
      </el-tab-pane>

      <el-tab-pane label="配置版本对比" name="versions">
        <div class="toolbar-row" style="margin-bottom: 10px">
          <recent-search-input v-model="verIp" history-key="config.versionIp" placeholder="设备 IP，例如 172.31.9.11" clearable style="width: 220px" @select="loadVersions()" />
          <el-button type="primary" :loading="verLoading" @click="loadVersions">读取快照版本</el-button>
          <template v-if="versions.length >= 2">
            <span class="muted">基准：</span>
            <el-select v-model="diffA" style="width: 230px"><el-option v-for="v in versions" :key="v.batch" :label="versionLabel(v)" :value="v.batch" /></el-select>
            <span class="muted">对比：</span>
            <el-select v-model="diffB" style="width: 230px"><el-option v-for="v in versions" :key="v.batch" :label="versionLabel(v)" :value="v.batch" /></el-select>
            <el-button type="primary" plain :loading="diffLoading" @click="doDiff">查看差异</el-button>
          </template>
        </div>
        <el-table v-if="versions.length" :data="versions" size="small" style="margin-bottom: 12px">
          <el-table-column prop="batch" label="快照批次" min-width="240" />
          <el-table-column prop="updated_at" label="更新时间" width="170" />
          <el-table-column prop="lines" label="配置行数" width="100" />
          <el-table-column prop="chars" label="字符数" width="100" />
        </el-table>
        <div v-if="diffResult" class="diff-wrap">
          <div class="diff-head">
            <span>基准 <b>{{ diffResult.a }}</b> → 对比 <b>{{ diffResult.b }}</b></span>
            <span class="muted">新增 {{ diffResult.added }} 行，删除 {{ diffResult.removed }} 行</span>
          </div>
          <pre class="diff-box mono"><template v-for="(ln, i) in diffResult.unified" :key="i"><span :class="diffClass(ln)">{{ ln || ' ' }}</span>
</template></pre>
          <div v-if="!diffResult.unified.length" class="muted">两个版本的配置内容完全一致</div>
        </div>
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Refresh, Search } from '@element-plus/icons-vue'
import { get, qs } from '../api'
import { appState } from '../store'

const router = useRouter()
const network = computed(() => appState.currentNetwork || '')
function goChanges() {
  router.push({ path: '/changes', query: network.value ? { network: network.value } : {} })
}
const tab = ref('compliance')
const loading = ref(false)
const compKeyword = ref('')
const comp = reactive({ rules: [], devices: [], summary: {} })

const filteredDevices = computed(() => {
  const k = compKeyword.value.trim().toLowerCase()
  if (!k) return comp.devices || []
  return (comp.devices || []).filter((d) => `${d.device_ip || ''} ${d.hostname || ''} ${d.network_name || ''}`.toLowerCase().includes(k))
})

async function loadCompliance() {
  loading.value = true
  try {
    const res = await get(`/api/config/compliance${qs({ network: network.value, q: '' })}`)
    comp.rules = res.rules || []
    comp.devices = res.devices || []
    comp.summary = res.summary || {}
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

const searchQ = ref('')
const searching = ref(false)
const searched = ref(false)
const searchResult = reactive({ total: 0, items: [], truncated: false })
async function doSearch() {
  if (searchQ.value.trim().length < 2) return ElMessage.warning('请输入至少 2 个字符')
  searching.value = true
  try {
    const res = await get(`/api/config/search${qs({ network: network.value, q: searchQ.value.trim(), limit: 200 })}`)
    Object.assign(searchResult, res)
    searched.value = true
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    searching.value = false
  }
}

const verIp = ref('')
const verLoading = ref(false)
const versions = ref([])
const diffA = ref('')
const diffB = ref('')
const diffLoading = ref(false)
const diffResult = ref(null)
const versionLabel = (v) => `${v.batch} · ${v.lines} 行`
async function loadVersions() {
  if (!network.value) return ElMessage.warning('请先选择网络')
  if (!verIp.value.trim()) return ElMessage.warning('请输入设备 IP')
  verLoading.value = true
  diffResult.value = null
  try {
    const res = await get(`/api/config/versions${qs({ network: network.value, device_ip: verIp.value.trim() })}`)
    versions.value = res.versions || []
    if (versions.value.length >= 2) {
      diffB.value = versions.value[0].batch
      diffA.value = versions.value[1].batch
    }
    if (!versions.value.length) ElMessage.info('该设备暂无快照配置版本')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    verLoading.value = false
  }
}
async function doDiff() {
  if (!diffA.value || !diffB.value) return ElMessage.warning('请选择要对比的两个版本')
  if (diffA.value === diffB.value) return ElMessage.warning('请选择两个不同的版本')
  diffLoading.value = true
  try {
    diffResult.value = await get(`/api/config/diff${qs({ network: network.value, device_ip: verIp.value.trim(), a: diffA.value, b: diffB.value })}`)
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    diffLoading.value = false
  }
}
function diffClass(ln) {
  if (ln.startsWith('+++') || ln.startsWith('---')) return 'd-head'
  if (ln.startsWith('@@')) return 'd-hunk'
  if (ln.startsWith('+')) return 'd-add'
  if (ln.startsWith('-')) return 'd-del'
  return ''
}

watch(network, () => loadCompliance())
onMounted(loadCompliance)
</script>

<style scoped>
.viol-list { padding: 6px 16px; display: flex; flex-direction: column; gap: 6px; }
.viol-item { display: flex; align-items: center; gap: 8px; font-size: 13px; flex-wrap: wrap; }
.diff-wrap { margin-top: 6px; }
.diff-head { display: flex; justify-content: space-between; margin-bottom: 8px; font-size: 13px; }
.diff-box { max-height: 460px; overflow: auto; background: #0f172a0d; border: 1px solid #e5e7eb; border-radius: 8px; padding: 12px; font-size: 12px; line-height: 1.6; }
.diff-box span { display: block; white-space: pre-wrap; }
.diff-box .d-add { background: #dcfce7; color: #166534; }
.diff-box .d-del { background: #fee2e2; color: #991b1b; }
.diff-box .d-hunk { color: #1d4ed8; }
.diff-box .d-head { color: #6b7280; }
</style>
