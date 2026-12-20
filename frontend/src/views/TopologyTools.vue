<template>
  <div class="page">
    <div class="page-header">
      <div>
        <h2 class="page-title">拓扑图层与快照对比</h2>
        <div class="page-subtitle">按 VLAN 查看二层广播域覆盖的设备端口与链路；任选两次解析快照对比拓扑变化（新增/消失的节点与链路）</div>
      </div>
      <div class="toolbar-row">
        <el-button :icon="Refresh" :loading="loading" @click="refresh">刷新</el-button>
      </div>
    </div>

    <el-tabs v-model="tab" class="card card-pad">
      <el-tab-pane label="VLAN 图层" name="vlan">
        <div class="toolbar-row" style="margin-bottom: 10px">
          <span class="muted">VLAN ID</span>
          <el-input-number v-model="vlanId" :min="1" :max="4094" />
          <el-button type="primary" :loading="vlanLoading" @click="loadVlan">查看 VLAN 平面</el-button>
        </div>
        <template v-if="vlan">
          <div class="stat-grid" style="margin-bottom: 12px">
            <div class="stat-card"><div class="stat-label">覆盖设备</div><div class="stat-value">{{ vlan.device_count }}</div></div>
            <div class="stat-card"><div class="stat-label">承载端口</div><div class="stat-value">{{ vlan.port_count }}</div></div>
            <div class="stat-card"><div class="stat-label">相关链路</div><div class="stat-value">{{ vlan.edge_count }}</div></div>
            <div class="stat-card"><div class="stat-label">接入 MAC 数</div><div class="stat-value">{{ vlan.terminal_count }}</div></div>
          </div>
          <el-table :data="vlan.devices" size="small" style="margin-bottom: 10px">
            <el-table-column prop="hostname" label="设备" min-width="160" />
            <el-table-column prop="ip" label="IP" width="140" />
            <el-table-column label="承载 VLAN {{ vlan.vlan }} 的端口" min-width="360">
              <template #default="{ row }">
                <div v-for="p in row.ports" :key="p.name" class="port-line">
                  <span class="mono">{{ p.name }}</span>
                  <el-tag size="small" effect="plain" type="info">{{ p.mode || '-' }}</el-tag>
                  <el-tag size="small" effect="plain" :type="p.status === 'up' ? 'success' : 'info'">{{ p.status || '-' }}</el-tag>
                  <span class="muted">VLAN: {{ p.vlan || '-' }}</span>
                  <span v-if="p.mac_count" class="muted">· MAC {{ p.mac_count }}</span>
                </div>
              </template>
            </el-table-column>
          </el-table>
          <div class="card card-pad">
            <div class="card-title" style="margin-bottom: 8px">VLAN {{ vlan.vlan }} 相关链路（{{ vlan.edge_count }}）</div>
            <el-table v-if="vlan.edges.length" :data="vlan.edges" size="small" max-height="300">
              <el-table-column label="源设备" min-width="160"><template #default="{ row }">{{ row.sourceIp || row.source }}</template></el-table-column>
              <el-table-column label="源端口" min-width="160"><template #default="{ row }"><span class="mono">{{ row.sourcePort || '-' }}</span></template></el-table-column>
              <el-table-column label="对端端口" min-width="160"><template #default="{ row }"><span class="mono">{{ row.targetPort || '-' }}</span></template></el-table-column>
              <el-table-column label="目标设备" min-width="160"><template #default="{ row }">{{ row.targetIp || row.target }}</template></el-table-column>
            </el-table>
            <span v-else class="muted">暂无链路数据</span>
          </div>
        </template>
        <el-empty v-else description="输入 VLAN ID 后查看该 VLAN 的二层覆盖情况" :image-size="60" />
      </el-tab-pane>

      <el-tab-pane label="快照对比" name="compare">
        <div class="toolbar-row" style="margin-bottom: 10px">
          <span class="muted">基准快照</span>
          <el-select v-model="fromRun" style="width: 260px" placeholder="选择基准解析批次">
            <el-option v-for="r in runs" :key="r.id" :label="runLabel(r)" :value="r.id" />
          </el-select>
          <span class="muted">对比快照</span>
          <el-select v-model="toRun" style="width: 260px" placeholder="选择对比解析批次">
            <el-option v-for="r in runs" :key="r.id" :label="runLabel(r)" :value="r.id" />
          </el-select>
          <el-button type="primary" :loading="cmpLoading" :disabled="!fromRun || !toRun" @click="doCompare">对比</el-button>
        </div>
        <div v-if="cmp" class="compare-wrap">
          <div class="stat-grid" style="margin-bottom: 12px">
            <div class="stat-card"><div class="stat-label">新增设备</div><div class="stat-value">{{ cmp.stats.nodes_added }}</div><div class="stat-hint">基准 {{ cmp.stats.from_nodes }} → {{ cmp.stats.to_nodes }} 台</div></div>
            <div class="stat-card"><div class="stat-label">消失设备</div><div class="stat-value">{{ cmp.stats.nodes_removed }}</div></div>
            <div class="stat-card"><div class="stat-label">新增链路</div><div class="stat-value">{{ cmp.stats.edges_added }}</div><div class="stat-hint">基准 {{ cmp.stats.from_edges }} → {{ cmp.stats.to_edges }} 条</div></div>
            <div class="stat-card"><div class="stat-label">消失链路</div><div class="stat-value">{{ cmp.stats.edges_removed }}</div></div>
          </div>
          <div class="cmp-grid">
            <div class="card card-pad">
              <div class="card-title" style="margin-bottom: 6px">新增节点</div>
              <div v-for="n in cmp.diff.nodes_added" :key="n.label" class="diff-item add">{{ n.label }} <span class="muted">{{ n.ip }}</span></div>
              <span v-if="!cmp.diff.nodes_added.length" class="muted">无</span>
            </div>
            <div class="card card-pad">
              <div class="card-title" style="margin-bottom: 6px">消失节点</div>
              <div v-for="n in cmp.diff.nodes_removed" :key="n.label" class="diff-item del">{{ n.label }} <span class="muted">{{ n.ip }}</span></div>
              <span v-if="!cmp.diff.nodes_removed.length" class="muted">无</span>
            </div>
            <div class="card card-pad">
              <div class="card-title" style="margin-bottom: 6px">新增链路</div>
              <div v-for="(e, i) in cmp.diff.edges_added" :key="i" class="diff-item add">{{ e.src }} ⇄ {{ e.dst }} <span class="muted">×{{ e.count }}</span></div>
              <span v-if="!cmp.diff.edges_added.length" class="muted">无</span>
            </div>
            <div class="card card-pad">
              <div class="card-title" style="margin-bottom: 6px">消失链路</div>
              <div v-for="(e, i) in cmp.diff.edges_removed" :key="i" class="diff-item del">{{ e.src }} ⇄ {{ e.dst }} <span class="muted">×{{ e.count }}</span></div>
              <span v-if="!cmp.diff.edges_removed.length" class="muted">无</span>
            </div>
          </div>
        </div>
        <el-empty v-else description="选择两个不同解析批次后对比拓扑变化（每个解析批次都会保存拓扑快照）" :image-size="60" />
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { Refresh } from '@element-plus/icons-vue'
import { get, qs } from '../api'
import { appState } from '../store'

