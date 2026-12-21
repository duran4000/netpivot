<template>
  <div class="page analysis-page">
    <div class="page-header">
      <div>
        <h2 class="page-title">网络分析</h2>
        <div class="page-subtitle">基于快照数据执行路径追踪、VLAN 分布与二层图层、STP 阻塞检测、拓扑体检与故障影响评估</div>
      </div>
      <div class="toolbar-row">
        <el-select v-model="network" placeholder="选择网络" filterable style="width: 200px" @change="onNetworkChange">
          <el-option v-for="n in networks" :key="n.network" :label="`${n.network}（${n.devices} 台）`" :value="n.network" />
        </el-select>
        <el-button :icon="Refresh" :loading="loadingGraph" @click="loadNetwork">刷新拓扑</el-button>
      </div>
    </div>

    <el-tabs v-model="tab" type="border-card" class="analysis-tabs">
      <el-tab-pane label="路径追踪" name="trace">
        <div class="analysis-body">
          <div class="left-panel">
            <div class="form-block">
              <div class="field-row">
                <div class="field-col">
                  <div class="field-label">源 IP</div>
                  <el-select v-model="trace.src" filterable allow-create default-first-option placeholder="选择或输入源 IP" style="width: 100%">
                    <el-option v-for="ip in ips" :key="ip" :label="ip" :value="ip" />
                  </el-select>
                </div>
                <el-button class="swap-btn" text :icon="Sort" title="交换源与目的 IP" @click="swapTrace" />
                <div class="field-col">
                  <div class="field-label">目的 IP</div>
                  <el-select v-model="trace.dst" filterable allow-create default-first-option placeholder="选择或输入目的 IP" style="width: 100%">
                    <el-option v-for="ip in ips" :key="ip" :label="ip" :value="ip" />
                  </el-select>
                </div>
              </div>
              <div class="form-actions">
                <el-button type="primary" :loading="trace.loading" :icon="Position" @click="doTrace">开始追踪</el-button>
                <el-switch v-model="trace.focus" active-text="仅高亮路径" />
                <el-switch v-model="trace.showReverse" active-text="显示回程" />
              </div>
              <el-alert v-if="trace.message" :title="trace.message" type="warning" :closable="false" show-icon style="margin-top: 8px" />
              <el-alert v-if="trace.result?.asymmetric" type="warning" :closable="false" show-icon style="margin-top: 8px"
                title="去程与回程路径不一致（可能为非对称路由或多路径），拓扑中橙色为回程链路" />
            </div>
            <div v-if="trace.result" class="result-block">
              <div class="result-title">
                路径结果（{{ traceHops.length }} 跳）
                <span v-if="trace.src && trace.dst" class="result-sub mono">{{ trace.src }} → {{ trace.dst }}</span>
                <el-tag v-if="trace.result.ecmp_count" size="small" type="warning" style="margin-left: 6px">ECMP 备选 {{ trace.result.ecmp_count }}</el-tag>
              </div>
              <div v-if="traceHops.length" class="hop-list">
                <div v-for="h in traceHops" :key="h.step" class="hop-item"
                     :class="{ 'hop-host': h.type === 'host' }">
                  <div class="hop-head">
                    <span class="hop-step">{{ h.step }}</span>
                    <span class="hop-device">{{ h.device }}</span>
                    <el-tag size="small" :type="h.type === 'host' ? 'info' : h.type === 'router' ? 'warning' : 'primary'">
                      {{ h.type === 'host' ? '主机' : h.type === 'router' ? '路由' : '交换' }}
                    </el-tag>
                  </div>
                  <div class="hop-info mono">
                    <span v-if="h.ip">{{ h.ip }}</span>
                    <span v-if="h.mac">MAC {{ h.mac }}</span>
                  </div>
                  <div class="hop-info">
                    <span v-if="h.interface">出接口 {{ h.interface }}</span>
                    <span v-if="h.next_ingress_interface">→ 入接口 {{ h.next_ingress_interface }}</span>
                    <el-tag v-if="h.status" size="small" type="plain" style="margin-left: 4px">{{ h.status }}</el-tag>
                  </div>
                  <div v-if="h.ecmp_alternatives?.length" class="hop-info">
                    <el-tag size="small" type="warning" effect="plain">ECMP 备选下一跳</el-tag>
                    <span v-for="alt in h.ecmp_alternatives" :key="alt.next_hop" class="mono">{{ alt.next_hop }}（{{ alt.interface || '-' }}）</span>
                  </div>
                </div>
              </div>
              <el-empty v-else description="未找到可达路径" :image-size="56" />
            </div>
            <div v-else-if="!trace.loading" class="idle-hint">
              <div class="idle-title">路径追踪说明</div>
              <div class="hint" style="margin-top: 4px">
                选择或输入源 IP 与目的 IP，系统基于已解析快照中的 ARP、MAC 表、路由表与 LLDP 逐跳推演路径，并在右侧拓扑图上高亮。可直接输入任意网段 IP 测试连通路径。
              </div>
            </div>
          </div>
          <div class="graph-panel card" v-loading="loadingGraph">
            <div class="graph-hint">拓扑图与左侧分析结果联动高亮</div>
            <TopologyGraph
              v-if="traceView.graph && tab === 'trace'"
              ref="graphRef"
              :graph="traceView.graph"
              :show-ids="traceView.showIds"
              :highlights="currentHighlights"
              :focus="currentFocus"
              :layout="graphLayout"
              :flow="Boolean(trace.result?.found)"
            />
            <el-empty v-else-if="!graph" description="请选择网络" />
          </div>
        </div>
      </el-tab-pane>

      <el-tab-pane label="VLAN 分布" name="vlan">
        <div class="analysis-body">
          <div class="left-panel wider">
            <div class="form-block">
              <div class="field-label">VLAN ID</div>
              <div class="toolbar-row">
                <el-input-number v-model="vlanInput.id" :min="1" :max="4094" style="width: 160px" />
                <el-button type="primary" :loading="vlan.loading" @click="doVlan">生成分布</el-button>
              </div>
              <div class="hint">解析接口配置中的 access / trunk / hybrid VLAN（含范围），匹配设备与接口；同时汇总该 VLAN 的二层图层覆盖（承载端口、相关链路与接入 MAC 数）。</div>
            </div>
            <div v-if="vlan.result" class="result-block">
              <div class="result-title">VLAN {{ vlan.result.vlan }}：{{ vlan.result.devices.length }} 台设备，{{ vlan.result.links.length }} 个接口</div>
              <el-table v-if="vlan.result.links.length" :data="vlan.result.links" size="small" max-height="420">
                <el-table-column prop="device" label="设备" min-width="140" show-overflow-tooltip />
                <el-table-column prop="interface" label="接口" min-width="100" />
                <el-table-column prop="mode" label="模式" width="70" />
                <el-table-column prop="vlan" label="VLAN 配置" min-width="110" show-overflow-tooltip />
              </el-table>
              <el-empty v-else :description="`未找到使用 VLAN ${vlan.result.vlan} 的接口`" :image-size="56" />
              <template v-if="vlan.layer">
                <div class="result-title" style="margin-top: 12px">二层图层覆盖（VLAN {{ vlan.layer.vlan }}）</div>
                <div class="audit-summary vlan-stats">
                  <div class="audit-stat">
                    <div class="audit-num">{{ vlan.layer.device_count }}</div>
                    <div class="audit-name">覆盖设备</div>
                  </div>
                  <div class="audit-stat">
                    <div class="audit-num">{{ vlan.layer.port_count }}</div>
                    <div class="audit-name">承载端口</div>
                  </div>
                  <div class="audit-stat">
                    <div class="audit-num">{{ vlan.layer.edge_count }}</div>
                    <div class="audit-name">相关链路</div>
                  </div>
                  <div class="audit-stat">
                    <div class="audit-num">{{ vlan.layer.terminal_count }}</div>
                    <div class="audit-name">接入 MAC</div>
                  </div>
                </div>
                <el-table v-if="vlan.layer.devices.length" :data="vlan.layer.devices" size="small" max-height="220" style="margin-bottom: 10px">
                  <el-table-column label="设备" min-width="150" show-overflow-tooltip>
                    <template #default="{ row }">
                      <div>{{ row.hostname }}</div>
                      <div class="mono muted" style="font-size: 11px">{{ row.ip }}</div>
                    </template>
                  </el-table-column>
                  <el-table-column label="承载端口" min-width="250">
                    <template #default="{ row }">
                      <div v-for="p in row.ports" :key="p.name" class="port-line">
                        <span class="mono">{{ p.name }}</span>
                        <el-tag size="small" effect="plain" :type="p.status === 'up' ? 'success' : 'info'">{{ p.status || '-' }}</el-tag>
                        <span class="muted">{{ p.mode || '-' }} · VLAN {{ p.vlan || '-' }}<template v-if="p.mac_count"> · MAC {{ p.mac_count }}</template></span>
                      </div>
                    </template>
                  </el-table-column>
                </el-table>
                <span v-else class="muted">该 VLAN 暂无承载端口</span>
                <div class="result-title" style="margin-top: 10px">相关链路（{{ vlan.layer.edge_count }}）</div>
                <el-table v-if="vlan.layer.edges.length" :data="vlan.layer.edges" size="small" max-height="200">
                  <el-table-column label="源设备" min-width="120" show-overflow-tooltip>
                    <template #default="{ row }">{{ row.sourceIp || row.source }}</template>
                  </el-table-column>
                  <el-table-column label="源端口" min-width="110" show-overflow-tooltip>
                    <template #default="{ row }"><span class="mono">{{ row.sourcePort || '-' }}</span></template>
                  </el-table-column>
                  <el-table-column label="目标端口" min-width="110" show-overflow-tooltip>
                    <template #default="{ row }"><span class="mono">{{ row.targetPort || '-' }}</span></template>
                  </el-table-column>
                  <el-table-column label="目标设备" min-width="120" show-overflow-tooltip>
                    <template #default="{ row }">{{ row.targetIp || row.target }}</template>
                  </el-table-column>
                </el-table>
                <span v-else class="muted">暂无链路数据</span>
              </template>
            </div>
            <div v-else-if="!vlan.loading" class="idle-hint">
              <div class="idle-title">VLAN 分布与图层说明</div>
              <div class="hint" style="margin-top: 4px">输入 VLAN ID 后生成接口分布与二层图层覆盖（承载端口、相关链路、接入 MAC 数），右侧拓扑会高亮该 VLAN 涉及的所有设备。</div>
            </div>
          </div>
          <div class="graph-panel card" v-loading="loadingGraph">
            <div class="graph-hint">拓扑图与左侧分析结果联动高亮</div>
            <TopologyGraph v-if="graph && tab === 'vlan'" :graph="graph" :highlights="currentHighlights" :focus="currentFocus" :layout="graphLayout" />
            <el-empty v-else-if="!graph" description="请选择网络" />
          </div>
        </div>
      </el-tab-pane>

      <el-tab-pane label="STP 分析" name="stp">
        <div class="analysis-body">
          <div class="left-panel">
            <div class="form-block">
              <el-button type="primary" :loading="stp.loading" @click="loadStp">
                {{ stp.loaded ? '重新读取 STP 数据' : '读取 STP 数据并检测阻塞端口' }}
              </el-button>
              <div class="hint">需要快照中包含 STP 命令输出（全面快照模板已包含 display stp brief / show spanning-tree）。</div>
            </div>
            <div v-if="stp.loaded" class="result-block">
              <div class="result-title">
                STP 记录 {{ stp.items.length }} 条，阻塞端口 {{ stpBlocking.length }} 个
                <el-tag v-if="stpBlocking.length" size="small" type="danger" style="margin-left: 6px">存在阻塞</el-tag>
              </div>
              <el-alert v-if="stpBlocking.length" type="warning" :closable="false" show-icon style="margin-bottom: 8px"
                :title="`检测到 ${stpBlocking.length} 个阻塞端口，已在右侧拓扑高亮对应设备`" />
              <el-table :data="stp.items" size="small" max-height="420">
                <el-table-column prop="device" label="设备" min-width="150" show-overflow-tooltip />
                <el-table-column prop="interface" label="接口" min-width="110" />
                <el-table-column prop="role" label="角色" width="70" />
                <el-table-column label="状态" width="100">
                  <template #default="{ row }">
                    <el-tag size="small" :type="row.blocking ? 'danger' : 'success'">{{ row.state }}</el-tag>
                  </template>
                </el-table-column>
                <el-table-column prop="vlan" label="VLAN/MST" width="80" />
              </el-table>
              <el-empty v-if="!stp.items.length" description="未找到 STP 数据，请确认快照包含 display stp brief / show spanning-tree 输出" :image-size="56" />
            </div>
          </div>
          <div class="graph-panel card" v-loading="loadingGraph">
            <div class="graph-hint">拓扑图与左侧分析结果联动高亮</div>
            <TopologyGraph v-if="graph && tab === 'stp'" :graph="graph" :highlights="currentHighlights" :focus="currentFocus" :layout="graphLayout" />
            <el-empty v-else-if="!graph" description="请选择网络" />
          </div>
        </div>
      </el-tab-pane>

      <el-tab-pane label="拓扑体检" name="audit">
        <div class="analysis-body">
          <div class="left-panel wider">
            <div class="form-block">
              <div class="toolbar-row">
                <el-button type="primary" :loading="audit.loading" @click="loadAudit">
                  {{ audit.result ? '重新执行体检' : '执行拓扑体检' }}
                </el-button>
                <span class="hint" style="margin-top: 0">检测环路、关键节点、冗余链路与孤立设备</span>
              </div>
            </div>
            <template v-if="audit.result">
              <div class="audit-summary">
                <div v-for="s in auditStats" :key="s.key" class="audit-stat" :class="{ warn: s.warn && s.value > 0 }">
                  <div class="audit-num">{{ s.value }}</div>
                  <div class="audit-name">{{ s.label }}</div>
                </div>
              </div>
              <div class="result-title">
                发现项（{{ audit.result.findings.length }}）
                <span v-if="audit.selected" class="result-sub">已选中：{{ audit.selected.title }}，右侧展示环路端口拓扑</span>
              </div>
              <el-table v-if="audit.result.findings.length" :data="audit.result.findings" size="small" max-height="520"
                        highlight-current-row @current-change="(row) => (audit.selected = row)">
                <el-table-column label="级别" width="76">
                  <template #default="{ row }">
                    <el-tag size="small" :type="row.severity === 'warning' ? 'warning' : 'info'">
                      {{ row.severity === 'warning' ? '告警' : '提示' }}
                    </el-tag>
                  </template>
                </el-table-column>
                <el-table-column prop="title" label="类型" width="130" />
                <el-table-column prop="detail" label="详情" min-width="220" show-overflow-tooltip />
              </el-table>
              <el-empty v-else description="体检通过，未发现环路、孤立设备等问题" :image-size="56" />
            </template>
          </div>
          <div class="graph-panel card audit-graph-panel" v-loading="loadingGraph">
            <div class="audit-graph-head">
              <div class="audit-graph-title">
                <span>环路端口拓扑</span>
                <span v-if="audit.selected" class="result-sub">{{ audit.selected.title }}（{{ (audit.selected.links || []).length }} 条链路）</span>
                <span v-else class="result-sub">在左侧选择一条环路告警查看</span>
              </div>
              <el-button v-if="audit.selected" size="small" plain :icon="ArrowLeft" @click="audit.selected = null">
                返回上一级
              </el-button>
            </div>
            <div class="audit-graph-body">
              <PortTopologyX6 v-if="auditCycleGraph" :key="auditDiagramKey" :graph="auditCycleGraph" direction="LR" />
              <el-empty v-else :description="audit.selected ? '该发现项不包含链路端口信息' : '请点击左侧环路告警，查看端口连接图'" :image-size="64" />
            </div>
          </div>
        </div>
      </el-tab-pane>

      <el-tab-pane label="故障影响评估" name="impact">
        <div class="analysis-body">
          <div class="left-panel">
            <div class="form-block">
              <div class="field-label">故障影响排行与批量评估（What-if）</div>
              <div class="toolbar-row">
                <el-button type="primary" :loading="impact.loading" @click="loadImpactRanking">刷新关键节点排行</el-button>
                <span class="hint" style="margin-top: 0">评估节点失效后断开的设备范围</span>
              </div>
              <div class="hint">
                点击排行中的设备即可模拟其宕机影响，右侧拓扑红色高亮受影响节点、橙色标记故障节点。
                需要在拓扑上直接点选节点/链路做单点模拟时，请前往「网络拓扑 → 设备拓扑」。
              </div>
            </div>
            <div v-if="impact.simulation" class="result-block">
              <div class="result-title">
                模拟结果：{{ impact.simulation.target.label }}
                <el-button link size="small" type="info" style="margin-left: 6px" @click="impact.simulation = null">清除</el-button>
              </div>
              <el-alert :type="impact.simulation.summary.affected_total ? 'warning' : 'success'" :closable="false" show-icon
                :title="impact.simulation.summary.message" style="margin-bottom: 8px" />
              <div class="impact-stats">
                <div><b>{{ impact.simulation.summary.affected_total }}</b><span>受影响节点</span></div>
                <div><b>{{ impact.simulation.summary.affected_managed }}</b><span>纳管设备</span></div>
                <div><b>{{ impact.simulation.summary.affected_edges }}</b><span>影响链路</span></div>
                <div><b>{{ impact.simulation.summary.estimated_terminals }}</b><span>终端估算</span></div>
              </div>
              <div v-if="impact.simulation.affected_nodes.length" class="impact-list">
                <div v-for="n in impact.simulation.affected_nodes" :key="n.id" class="impact-row">
                  <el-tag size="small" :type="n.managed ? 'danger' : 'info'" effect="plain">{{ n.managed ? '纳管' : '未纳管' }}</el-tag>
                  <span class="mono muted">{{ n.ip || '-' }}</span>
                  <span class="ellipsis">{{ n.label }}</span>
                </div>
              </div>
              <el-empty v-else description="该节点失效不影响其他节点连通性" :image-size="46" />
            </div>
            <div v-if="impact.ranking.length" class="result-block">
              <div class="result-title">关键节点排行（前 {{ impact.ranking.length }}）</div>
              <div class="rank-list">
                <div v-for="(r, i) in impact.ranking" :key="r.id" class="rank-item" @click="simulateImpactNode(r)">
                  <span class="rank-no">{{ i + 1 }}</span>
                  <div class="rank-main">
                    <div class="rank-name">{{ r.label }}</div>
                    <div class="mono muted">{{ r.ip || '-' }} · {{ r.role }}<template v-if="r.is_core"> · 核心</template></div>
                  </div>
                  <div class="rank-val">
                    <b>{{ r.affected_managed }}</b>
                    <span>纳管受影响</span>
                  </div>
                </div>
              </div>
            </div>
            <div v-else-if="!impact.loading" class="idle-hint">
              <div class="idle-title">故障影响评估说明</div>
              <div class="hint" style="margin-top: 4px">点击「刷新关键节点排行」查看最不能宕机的设备（按失效后影响设备数排序），并模拟任意节点失效的断网范围；单点就地模拟见「网络拓扑 → 设备拓扑」。</div>
            </div>
          </div>
          <div class="graph-panel card" v-loading="loadingGraph">
            <div class="graph-hint">拓扑图与故障影响模拟联动高亮</div>
            <TopologyGraph v-if="graph && tab === 'impact'" :graph="graph" :highlights="currentHighlights" :focus="false" :layout="graphLayout" />
            <el-empty v-else-if="!graph" description="请选择网络" />
          </div>
        </div>
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Refresh, Position, Sort, ArrowLeft } from '@element-plus/icons-vue'
import TopologyGraph from '../components/TopologyGraph.vue'
import PortTopologyX6 from '../components/PortTopologyX6.vue'
import { get, qs } from '../api'
import { appState, refreshOverview, setCurrentNetwork } from '../store'

