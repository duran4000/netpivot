<template>
  <div class="page">
    <div class="page-header">
      <div>
        <h2 class="page-title">终端追踪</h2>
        <div class="page-subtitle">输入 IP、MAC、使用人姓名或单位，结合 IP-使用者对应关系、ARP / MAC 地址表 / LLDP 定位终端实际接入的末端设备端口，并在拓扑图上高亮接入路径</div>
      </div>
    </div>

    <div class="toolbar-row" style="margin-bottom: 12px">
      <el-radio-group v-model="viewMode" @change="onViewChange">
        <el-radio-button value="track">终端追踪</el-radio-button>
        <el-radio-button value="ledger">终端画像台账</el-radio-button>
      </el-radio-group>
    </div>

    <template v-if="viewMode === 'track'">
    <div class="card card-pad" style="margin-bottom: 14px">
      <div class="toolbar-row">
        <el-select v-model="network" placeholder="全部网络" clearable style="width: 160px">
          <el-option v-for="n in networks" :key="n.network" :label="n.network" :value="n.network" />
        </el-select>
        <el-input v-model="query" placeholder="输入 IP / MAC / 使用人姓名 / 单位，例如 192.168.1.10 / 00e0-fc09-bcf9 / 张三" style="flex: 1; min-width: 280px" clearable @keyup.enter="search(true)">
          <template #prefix><el-icon><Search /></el-icon></template>
        </el-input>
        <el-button type="primary" :loading="loading" @click="search(true)">追踪定位</el-button>
      </div>
      <div v-if="history.length" class="history-row">
        <span class="muted">最近查询：</span>
        <el-tag v-for="h in history" :key="h" size="small" class="history-tag" effect="plain" @click="useHistory(h)">{{ h }}</el-tag>
        <el-button link size="small" type="info" @click="clearHistory">清空</el-button>
      </div>
    </div>

    <template v-if="searched">
      <div class="card card-pad" style="margin-bottom: 12px">
        <div class="card-head" style="margin-bottom: 10px">
          <div class="card-title">
            定位结果
            <el-tag size="small" type="info">{{ results.length }} 条</el-tag>
            <span v-if="lastQuery" class="muted" style="font-weight: 400">目标：{{ lastQuery }}</span>
          </div>
          <span v-if="results.length" class="muted">点击任意一行，在下方拓扑图中查看该接入位置</span>
        </div>

        <el-alert v-if="results.some((r) => r.type === 'Disabled')" type="warning" :closable="false" show-icon style="margin-bottom: 10px"
          title="查询目标已绑定禁用占位 MAC（1111-1111-1111），网络侧处于禁用状态，不作为在线终端定位。" />
        <el-alert v-else-if="results.length && !hasEdgeResult && !results.every((r) => r.type === 'Managed_Device' || r.type === 'Disabled')"
          type="warning" :closable="false" show-icon style="margin-bottom: 10px"
          title="未识别到末端接入端口：所有命中端口均为与纳管设备互联的上联/互联端口或聚合口，或仅定位到三层网关。该目标可能是网络设备 / 共享或虚拟 MAC，或终端位于未纳管的接入设备之后。" />

        <el-table v-if="results.length" :data="results" size="small" v-loading="loading"
                  :row-class-name="rowClassName" @row-click="selectResult">
          <el-table-column prop="network" label="网络" width="90" />
          <el-table-column label="终端 IP" width="126">
            <template #default="{ row }"><span class="mono">{{ row.target_ip || '-' }}</span></template>
          </el-table-column>
          <el-table-column label="终端 MAC" width="130">
            <template #default="{ row }"><span class="mono">{{ fmtMac(row.target_mac) || '-' }}</span></template>
          </el-table-column>
          <el-table-column label="使用人 / 单位" min-width="150" show-overflow-tooltip>
            <template #default="{ row }">
              <template v-if="row.owner || row.org">
                <span>{{ row.owner || '-' }}</span>
                <span v-if="row.org" class="muted"> / {{ row.org }}</span>
                <el-tag v-if="row.user_source === 'mapping'" size="small" type="success" effect="plain" style="margin-left: 4px">映射</el-tag>
              </template>
              <span v-else class="muted">-</span>
            </template>
          </el-table-column>
          <el-table-column prop="switch_name" label="接入设备" min-width="160" show-overflow-tooltip />
          <el-table-column prop="switch_ip" label="设备 IP" width="122" />
          <el-table-column label="端口" width="150" show-overflow-tooltip>
            <template #default="{ row }">
              <span class="mono">{{ shortPort(row.interface) }}</span>
              <el-tooltip v-if="row.interface && shortPort(row.interface) !== row.interface" :content="row.interface" placement="top">
                <el-icon class="port-info"><InfoFilled /></el-icon>
              </el-tooltip>
              <div v-if="row.port_desc" class="muted ellipsis" style="max-width: 150px">{{ row.port_desc }}</div>
            </template>
          </el-table-column>
          <el-table-column prop="vlan" label="VLAN" width="70" />
          <el-table-column label="定位判定" width="132">
            <template #default="{ row }">
              <el-tag v-if="row.type === 'Managed_Device'" size="small" type="info" effect="plain">纳管网络设备</el-tag>
              <el-tag v-else-if="row.type === 'Disabled'" size="small" type="danger" effect="plain">已禁用</el-tag>
              <el-tag v-else-if="row.type === 'Mapping_Only'" size="small" type="info" effect="plain">仅使用者登记</el-tag>
              <el-tag v-else-if="row.type === 'L2_Access' && row.edge_kind === 'unmanaged'" size="small" type="warning" effect="plain">对端未纳管设备</el-tag>
              <el-tag v-else-if="row.type === 'L2_Access' && row.is_edge" size="small" type="success">末端接入端口</el-tag>
              <el-tag v-else-if="row.type === 'L2_Access'" size="small" type="warning">上联 / 互联端口</el-tag>
              <el-tag v-else size="small" type="warning">三层网关</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="可信度" width="118">
            <template #default="{ row }">
              <el-tag size="small" effect="plain"
                      :type="row.confidence >= 80 ? 'success' : row.confidence >= 60 ? 'warning' : 'info'">
                {{ row.confidence_label }} {{ row.confidence }}
              </el-tag>
              <div v-if="row.last_seen_label" class="muted" style="font-size: 11px">观测：{{ row.last_seen_label }}</div>
            </template>
          </el-table-column>
          <el-table-column prop="extra" label="备注" min-width="150" show-overflow-tooltip />
          <el-table-column label="操作" width="82" fixed="right">
            <template #default="{ row }">
              <el-button link size="small" type="primary" @click.stop="goIpam(row)">IP 台账</el-button>
            </template>
          </el-table-column>
        </el-table>

        <div v-else-if="!loading" class="empty-result">
          <el-empty :description="`未找到与「${lastQuery}」匹配的终端信息`" :image-size="72">
            <div class="muted" style="margin-bottom: 10px">请确认目标 IP/MAC/使用人正确；如按使用者检索，请先在 IP 地址管理导入 IP-使用者对应关系表；并确认对应网络的快照已解析入库</div>
            <el-button v-if="isAdmin" type="primary" plain @click="$router.push('/snapshots')">前往快照管理</el-button>
          </el-empty>
        </div>
      </div>

      <!-- 拓扑定位 -->
      <div v-if="results.length && selected && selected.type !== 'Mapping_Only' && selected.type !== 'Disabled'" class="card card-pad topo-card">
        <div class="card-head topo-head">
          <div class="card-title">
            <el-icon><Share /></el-icon>
            接入拓扑定位
            <el-tag v-if="selected?.network" size="small" type="info">{{ selected.network }}</el-tag>
            <el-tag v-if="selected" size="small" :type="selected.edge_kind === 'access' ? 'success' : 'warning'">{{ judgementLabel(selected) }}</el-tag>
          </div>
          <div class="toolbar-row">
            <el-switch v-model="focusPath" active-text="仅高亮接入路径" />
          </div>
        </div>

        <template v-if="selected">
          <div class="selected-summary">
            <div class="sum-item">
              <span class="sum-label">终端</span>
              <span class="sum-value mono">{{ selected.target_ip || fmtMac(selected.target_mac) || '-' }}</span>
              <span v-if="selected.target_ip && selected.target_mac" class="muted mono">{{ fmtMac(selected.target_mac) }}</span>
            </div>
            <div class="sum-item sum-wide" v-if="selected.owner || selected.org || selected.user_phone">
              <span class="sum-label">使用人</span>
              <span class="sum-value">{{ selected.owner || '-' }}</span>
              <span v-if="selected.org" class="muted">{{ selected.org }}</span>
              <span v-if="selected.user_phone" class="muted mono">{{ selected.user_phone }}</span>
              <el-tag v-if="selected.user_source" size="small" type="success" effect="plain">
                {{ selected.user_source === 'mapping' ? '对应关系表' : 'IPAM 台账' }}
              </el-tag>
              <span v-if="selected.mapping_mac" class="muted mono">MAC {{ selected.mapping_mac }}</span>
            </div>
            <div class="sum-item">
              <span class="sum-label">接入设备</span>
              <span class="sum-value">{{ selected.switch_name }}</span>
              <span class="muted mono">{{ selected.switch_ip }}</span>
            </div>
            <div class="sum-item">
              <span class="sum-label">接入端口</span>
              <span class="sum-value mono">{{ selected.interface || '-' }}</span>
              <span class="muted">VLAN {{ selected.vlan || '-' }}<template v-if="selected.port_mode"> · {{ selected.port_mode }}</template></span>
            </div>
            <div class="sum-item" v-if="selected.port_status || selected.port_speed || selected.port_desc">
              <span class="sum-label">端口信息</span>
              <span class="sum-value">{{ [selected.port_status, selected.port_speed, selected.port_desc].filter(Boolean).join(' · ') }}</span>
            </div>
            <div class="sum-item" v-if="selected.confidence_label">
              <span class="sum-label">定位可信度</span>
              <span class="sum-value">{{ selected.confidence_label }} · {{ selected.confidence }} 分</span>
              <span v-if="selected.last_seen_label" class="muted">最近观测：{{ selected.last_seen_label }}</span>
            </div>
            <div class="sum-item" v-if="rootInfo">
              <span class="sum-label">根设备</span>
              <span class="sum-value">{{ rootInfo.label || rootInfo.ip }}</span>
              <span v-if="rootInfo.label && rootInfo.ip" class="muted mono">{{ rootInfo.ip }}</span>
              <el-tag size="small" effect="plain">接入路径基准</el-tag>
            </div>
            <div class="sum-item" v-if="selected.neighbor_device">
              <span class="sum-label">LLDP 对端</span>
              <span class="sum-value">{{ selected.neighbor_device }}<span v-if="selected.neighbor_interface" class="mono">&nbsp;{{ selected.neighbor_interface }}</span></span>
              <el-tag size="small" :type="selected.neighbor_managed ? 'success' : 'warning'" effect="plain">
                {{ selected.neighbor_managed ? '已纳管设备' : '未纳管设备' }}
              </el-tag>
            </div>
          </div>

          <div class="toolbar-row" style="margin-bottom: 10px">
            <el-button size="small" plain type="primary" @click="goDiagnose">一键排障诊断</el-button>
            <el-button size="small" plain @click="goPortsPanel">打开设备端口面板</el-button>
          </div>
          <el-alert v-if="selected.type === 'Managed_Device'" type="info" :closable="false" show-icon style="margin-bottom: 10px"
            title="该 IP 属于纳管网络设备，此处展示的是它与上游设备之间的 LLDP 上联/互联端口，不是终端接入端口。" />
          <el-alert v-else-if="selected.type === 'L3_Gateway'" type="warning" :closable="false" show-icon style="margin-bottom: 10px"
            title="仅定位到三层网关的 ARP 接口，未在 MAC 表中找到二层接入端口；下方拓扑已高亮网关设备。" />
          <el-alert v-else-if="selected.edge_kind === 'unmanaged'" type="info" :closable="false" show-icon style="margin-bottom: 10px"
            :title="`该端口对端为未纳管设备 ${selected.neighbor_device || '-'}${selected.neighbor_interface ? '（' + selected.neighbor_interface + '）' : ''}：终端位于该设备之后，这是当前纳管范围内最接近终端的端口；其余命中的上联端口为同 VLAN 泛洪学习结果。`" />
          <el-alert v-else-if="!selected.is_edge" type="warning" :closable="false" show-icon style="margin-bottom: 10px"
            title="该端口为与纳管设备互联的上联 / 互联端口或聚合口（非终端末端端口）；可点击其他定位结果查看实际接入端口。" />
          <el-alert v-else-if="selected.gateway_ip && pathNodeIds.length <= 1" type="info" :closable="false" show-icon style="margin-bottom: 10px"
            :title="pathMissingText" />

          <div class="topo-wrap" v-loading="graphLoading">
            <DeviceTopologyX6
              v-if="viewGraph"
              :graph="viewGraph.graph"
              :highlights="viewGraph.highlights"
              :focus="focusPath"
              layout="LR"
            />
            <el-empty v-else-if="!graphLoading" :description="selected.network ? `网络「${selected.network}」暂无拓扑数据` : '该定位结果缺少网络信息'" :image-size="64" />
          </div>
        </template>
      </div>
    </template>

    <div v-else class="card card-pad">
      <div class="idle-tips">
        <div class="tip-item"><b>1</b> 选择网络（也可留空搜索全部网络）</div>
        <div class="tip-item"><b>2</b> 输入终端 IP、MAC、使用人姓名或单位后回车</div>
        <div class="tip-item"><b>3</b> 自动判断末端接入端口并显示使用人信息，在拓扑图上高亮接入路径</div>
        <div class="muted" style="margin-top: 8px">
          示例：<span class="mono">192.0.2.10</span>、<span class="mono">00e0-fc09-bcf9</span> 或 <span class="mono">张三</span>；也可从左侧边栏顶部快速搜索，或在拓扑节点详情中一键跳转。
          当 MAC 同时出现在多个端口时，系统会依据 LLDP 邻居是否为纳管设备与聚合口，区分“末端接入端口 / 对端未纳管设备 / 上联互联端口”。
        </div>
      </div>
    </div>
    </template>
    <terminals-panel v-else embedded />
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Search, InfoFilled, Share } from '@element-plus/icons-vue'
import DeviceTopologyX6 from '../components/DeviceTopologyX6.vue'
import TerminalsPanel from './Terminals.vue'
import { get, qs, shortPort } from '../api'
import { appState } from '../store'