const network = computed(() => appState.currentNetwork || '')
const loading = ref(false)
const tab = ref('vlan')
const vlanId = ref(1)
const vlanLoading = ref(false)
const vlan = ref(null)
const runs = ref([])
const fromRun = ref(null)
const toRun = ref(null)
const cmpLoading = ref(false)
const cmp = ref(null)

const runLabel = (r) => `#${r.id} · ${r.started_at || '-'} · ${r.success || 0}/${r.devices || 0} 台`

async function loadVlan() {
  if (!network.value) return ElMessage.warning('请先选择网络')
  vlanLoading.value = true
  try {
    vlan.value = await get(`/api/topology/${encodeURIComponent(network.value)}/layers/vlan${qs({ vlan_id: vlanId.value })}`)
  } catch (e) {
    ElMessage.error(e.message)
    vlan.value = null
  } finally {
    vlanLoading.value = false
  }
}
async function loadRuns() {
  if (!network.value) return
  try {
    const res = await get(`/api/topology/${encodeURIComponent(network.value)}/snapshots${qs({ limit: 40 })}`)
    runs.value = res.runs || []
    if (runs.value.length >= 2) {
      toRun.value = runs.value[0].id
      fromRun.value = runs.value[1].id
    }
  } catch (e) {
    ElMessage.error(e.message)
  }
}
async function doCompare() {
  cmpLoading.value = true
  cmp.value = null
  try {
    cmp.value = await get(`/api/topology/${encodeURIComponent(network.value)}/compare${qs({ from_run: fromRun.value, to_run: toRun.value })}`)
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    cmpLoading.value = false
  }
}
async function refresh() {
  loading.value = true
  try {
    vlan.value = null
    cmp.value = null
    await loadRuns()
    if (network.value && tab.value === 'vlan') await loadVlan()
  } finally {
    loading.value = false
  }
}
watch(network, () => {
  vlan.value = null
  cmp.value = null
  loadRuns()
})
onMounted(refresh)
</script>

<style scoped>
.port-line { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; line-height: 1.9; }
.compare-wrap { padding-bottom: 6px; }
.cmp-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 10px; }
.diff-item { font-size: 13px; line-height: 1.8; }
.diff-item.add { color: #15803d; }
.diff-item.del { color: #b91c1c; }
</style>