const route = useRoute()
const networks = computed(() => appState.networks || [])
const network = ref(appState.currentNetwork || '')
const tab = ref('trace')
const graph = ref(null)
const graphLayout = ref('TB')
const loadingGraph = ref(false)
const ips = ref([])
const graphRef = ref(null)

const trace = reactive({ src: '', dst: '', loading: false, focus: true, showReverse: true, result: null, message: '' })
const vlanInput = reactive({ id: 1 })
const vlan = reactive({ loading: false, result: null, layer: null })
const stp = reactive({ loading: false, loaded: false, items: [] })
const audit = reactive({ loading: false, result: null, selected: null })
const impact = reactive({ loading: false, ranking: [], simulation: null })

const traceHops = computed(() => trace.result?.hops || [])
const stpBlocking = computed(() => (stp.items || []).filter((x) => x.blocking))
const auditStats = computed(() => {
  const s = audit.result?.summary || {}
  return [
    { key: 'cycles', label: '环路', value: s.cycles || 0, warn: true },
    { key: 'articulations', label: '关键节点', value: s.articulations || 0, warn: false },
    { key: 'redundantPairs', label: '冗余链路组', value: s.redundantPairs || 0, warn: false },
    { key: 'isolated', label: '孤立设备', value: s.isolated || 0, warn: true },
    { key: 'unmanaged', label: '未纳管节点', value: s.unmanaged || 0, warn: false },
  ]
})