const HISTORY_KEY = 'netpivot.terminal.history'
const route = useRoute()
const router = useRouter()
const viewMode = ref(route.query.view === 'ledger' ? 'ledger' : 'track')
function onViewChange(val) {
  const next = { ...route.query }
  if (val === 'ledger') next.view = 'ledger'
  else delete next.view
  router.replace({ path: '/terminal', query: next })
}
const networks = computed(() => appState.networks || [])
const network = ref('')
const query = ref('')
const lastQuery = ref('')
const results = ref([])
const loading = ref(false)
const searched = ref(false)
const history = ref(readHistory())
const isAdmin = computed(() => appState.auth.user?.role === 'admin')
const hasEdgeResult = computed(() => results.value.some((r) => r.is_edge))

const selected = ref(null)
const graph = ref(null)
const graphLoading = ref(false)
const focusPath = ref(true)
const graphCache = new Map()

function readHistory() {
  try {
    const arr = JSON.parse(localStorage.getItem(HISTORY_KEY) || '[]')
    return Array.isArray(arr) ? arr.slice(0, 8) : []
  } catch {
    return []
  }
}
function saveHistory(q) {
  const next = [q, ...history.value.filter((x) => x.toLowerCase() !== q.toLowerCase())].slice(0, 8)
  history.value = next
  localStorage.setItem(HISTORY_KEY, JSON.stringify(next))
}
function fmtMac(v) {
  const hex = String(v || '').replace(/[^0-9a-fA-F]/g, '').toLowerCase()
  if (hex.length !== 12) return String(v || '')
  return `${hex.slice(0, 4)}-${hex.slice(4, 8)}-${hex.slice(8, 12)}`
}
function judgementLabel(row) {
  if (!row) return ''
  if (row.type === 'Managed_Device') return '纳管网络设备'
  if (row.type === 'Disabled') return '已禁用'
  if (row.type === 'Mapping_Only') return '仅使用者登记'
  if (row.type === 'L3_Gateway') return '三层网关'
  if (row.edge_kind === 'unmanaged') return '对端未纳管设备'
  if (row.is_edge) return '末端接入端口'
  return '上联 / 互联端口'
}
function rowClassName({ row }) {
  return row === selected.value ? 'selected-row' : ''
}