// 选中环路告警时，用端口拓扑组件把环路画成设备-端口连接图
const auditCycleGraph = computed(() => {
  const sel = audit.selected
  if (!sel || sel.type !== 'loop' || !(sel.links || []).length) return null
  const baseNodes = graph.value?.nodes || []
  const byLabel = new Map()
  for (const n of baseNodes) {
    if (n.label) byLabel.set(String(n.label).toLowerCase(), n)
    if (n.ip) byLabel.set(String(n.ip).toLowerCase(), n)
  }
  const nodes = []
  const idByKey = new Map()
  const edges = []
  let ei = 0
  const ensureNode = (label) => {
    const key = String(label || '').toLowerCase()
    if (idByKey.has(key)) return idByKey.get(key)
    const base = byLabel.get(key) || {}
    const id = `loop_n${nodes.length + 1}`
    idByKey.set(key, id)
    nodes.push({
      id, label: label || base.label || id, ip: base.ip || '', role: base.role || 'unknown',
      vendor: base.vendor || '', model: base.model || '', managed: true,
    })
    return id
  }
  for (const l of sel.links) {
    const source = ensureNode(l.src)
    const target = ensureNode(l.dst)
    edges.push({
      id: `loop_e${++ei}`, source, target,
      sourcePort: l.srcPort || '', targetPort: l.dstPort || '',
      mutual: true, aggregated: false, parallelIndex: 1, parallelCount: 1,
    })
  }
  return { nodes, edges }
})
const auditDiagramKey = computed(() => {
  const sel = audit.selected
  if (!sel) return ''
  return (sel.links || []).map((l) => `${l.src}:${l.srcPort}|${l.dst}:${l.dstPort}`).join(';')
})

function swapTrace() {
  const tmp = trace.src
  trace.src = trace.dst
  trace.dst = tmp
}

const currentHighlights = computed(() => {
  if (tab.value === 'trace' && trace.result) {
    const hops = traceHops.value
    const nodes = hops.map((h, i) => ({
      name: h.device, ip: h.ip,
      color: i === 0 ? '#16a34a' : i === hops.length - 1 ? '#dc2626' : '#2563eb',
    }))
    const links = hops.slice(0, -1).map((a, i) => ({
      src: a.device, dst: hops[i + 1].device, color: '#16a34a', bidirectional: true,
      srcPort: a.interface || '', dstPort: a.next_ingress_interface || hops[i + 1].ingress_interface || '',
    }))
    if (trace.showReverse && trace.result.reverse_hops?.length) {
      const pairKey = (a, b) => [a.device || a.ip || '', b.device || b.ip || ''].map((x) => String(x).toLowerCase()).sort().join('|')
      const fwdNames = new Set(hops.map((h) => h.device || h.ip))
      const fwdPairs = new Set(hops.slice(0, -1).map((a, i) => pairKey(a, hops[i + 1])))
      const rev = trace.result.reverse_hops
      for (const h of rev) {
        if (!fwdNames.has(h.device || h.ip)) nodes.push({ name: h.device, ip: h.ip, color: '#f59e0b' })
      }
      for (let i = 0; i < rev.length - 1; i++) {
        const a = rev[i]
        const b = rev[i + 1]
        if (fwdPairs.has(pairKey(a, b))) continue
        links.push({
          src: a.device, dst: b.device, color: '#f59e0b', bidirectional: true,
          srcPort: a.interface || '', dstPort: a.next_ingress_interface || b.ingress_interface || '',
        })
      }
    }
    return { nodes, links }
  }
  if (tab.value === 'vlan' && vlan.result) {
    return { nodes: (vlan.result.devices || []).map((ip) => ({ ip, color: '#f59e0b' })), links: [] }
  }
  if (tab.value === 'stp' && stp.loaded) {
    return {
      nodes: stpBlocking.value.map((x) => ({ name: x.device, ip: x.device_ip, color: '#ef4444' })),
      links: [],
    }
  }
  if (tab.value === 'audit' && audit.result) {
    const sel = audit.selected
    if (!sel) {
      return { nodes: [], links: [] }
    }
    const color = sel.severity === 'warning' ? '#f97316' : '#3b82f6'
    return {
      nodes: (sel.nodes || []).map((name) => ({ name, color })),
      links: (sel.links || []).map((l) => ({ ...l, color })),
    }
  }
  if (tab.value === 'impact' && impact.simulation) {
    const sim = impact.simulation
    const nodes = []
    const t = sim.target || {}
    if (sim.type === 'node') nodes.push({ name: t.label, ip: t.ip, color: '#f97316' })
    for (const n of sim.affected_nodes || []) nodes.push({ name: n.label, ip: n.ip, color: '#dc2626' })
    const links = []
    if (sim.type === 'edge') {
      links.push({ src: t.source_label, dst: t.target_label, color: '#dc2626', bidirectional: true })
    }
    return { nodes, links }
  }
  return null
})