async function ensureGraph(net) {
  if (!net) {
    graph.value = null
    return
  }
  if (graphCache.has(net)) {
    graph.value = graphCache.get(net)
    return
  }
  graphLoading.value = true
  graph.value = null
  try {
    const g = await get(`/api/topology/${encodeURIComponent(net)}`)
    graphCache.set(net, g)
    if (selected.value && selected.value.network === net) graph.value = g
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    graphLoading.value = false
  }
}

function selectResult(row) {
  if (!row) return
  selected.value = row
  ensureGraph(row.network)
}

async function search(updateUrl = false) {
  const q = query.value.trim()
  if (!q) {
    ElMessage.warning('请输入 IP、MAC、使用人姓名或单位')
    return
  }
  loading.value = true
  searched.value = true
  lastQuery.value = q
  try {
    const res = await get(`/api/analysis/terminal${qs({ q, network: network.value })}`)
    results.value = res.results || []
    selected.value = results.value.find((r) => r.is_edge) || results.value[0] || null
    graph.value = null
    if (selected.value) ensureGraph(selected.value.network)
    saveHistory(q)
    if (updateUrl && route.query.q !== q) {
      router.replace({ path: '/terminal', query: { ...(network.value ? { network: network.value } : {}), q } })
    }
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

function useHistory(h) {
  query.value = h
  search(true)
}
function clearHistory() {
  history.value = []
  localStorage.removeItem(HISTORY_KEY)
}
function goIpam(row) {
  const ip = row.target_ip || row.switch_ip
  if (!ip) return
  router.push({ path: '/ipam', query: { q: ip, network: row.network || undefined } })
}
function goDiagnose() {
  const r = selected.value
  if (!r) return
  const q = r.target_ip || fmtMac(r.target_mac) || r.switch_ip
  if (!q) return
  router.push({ path: '/diagnose', query: { q, ...(r.network ? { network: r.network } : {}) } })
}
function goPortsPanel() {
  const r = selected.value
  if (!r || !r.switch_ip) return
  router.push({ path: '/ports', query: { network: r.network, device: r.switch_ip, ...(r.interface ? { port: r.interface } : {}) } })
}

function findNode(nodes, ip, name) {
  if (ip) {
    const byIp = nodes.find((n) => n.ip === ip)
    if (byIp) return byIp
  }
  if (name) {
    return nodes.find((n) => n.id === name || n.label === name || n.name === name) || null
  }
  return null
}

function buildPathHighlights(baseNodes, baseEdges, startNode, endNode, color = '#2563eb') {
  const hlNodes = []
  const hlLinks = []
  const pathIds = []
  if (!startNode || !endNode || startNode.id === endNode.id) return { hlNodes, hlLinks, pathIds }
  const adj = new Map()
  for (const e of baseEdges) {
    if (!adj.has(e.source)) adj.set(e.source, [])
    if (!adj.has(e.target)) adj.set(e.target, [])
    adj.get(e.source).push(e.target)
    adj.get(e.target).push(e.source)
  }
  const prev = new Map([[startNode.id, null]])
  const queue = [startNode.id]
  while (queue.length && !prev.has(endNode.id)) {
    const cur = queue.shift()
    for (const nxt of adj.get(cur) || []) {
      if (!prev.has(nxt)) {
        prev.set(nxt, cur)
        queue.push(nxt)
      }
    }
  }
  if (!prev.has(endNode.id)) return { hlNodes, hlLinks, pathIds }
  const ids = []
  let cur = endNode.id
  while (cur) {
    ids.unshift(cur)
    cur = prev.get(cur)
  }
  pathIds.push(...ids)
  const nodeById = Object.fromEntries(baseNodes.map((n) => [n.id, n]))
  for (const id of ids) {
    const n = nodeById[id]
    if (n) hlNodes.push({ name: n.label, ip: n.ip, color })
  }
  for (let i = 0; i < ids.length - 1; i += 1) {
    const a = nodeById[ids[i]]
    const b = nodeById[ids[i + 1]]
    if (a && b) hlLinks.push({ src: a.ip || a.label, dst: b.ip || b.label, color, bidirectional: true })
  }
  return { hlNodes, hlLinks, pathIds }
}

const viewGraph = computed(() => {
  const base = graph.value
  const r = selected.value
  if (!base || !r) return null
  const baseNodes = base.nodes || []
  const baseEdges = base.edges || []
  const swNode = findNode(baseNodes, r.switch_ip, r.switch_name)
  // 纳管网络设备：从根设备开始高亮到该设备的上联路径，不再伪造终端节点
  if (r.type === 'Managed_Device') {
    const rootNode = findNode(baseNodes, base.root?.ip, base.root?.label)
    const targetNode = findNode(baseNodes, r.target_ip, r.target_ip)
    const endNode = targetNode || swNode
    const pathInfo = buildPathHighlights(baseNodes, baseEdges, rootNode, endNode)
    const hlNodes = pathInfo.hlNodes
    const targetHl = targetNode
      ? { name: targetNode.label, ip: targetNode.ip, color: '#16a34a' }
      : (r.target_ip ? { name: r.target_ip, ip: r.target_ip, color: '#16a34a' } : null)
    if (targetHl) {
      const idx = hlNodes.findIndex((n) => n.ip === targetHl.ip && n.name === targetHl.name)
      if (idx >= 0) hlNodes[idx] = targetHl
      else hlNodes.push(targetHl)
    }
    if (!hlNodes.length && swNode) hlNodes.push({ name: swNode.label, ip: swNode.ip, color: '#2563eb' })
    return { graph: { ...base, nodes: baseNodes, edges: baseEdges }, highlights: { nodes: hlNodes, links: pathInfo.hlLinks }, pathIds: pathInfo.pathIds }
  }
  if (!swNode) return { graph: { ...base, nodes: baseNodes, edges: baseEdges }, highlights: { nodes: [], links: [] }, pathIds: [] }

  const mainColor = r.type === 'L2_Access' && r.is_edge ? '#16a34a' : '#f59e0b'
  const hlNodes = []
  const hlLinks = []
  const pathIds = []

  // 计算「根设备（未配置时回退网关）到接入交换机」的 LLDP 拓扑最短路径
  const gwNode = findNode(baseNodes, r.gateway_ip, r.gateway_name)
  const rootNode = findNode(baseNodes, base.root?.ip, base.root?.label)
  const pathStart = rootNode || gwNode
  const pathStartInfo = pathStart
    ? { label: pathStart.label || pathStart.ip || '', ip: pathStart.ip || '', isRoot: Boolean(rootNode) }
    : null
  if (pathStart && pathStart.id !== swNode.id) {
    const adj = new Map()
    for (const e of baseEdges) {
      if (!adj.has(e.source)) adj.set(e.source, [])
      if (!adj.has(e.target)) adj.set(e.target, [])
      adj.get(e.source).push(e.target)
      adj.get(e.target).push(e.source)
    }
    const prev = new Map([[pathStart.id, null]])
    const queue = [pathStart.id]
    while (queue.length && !prev.has(swNode.id)) {
      const cur = queue.shift()
      for (const nxt of adj.get(cur) || []) {
        if (!prev.has(nxt)) {
          prev.set(nxt, cur)
          queue.push(nxt)
        }
      }
    }
    if (prev.has(swNode.id)) {
      const ids = []
      let cur = swNode.id
      while (cur) {
        ids.unshift(cur)
        cur = prev.get(cur)
      }
      pathIds.push(...ids)
      const nodeById = Object.fromEntries(baseNodes.map((n) => [n.id, n]))
      for (const id of ids) {
        const n = nodeById[id]
        if (n && id !== swNode.id) hlNodes.push({ name: n.label, ip: n.ip, color: '#2563eb' })
      }
      for (let i = 0; i < ids.length - 1; i++) {
        const a = nodeById[ids[i]]
        const b = nodeById[ids[i + 1]]
        if (a && b) hlLinks.push({ src: a.ip || a.label, dst: b.ip || b.label, color: '#2563eb', bidirectional: true })
      }
    }
  }
  // 高亮接入交换机与合成终端节点，并绘制“交换机接入端口 -> 终端”连线
  hlNodes.push({ name: swNode.label, ip: swNode.ip, color: mainColor })
  const termId = '__terminal__'
  const nodes = [...baseNodes]
  const edges = [...baseEdges]
  const termLabel = r.target_ip || fmtMac(r.target_mac) || '终端设备'
  const termSub = r.target_ip && r.target_mac ? fmtMac(r.target_mac) : (r.target_ip ? '终端' : 'MAC 定位')
  nodes.push({
    id: termId, label: termLabel, ip: termSub, role: 'terminal', managed: true, degree: 1,
  })
  const portText = shortPort(r.interface) || r.interface || ''
  edges.push({
    id: '__terminal_edge__', source: swNode.id, target: termId,
    sourcePort: portText, targetPort: '', mutual: false, aggregated: false, parallelCount: 1,
  })
  hlNodes.push({ name: termId, color: mainColor })
  hlLinks.push({ src: swNode.ip || swNode.label, dst: termId, color: mainColor, bidirectional: false })

  return {
    graph: { ...base, nodes, edges },
    highlights: { nodes: hlNodes, links: hlLinks },
    pathIds,
    pathStart: pathStartInfo,
  }
})

const pathNodeIds = computed(() => viewGraph.value?.pathIds || [])
const rootInfo = computed(() => {
  const r = graph.value?.root
  if (!r || (!r.ip && !r.label)) return null
  return r
})
const pathMissingText = computed(() => {
  const start = viewGraph.value?.pathStart
  const r = selected.value
  if (start?.isRoot) {
    return `根设备 ${start.label || start.ip} 与接入交换机之间未找到 LLDP 拓扑路径，已直接高亮接入端口。`
  }
  return `网关设备 ${r?.gateway_name || r?.gateway_ip || '-'} 与接入交换机之间未找到 LLDP 拓扑路径，已直接高亮接入端口。`
})

function runFromRoute() {
  const q = typeof route.query.q === 'string' ? route.query.q.trim() : ''
  const net = typeof route.query.network === 'string' ? route.query.network : ''
  if (net && networks.value.some((n) => n.network === net)) network.value = net
  if (q) {
    query.value = q
    search(false)
  }
}

watch(
  () => route.query.q,
  (val, old) => {
    if (route.path === '/terminal' && typeof val === 'string' && val.trim() && val !== old) {
      const q = val.trim()
      if (q !== lastQuery.value) {
        query.value = q
        search(false)
      }
    }
  },
)
watch(
  () => route.query.view,
  (val) => { viewMode.value = val === 'ledger' ? 'ledger' : 'track' },
)

onMounted(runFromRoute)
</script>

<style scoped>
.history-row {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px dashed #e5e7eb;
}
.history-tag {
  cursor: pointer;
}
.history-tag:hover {
  color: #2563eb;
  border-color: #93c5fd;
}
.idle-tips {
  padding: 14px 6px 10px;
}
.tip-item {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: #374151;
  margin-bottom: 8px;
}
.tip-item b {
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: #eff6ff;
  color: #2563eb;
  font-size: 11px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.empty-result {
  padding: 6px 0;
}
.port-info {
  font-size: 12px;
  color: #9ca3af;
  margin-left: 3px;
  vertical-align: -1px;
}
:deep(.selected-row) {
  background: #eff6ff !important;
}
:deep(.el-table__row) {
  cursor: pointer;
}
.topo-card {
  margin-bottom: 6px;
}
.topo-head {
  margin-bottom: 10px;
}
.selected-summary {
  display: flex;
  flex-wrap: wrap;
  align-items: stretch;
  gap: 10px;
  background: #f8fafc;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  padding: 10px 12px;
  margin-bottom: 12px;
}
.sum-item {
  display: block;
  flex: 0 1 auto;
  max-width: 100%;
  min-width: 0;
  padding: 8px 10px;
  border: 1px solid var(--np-border, #e8edf4);
  border-radius: 7px;
  background: var(--np-surface, #ffffff);
  font-size: 12.5px;
  line-height: 1.75;
  word-break: break-word;
}
.sum-label {
  display: block;
  color: var(--np-text-muted, #6b7280);
  font-size: 11.5px;
  line-height: 1.4;
  margin-bottom: 3px;
  letter-spacing: 0.2px;
}
.sum-value {
  color: var(--np-text, #111827);
  font-weight: 600;
  margin-right: 8px;
}
.sum-item .muted {
  color: var(--np-text-muted, #6b7280);
  margin-right: 8px;
}
.sum-item .el-tag {
  margin-right: 6px;
  vertical-align: 1px;
}
.topo-wrap {
  height: 460px;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  overflow: hidden;
  padding: 4px;
}
.topo-wrap > :deep(.cy-container),
.topo-wrap > :deep(.dt-wrap) {
  height: 100%;
  border: none;
}
</style>