// 路径追踪拓扑：把未纳管设备强制显示，并为源/目的主机（或拓扑中缺失的跳点）补充合成节点与连线
const traceView = computed(() => {
  const base = graph.value
  if (tab.value !== 'trace' || !trace.result || !base) return { graph: base, showIds: [] }
  const nodes = (base.nodes || []).map((n) => ({ ...n }))
  const edges = (base.edges || []).map((e) => ({ ...e }))
  const hops = traceHops.value
  const hopIds = []
  const forceIds = new Set()
  const findNode = (h) => {
    if (h.ip) {
      const byIp = nodes.find((n) => n.ip === h.ip)
      if (byIp) return byIp
    }
    if (h.device) return nodes.find((n) => n.label === h.device || n.id === h.device) || null
    return null
  }
  hops.forEach((h, i) => {
    let node = findNode(h)
    if (!node) {
      node = {
        id: `__trace_hop_${i}__`,
        label: h.device || h.ip || `跳点 ${i + 1}`,
        ip: h.ip || '',
        role: h.type === 'host' ? 'terminal' : 'unknown',
        managed: true,
        degree: 1,
      }
      nodes.push(node)
    } else if (!node.managed) {
      forceIds.add(node.id)
    }
    hopIds.push(node.id)
  })
  for (let i = 0; i < hops.length - 1; i++) {
    const aId = hopIds[i]
    const bId = hopIds[i + 1]
    if (!aId || !bId || aId === bId) continue
    const exists = edges.some((e) => (e.source === aId && e.target === bId) || (e.source === bId && e.target === aId))
    if (exists) continue
    edges.push({
      id: `__trace_link_${i}__`,
      source: aId,
      target: bId,
      sourcePort: hops[i].interface || '',
      targetPort: hops[i + 1].ingress_interface || '',
      mutual: false,
      aggregated: false,
      parallelCount: 1,
    })
  }
  return { graph: { ...base, nodes, edges }, showIds: [...forceIds] }
})

const currentFocus = computed(() => {
  if (tab.value === 'trace') return trace.focus
  if (tab.value === 'vlan') return true
  if (tab.value === 'stp') return false
  if (tab.value === 'audit') return false
  if (tab.value === 'impact') return false
  return false
})

async function loadNetwork() {
  if (!network.value) return
  loadingGraph.value = true
  trace.result = null
  trace.message = ''
  vlan.result = null
  vlan.layer = null
  stp.loaded = false
  stp.items = []
  audit.result = null
  audit.selected = null
  impact.ranking = []
  impact.simulation = null
  try {
    const [g, ipRes] = await Promise.all([
      get(`/api/topology/${encodeURIComponent(network.value)}`),
      get(`/api/analysis/${encodeURIComponent(network.value)}/ips`),
    ])
    graph.value = g
    ips.value = ipRes.ips || []
  } catch (e) {
    ElMessage.error(e.message)
    graph.value = null
  } finally {
    loadingGraph.value = false
  }
}

function onNetworkChange(val) {
  setCurrentNetwork(val)
  loadNetwork()
}

async function doTrace() {
  if (!network.value) return
  if (!trace.src || !trace.dst) {
    ElMessage.warning('请输入源 IP 与目的 IP')
    return
  }
  trace.loading = true
  trace.message = ''
  trace.result = null
  try {
    const res = await get(`/api/analysis/${encodeURIComponent(network.value)}/trace${qs({ src: trace.src, dst: trace.dst })}`)
    trace.result = res
    trace.message = res.message || ''
    if (!res.found) ElMessage.warning(res.message || '未找到路径')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    trace.loading = false
  }
}

async function doVlan() {
  if (!network.value) return
  vlan.loading = true
  vlan.result = null
  vlan.layer = null
  try {
    const [res, layer] = await Promise.all([
      get(`/api/analysis/${encodeURIComponent(network.value)}/vlan${qs({ vlan_id: vlanInput.id })}`),
      get(`/api/topology/${encodeURIComponent(network.value)}/layers/vlan${qs({ vlan_id: vlanInput.id })}`).catch(() => null),
    ])
    vlan.result = res
    vlan.layer = layer
    if (!res.links.length && !(layer && layer.port_count)) ElMessage.info(`未找到使用 VLAN ${vlanInput.id} 的接口`)
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    vlan.loading = false
  }
}

async function loadStp() {
  if (!network.value) return
  stp.loading = true
  try {
    const res = await get(`/api/analysis/${encodeURIComponent(network.value)}/stp`)
    stp.items = res.items || []
    stp.loaded = true
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    stp.loading = false
  }
}

async function loadAudit() {
  if (!network.value) return
  audit.loading = true
  audit.selected = null
  try {
    audit.result = await get(`/api/analysis/${encodeURIComponent(network.value)}/audit`)
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    audit.loading = false
  }
}

async function loadImpactRanking() {
  if (!network.value) return
  impact.loading = true
  try {
    const res = await get(`/api/analysis/${encodeURIComponent(network.value)}/impact`)
    impact.ranking = res.ranking || []
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    impact.loading = false
  }
}

async function simulateImpactNode(row) {
  if (!network.value || !row?.id) return
  try {
    impact.simulation = await get(`/api/analysis/${encodeURIComponent(network.value)}/impact?node=${encodeURIComponent(row.id)}`)
  } catch (e) {
    ElMessage.error(e.message)
  }
}

const VALID_TABS = ['trace', 'vlan', 'stp', 'audit', 'impact']
watch(tab, (val) => {
  if (val === 'stp' && !stp.loaded) loadStp()
  if (val === 'audit' && !audit.result) loadAudit()
  if (val === 'impact' && !impact.ranking.length) loadImpactRanking()
})
watch(
  () => route.query.tab,
  (val) => {
    if (typeof val === 'string' && VALID_TABS.includes(val) && val !== tab.value) tab.value = val
  },
)

watch(
  () => appState.currentNetwork,
  (val) => {
    if (val && val !== network.value) {
      network.value = val
      loadNetwork()
    }
  },
)

onMounted(async () => {
  if (!appState.networks.length) {
    try {
      await refreshOverview()
    } catch {
      /* ignore */
    }
  }
  const qNet = typeof route.query.network === 'string' ? route.query.network : ''
  if (qNet && appState.networks.some((n) => n.network === qNet)) {
    network.value = qNet
    setCurrentNetwork(qNet)
  }
  if (!network.value) network.value = appState.networks[0]?.network || ''
  const qTab = typeof route.query.tab === 'string' ? route.query.tab : ''
  if (VALID_TABS.includes(qTab)) tab.value = qTab
  loadNetwork()
})
</script>

<style scoped>
.analysis-page {
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.analysis-tabs {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.analysis-tabs :deep(.el-tabs__content) {
  flex: 1;
  min-height: 0;
  padding: 12px;
  overflow: hidden;
}
.analysis-tabs :deep(.el-tab-pane) {
  height: 100%;
}
.analysis-body {
  display: flex;
  gap: 12px;
  height: 100%;
  min-height: 420px;
}
.left-panel {
  width: 356px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  gap: 10px;
  overflow: auto;
  padding-right: 2px;
}
.left-panel.wider {
  width: 440px;
}
.graph-panel {
  flex: 1;
  min-width: 0;
  padding: 6px;
  overflow: hidden;
  position: relative;
}
.graph-hint {
  position: absolute;
  top: 10px;
  right: 12px;
  z-index: 2;
  font-size: 11px;
  color: #6b7280;
  background: rgba(255, 255, 255, 0.9);
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  padding: 2px 7px;
  pointer-events: none;
}
.audit-graph-panel {
  display: flex;
  flex-direction: column;
  padding: 0;
}
.audit-graph-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 12px;
  border-bottom: 1px solid #eef2f7;
  flex-shrink: 0;
}
.audit-graph-title {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  font-size: 13px;
  font-weight: 600;
  color: #1f2937;
}
.audit-graph-title .result-sub {
  font-weight: 400;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.audit-graph-body {
  position: relative;
  flex: 1;
  min-height: 0;
  overflow: hidden;
}
.audit-graph-body :deep(.np-x6-wrap) {
  min-height: 0;
  height: 100%;
  border-radius: 0 0 8px 8px;
}
.audit-graph-body :deep(.np-x6-minimap) {
  display: none;
}
.graph-panel > :deep(.cy-container) {
  height: 100%;
  border: none;
}
.form-block {
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  padding: 12px;
  background: #fbfcfe;
}
.field-row {
  display: flex;
  align-items: flex-end;
  gap: 4px;
}
.field-col {
  flex: 1;
  min-width: 0;
}
.swap-btn {
  margin-bottom: 2px;
  transform: rotate(90deg);
}
.field-label {
  font-size: 12px;
  color: #4b5563;
  margin: 8px 0 4px;
}
.field-label:first-child {
  margin-top: 0;
}
.result-sub {
  font-size: 12px;
  font-weight: 400;
  color: #6b7280;
  margin-left: 8px;
}
.idle-hint {
  border: 1px dashed #dbe2ea;
  border-radius: 8px;
  padding: 12px;
  background: #fbfcfe;
}
.idle-title {
  font-size: 13px;
  font-weight: 600;
  color: #374151;
}
.form-actions {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 12px;
}
.hint {
  font-size: 12px;
  color: #6b7280;
  margin-top: 8px;
  line-height: 1.6;
}
.result-block {
  margin-top: 2px;
}
.result-title {
  font-size: 13px;
  font-weight: 600;
  color: #374151;
  margin-bottom: 8px;
}
.hop-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.hop-item {
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  padding: 8px 10px;
  background: #fff;
}
.hop-item.hop-host {
  background: #f8fafc;
  border-style: dashed;
}
.hop-head {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 3px;
}
.hop-step {
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: #2563eb;
  color: #fff;
  font-size: 11px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.hop-device {
  font-size: 13px;
  font-weight: 600;
  color: #111827;
  flex: 1;
  word-break: break-all;
}
.hop-info {
  font-size: 11px;
  color: #6b7280;
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  margin-top: 2px;
}
.audit-summary {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 8px;
  margin-bottom: 12px;
}
.audit-summary.vlan-stats {
  grid-template-columns: repeat(4, 1fr);
}
.port-line {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  line-height: 1.9;
}
.audit-stat {
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  padding: 8px;
  text-align: center;
  background: #fff;
}
.audit-stat.warn {
  border-color: #fdba74;
  background: #fff7ed;
}
.audit-num {
  font-size: 20px;
  font-weight: 700;
  color: #111827;
}
.audit-name {
  font-size: 11px;
  color: #6b7280;
}
.impact-stats {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 6px;
  margin-bottom: 8px;
}
.impact-stats > div {
  border: 1px solid #e5e7eb;
  border-radius: 7px;
  padding: 6px 4px;
  text-align: center;
  background: #fff;
}
.impact-stats b {
  display: block;
  font-size: 17px;
  color: #b91c1c;
}
.impact-stats span {
  font-size: 10px;
  color: #6b7280;
}
.impact-list {
  max-height: 190px;
  overflow: auto;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.impact-row {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 11.5px;
  border: 1px solid #f1f5f9;
  border-radius: 6px;
  padding: 4px 6px;
  background: #fff;
}
.rank-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-height: 360px;
  overflow: auto;
}
.rank-item {
  display: flex;
  align-items: center;
  gap: 8px;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  padding: 7px 9px;
  background: #fff;
  cursor: pointer;
  transition: border-color 0.15s, box-shadow 0.15s;
}
.rank-item:hover {
  border-color: #fca5a5;
  box-shadow: 0 4px 12px rgba(239, 68, 68, 0.1);
}
.rank-no {
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: #fee2e2;
  color: #b91c1c;
  font-size: 11px;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.rank-main {
  flex: 1;
  min-width: 0;
}
.rank-name {
  font-size: 12.5px;
  font-weight: 600;
  color: #111827;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.rank-val {
  text-align: right;
  flex-shrink: 0;
}
.rank-val b {
  display: block;
  font-size: 16px;
  color: #b91c1c;
  line-height: 1.1;
}
.rank-val span {
  font-size: 9.5px;
  color: #9ca3af;
}
html.dark .rank-item, html.dark .impact-row, html.dark .impact-stats > div { background: #111827; border-color: #1f2937; }
html.dark .rank-name { color: #f1f5f9; }
</style>
