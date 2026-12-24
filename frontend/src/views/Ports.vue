<template>
  <div class="page ports-page">
    <div class="page-header">
      <div>
        <h2 class="page-title">端口面板</h2>
        <div class="page-subtitle">交换机真实端口排布视图：状态、速率、利用率、错包、VLAN、LLDP 邻居与接入终端一屏定位</div>
      </div>
      <div class="page-actions">
        <el-select v-model="network" placeholder="选择网络" filterable style="width: 190px" @change="onNetworkChange">
          <el-option v-for="n in networks" :key="n.network" :label="`${n.network}（${n.devices} 台）`" :value="n.network" />
        </el-select>
        <el-button @click="goPortTopology">端口拓扑</el-button>
        <el-button :icon="Refresh" :loading="loading" @click="loadWall">刷新</el-button>
      </div>
    </div>

    <div v-if="!selectedDevice" v-loading="loading">
      <div class="stat-grid" style="margin-bottom: 14px">
        <div class="stat-card">
          <div class="stat-label">设备数量</div>
          <div class="stat-value">{{ totals.devices || 0 }}</div>
          <div class="stat-hint">已解析端口数据设备</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">端口总数 / UP</div>
          <div class="stat-value">{{ totals.up || 0 }}<span class="stat-sub"> / {{ totals.ports || 0 }}</span></div>
          <div class="stat-hint">DOWN {{ totals.down || 0 }}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">接入终端（MAC 学习）</div>
          <div class="stat-value">{{ totals.terminals || 0 }}</div>
          <div class="stat-hint">活跃端口 {{ activePorts }} 个</div>
        </div>
        <div class="stat-card clickable" @click="onlyProblem = !onlyProblem">
          <div class="stat-label">异常端口</div>
          <div class="stat-value" :class="{ danger: (totals.high_util || 0) + (totals.errors || 0) > 0 }">
            {{ (totals.high_util || 0) + (totals.errors || 0) }}
          </div>
          <div class="stat-hint">高负载 {{ totals.high_util || 0 }} · 错包 {{ totals.errors || 0 }}</div>
        </div>
      </div>

      <div class="toolbar-row wall-toolbar card card-pad">
        <recent-search-input v-model="deviceKeyword" history-key="ports.device" placeholder="搜索设备名称 / IP / 型号" clearable style="width: 240px">
          <template #prefix><el-icon><Search /></el-icon></template>
        </recent-search-input>
        <el-checkbox v-model="onlyProblem">仅显示有异常端口的设备</el-checkbox>
        <span class="muted">点击设备卡片进入端口面板</span>
        <div class="flex1"></div>
        <div class="wall-legend">
          <span><i class="dot up"></i>UP</span>
          <span><i class="dot down"></i>DOWN</span>
          <span><i class="dot warn"></i>高负载/错包</span>
          <span><i class="dot block"></i>STP 阻塞</span>
          <span><i class="dot term"></i>有终端</span>
        </div>
      </div>

      <div v-if="filteredDevices.length" class="wall-grid">
        <div v-for="d in filteredDevices" :key="d.network + d.device_ip" class="card wall-card" @click="openDevice(d)">
          <div class="wall-head">
            <div class="wall-name-wrap">
              <div class="wall-name">{{ d.hostname }}</div>
              <div class="wall-sub mono">{{ d.device_ip }} · {{ d.model || d.vendor || '-' }}</div>
            </div>
            <el-tag size="small" :type="d.counts.up > 0 ? 'success' : 'info'">{{ d.counts.up }} / {{ d.counts.total }} UP</el-tag>
          </div>
          <div class="mini-ports">
            <span
              v-for="p in d.ports"
              :key="p.id"
              class="mini-port"
              :class="portClass(p)"
              :aria-label="portTitle(p, d)"
              @mouseenter="showTip($event, p, d)"
              @mousemove="moveTip"
              @mouseleave="hideTip"
            ></span>
          </div>
          <div class="wall-foot">
            <span>终端 <b>{{ d.counts.terminals }}</b></span>
            <span>活跃口 <b>{{ d.counts.with_terminals }}</b></span>
            <span v-if="d.counts.logical_total">逻辑接口 <b>{{ d.counts.logical_total }}</b></span>
            <span :class="{ danger: d.counts.high_util || d.counts.errors }">
              异常 <b>{{ d.counts.high_util + d.counts.errors }}</b>
            </span>
            <span class="wall-link">查看面板 →</span>
          </div>
        </div>
      </div>
      <div v-else-if="!loading" class="card card-pad empty-guide">
        <el-empty :description="wall.devices?.length ? '没有符合筛选条件的设备' : '当前网络暂无端口快照数据，请先解析快照'" :image-size="72">
          <el-button v-if="!wall.devices?.length && network" type="primary" @click="$router.push({ path: '/snapshots', query: { network } })">前往快照管理</el-button>
        </el-empty>
      </div>
    </div>

    <template v-else>
      <div class="card card-pad device-bar">
        <el-button :icon="ArrowLeft" size="small" @click="backToWall">返回端口墙</el-button>
        <el-button size="small" plain @click="goDeviceTopology">在拓扑中查看</el-button>
        <div class="device-title">
          <span class="device-name">{{ selectedDevice.hostname }}</span>
          <el-tag size="small" type="info">{{ selectedDevice.device_ip }}</el-tag>
          <span class="muted">{{ selectedDevice.vendor }} {{ selectedDevice.model }} · {{ selectedDevice.software_version || '版本未知' }}</span>
        </div>
        <div class="device-counts">
          <span class="dc up"><b>{{ selectedDevice.counts.up }}</b> UP</span>
          <span class="dc down"><b>{{ selectedDevice.counts.down }}</b> DOWN</span>
          <span class="dc term"><b>{{ selectedDevice.counts.terminals }}</b> 终端</span>
          <span class="dc logical"><b>{{ selectedDevice.counts.logical_total || 0 }}</b> 逻辑接口</span>
          <span class="dc warn"><b>{{ selectedDevice.counts.high_util }}</b> 高负载</span>
          <span class="dc err"><b>{{ selectedDevice.counts.errors }}</b> 错包</span>
        </div>
      </div>

      <div class="toolbar-row panel-toolbar card card-pad">
        <el-radio-group v-model="portFilter" size="small">
          <el-radio-button value="all">全部</el-radio-button>
          <el-radio-button value="used">有终端</el-radio-button>
          <el-radio-button value="down">DOWN</el-radio-button>
          <el-radio-button value="problem">异常</el-radio-button>
        </el-radio-group>
        <recent-search-input v-model="portKeyword" history-key="ports.port" placeholder="搜索端口名 / 描述 / VLAN / 对端 / 终端 IP" clearable style="width: 300px">
          <template #prefix><el-icon><Search /></el-icon></template>
        </recent-search-input>
        <div class="flex1"></div>
        <div class="wall-legend">
          <span><i class="dot up"></i>UP</span>
          <span><i class="dot down"></i>DOWN</span>
          <span><i class="dot term"></i>有终端</span>
          <span><i class="dot warn"></i>高负载/错包</span>
          <span><i class="dot block"></i>STP 阻塞</span>
        </div>
      </div>

      <div class="section-head">
        <span class="section-title">物理端口</span>
        <span class="muted">共 {{ selectedDevice.counts.total }} 个 · UP {{ selectedDevice.counts.up }}</span>
      </div>
      <div class="port-grid">
        <div
          v-for="p in filteredPorts"
          :key="p.id"
          class="port-tile"
          :class="[portClass(p), { selected: activePort && activePort.id === p.id }]"
          :aria-label="portTitle(p, selectedDevice)"
          @mouseenter="showTip($event, p, selectedDevice)"
          @mousemove="moveTip"
          @mouseleave="hideTip"
          @click="openPort(p)"
        >
          <div class="pt-top">
            <span class="pt-name mono">{{ shortPort(p.name) }}</span>
            <span class="pt-dot"></span>
          </div>
          <div class="pt-mid">
            <span v-if="p.terminal_count" class="pt-terms">{{ p.terminal_count }} 终端</span>
            <span v-else-if="p.neighbor" class="pt-neighbor ellipsis">{{ p.neighbor.device }}</span>
            <span v-else class="pt-empty">{{ p.description || p.phy_status || '-' }}</span>
          </div>
          <div class="pt-bottom">
            <span>{{ p.speed || p.mode || '' }}</span>
            <span v-if="Math.max(p.in_util, p.out_util) > 0">{{ Math.round(Math.max(p.in_util, p.out_util)) }}%</span>
            <span v-if="p.in_errors || p.out_errors" class="pt-err">!{{ (p.in_errors || 0) + (p.out_errors || 0) }}</span>
          </div>
        </div>
        <div v-if="!filteredPorts.length" class="empty-guide card card-pad" style="grid-column: 1 / -1">
          <el-empty description="没有符合筛选条件的物理端口" :image-size="60" />
        </div>
      </div>

      <template v-if="(selectedDevice.logical_ports || []).length">
        <div class="section-head logical-head">
          <span class="section-title">逻辑接口</span>
          <span class="muted">VLAN 接口、NULL0、LoopBack、Tunnel、Dialer、聚合口等非物理端口，共 {{ selectedDevice.logical_ports.length }} 个</span>
        </div>
        <div class="port-grid">
          <div
            v-for="p in filteredLogicalPorts"
            :key="p.id"
            class="port-tile is-logical"
            :class="[portClass(p), { selected: activePort && activePort.id === p.id }]"
            :aria-label="portTitle(p, selectedDevice)"
            @mouseenter="showTip($event, p, selectedDevice)"
            @mousemove="moveTip"
            @mouseleave="hideTip"
            @click="openPort(p)"
          >
            <div class="pt-top">
              <span class="pt-name mono">{{ p.name }}</span>
              <span class="pt-dot"></span>
            </div>
            <div class="pt-mid">
              <span v-if="p.terminal_count" class="pt-terms">{{ p.terminal_count }} 终端</span>
              <span v-else-if="p.neighbor" class="pt-neighbor ellipsis">{{ p.neighbor.device }}</span>
              <span v-else class="pt-empty">{{ p.description || p.phy_status || '-' }}</span>
            </div>
            <div class="pt-bottom">
              <span>{{ logicalKind(p) }}</span>
              <span v-if="Math.max(p.in_util, p.out_util) > 0">{{ Math.round(Math.max(p.in_util, p.out_util)) }}%</span>
              <span v-if="p.in_errors || p.out_errors" class="pt-err">!{{ (p.in_errors || 0) + (p.out_errors || 0) }}</span>
            </div>
          </div>
          <div v-if="!filteredLogicalPorts.length" class="empty-guide card card-pad" style="grid-column: 1 / -1">
            <el-empty description="没有符合筛选条件的逻辑接口" :image-size="50" />
          </div>
        </div>
      </template>
      <div v-if="selectedDevice.updated_at" class="muted panel-foot">
        快照更新时间：{{ selectedDevice.updated_at }} · 共 {{ selectedDevice.counts.total }} 个物理端口 · {{ selectedDevice.counts.logical_total || 0 }} 个逻辑接口
      </div>
    </template>

    <el-drawer v-model="drawerVisible" size="480px" :title="activePort ? `端口详情 · ${activePort.name}` : '端口详情'">
      <template v-if="activePort && selectedDevice">
        <div class="pd-summary">
          <el-tag size="small" :type="activePort.status === 'up' ? 'success' : activePort.status === 'down' ? 'info' : 'warning'">
            {{ activePort.status === 'up' ? 'UP' : activePort.status === 'down' ? 'DOWN' : activePort.phy_status || '未知' }}
          </el-tag>
          <span class="mono">{{ activePort.phy_status || '-' }}/{{ activePort.proto_status || '-' }}</span>
          <el-tag v-if="activePort.stp_blocking" size="small" type="danger">STP {{ activePort.stp_state }}</el-tag>
          <el-tag v-else-if="activePort.stp_state" size="small" type="info">STP {{ activePort.stp_state }}</el-tag>
          <el-tag v-if="activePort.logical" size="small" type="info" effect="plain">逻辑接口 · {{ logicalKind(activePort) }}</el-tag>
          <el-tag v-if="activePort.neighbor" size="small" type="warning">LLDP 邻居</el-tag>
          <el-tag v-if="activePort.terminal_count" size="small" type="success">{{ activePort.terminal_count }} 个终端</el-tag>
        </div>
        <el-descriptions :column="1" border size="small" style="margin-bottom: 12px">
          <el-descriptions-item label="设备">{{ selectedDevice.hostname }}（{{ selectedDevice.device_ip }}）</el-descriptions-item>
          <el-descriptions-item label="端口"><span class="mono">{{ activePort.name }}</span></el-descriptions-item>
          <el-descriptions-item label="描述">{{ activePort.description || '-' }}</el-descriptions-item>
          <el-descriptions-item label="速率 / 双工">{{ activePort.speed || '-' }} {{ activePort.duplex ? '/ ' + activePort.duplex : '' }}</el-descriptions-item>
          <el-descriptions-item label="模式 / VLAN">{{ activePort.mode || '-' }} · {{ activePort.vlan || '-' }}</el-descriptions-item>
          <el-descriptions-item label="利用率">
            入 {{ activePort.in_util || 0 }}% / 出 {{ activePort.out_util || 0 }}%
            <el-progress :percentage="Math.min(100, Math.max(activePort.in_util || 0, activePort.out_util || 0))" :stroke-width="5" :show-text="false" style="margin-top: 3px" />
          </el-descriptions-item>
          <el-descriptions-item label="错包">入 {{ activePort.in_errors || 0 }} / 出 {{ activePort.out_errors || 0 }}</el-descriptions-item>
          <el-descriptions-item v-if="activePort.stp_state" label="STP 状态">
            {{ activePort.stp_state }} {{ activePort.stp_role ? '(' + activePort.stp_role + ')' : '' }}
          </el-descriptions-item>
          <el-descriptions-item v-if="activePort.neighbor" label="LLDP 邻居">
            {{ activePort.neighbor.device }}
            <span class="muted mono">（{{ activePort.neighbor.interface || '未知端口' }}<template v-if="activePort.neighbor.ip"> · {{ activePort.neighbor.ip }}</template>）</span>
          </el-descriptions-item>
        </el-descriptions>

        <div class="pd-actions">
          <el-button size="small" @click="copyText(activePort.name)">复制端口名</el-button>
          <el-button size="small" type="primary" plain @click="goDiagnose">排障诊断</el-button>
          <el-button v-if="primaryTerminal" size="small" plain @click="goTerminal(primaryTerminal)">终端追踪</el-button>
          <el-button v-if="primaryTerminal" size="small" plain @click="goIpam(primaryTerminal)">IP 台账</el-button>
        </div>

        <div class="pd-sub">接入终端（{{ activePort.terminals.length }}）</div>
        <el-table v-if="activePort.terminals.length" :data="activePort.terminals" size="small">
          <el-table-column label="IP" width="116">
            <template #default="{ row }"><span class="mono">{{ row.ip || '-' }}</span></template>
          </el-table-column>
          <el-table-column label="MAC" width="124">
            <template #default="{ row }"><span class="mono">{{ row.mac_display }}</span></template>
          </el-table-column>
          <el-table-column label="主机名 / 使用人" min-width="120" show-overflow-tooltip>
            <template #default="{ row }">{{ row.hostname || row.owner || '-' }}</template>
          </el-table-column>
          <el-table-column label="台账" width="82">
            <template #default="{ row }">
              <el-tag size="small" :type="row.ipam_status === 'allocated' ? 'success' : row.ipam_status === 'reserved' ? 'info' : row.ipam_status ? 'warning' : 'info'">
                {{ statusLabel(row.ipam_status) }}
              </el-tag>
            </template>
          </el-table-column>
        </el-table>
        <div v-else class="muted" style="padding: 8px 0">该端口当前未学习到终端 MAC 地址；可查看 LLDP 邻居或端口描述判断连接对象。</div>
      </template>
    </el-drawer>

    <!-- 端口悬浮信息卡 -->
    <div
      v-if="tip.visible && tip.port && tip.device"
      ref="tipEl"
      class="port-tip"
      :style="{ left: tip.x + 'px', top: tip.y + 'px' }"
    >
      <div class="ptip-head">
        <span class="ptip-name mono">{{ tip.port.name }}</span>
        <span class="ptip-state" :class="'ps-' + tip.port.status">
          {{ tip.port.status === 'up' ? 'UP' : tip.port.status === 'down' ? 'DOWN' : (tip.port.phy_status || '未知') }}
        </span>
      </div>
      <div class="ptip-dev">
        {{ tip.device.hostname }}<span v-if="tip.device.device_ip" class="mono"> · {{ tip.device.device_ip }}</span>
      </div>
      <div class="ptip-rows">
        <div class="ptip-row">
          <span class="ptip-k">类型</span>
          <span class="ptip-v">{{ tip.port.logical ? `逻辑接口 · ${logicalKind(tip.port)}` : '物理端口' }}</span>
        </div>
        <div class="ptip-row">
          <span class="ptip-k">状态</span>
          <span class="ptip-v mono">{{ tip.port.phy_status || '-' }} / {{ tip.port.proto_status || '-' }}</span>
        </div>
        <div v-if="tip.port.speed || tip.port.duplex" class="ptip-row">
          <span class="ptip-k">速率/双工</span>
          <span class="ptip-v">{{ tip.port.speed || '-' }}{{ tip.port.duplex ? ' / ' + tip.port.duplex : '' }}</span>
        </div>
        <div v-if="tip.port.mode || tip.port.vlan" class="ptip-row">
          <span class="ptip-k">模式/VLAN</span>
          <span class="ptip-v">{{ tip.port.mode || '-' }} · {{ tip.port.vlan || '-' }}</span>
        </div>
        <div v-if="tip.port.description" class="ptip-row">
          <span class="ptip-k">描述</span>
          <span class="ptip-v">{{ tip.port.description }}</span>
        </div>
        <div v-if="Math.max(tip.port.in_util || 0, tip.port.out_util || 0) > 0" class="ptip-row">
          <span class="ptip-k">利用率</span>
          <span class="ptip-v">入 {{ tip.port.in_util || 0 }}% / 出 {{ tip.port.out_util || 0 }}%</span>
        </div>
        <div v-if="(tip.port.in_errors || 0) + (tip.port.out_errors || 0) > 0" class="ptip-row">
          <span class="ptip-k">错包</span>
          <span class="ptip-v err">入 {{ tip.port.in_errors || 0 }} / 出 {{ tip.port.out_errors || 0 }}</span>
        </div>
        <div v-if="tip.port.stp_state" class="ptip-row">
          <span class="ptip-k">STP</span>
          <span class="ptip-v" :class="{ err: tip.port.stp_blocking }">
            {{ tip.port.stp_state }}{{ tip.port.stp_role ? ' (' + tip.port.stp_role + ')' : '' }}
          </span>
        </div>
        <div v-if="tip.port.neighbor" class="ptip-row">
          <span class="ptip-k">LLDP 对端</span>
          <span class="ptip-v">{{ tip.port.neighbor.device }}<span v-if="tip.port.neighbor.interface" class="mono"> · {{ tip.port.neighbor.interface }}</span></span>
        </div>
        <div v-if="tip.port.terminal_count" class="ptip-row">
          <span class="ptip-k">接入终端</span>
          <span class="ptip-v">{{ tip.port.terminal_count }} 个<span v-if="tip.port.terminals?.[0]?.ip" class="mono"> · {{ tip.port.terminals[0].ip }}</span></span>
        </div>
      </div>
      <div class="ptip-foot">点击查看完整详情与终端列表</div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Refresh, Search, ArrowLeft } from '@element-plus/icons-vue'
import { get, shortPort } from '../api'
import { appState, refreshOverview, setCurrentNetwork } from '../store'

const route = useRoute()
const router = useRouter()
const networks = computed(() => appState.networks || [])
const network = ref(appState.currentNetwork || '')
const loading = ref(false)
const wall = ref({ devices: [], totals: {} })
const totals = computed(() => wall.value.totals || {})
const deviceKeyword = ref('')
const onlyProblem = ref(false)
const selectedDevice = ref(null)
const portFilter = ref('all')
const portKeyword = ref('')
const drawerVisible = ref(false)
const activePort = ref(null)

const activePorts = computed(() => totals.value.ports ? (totals.value.up || 0) : 0)

const filteredDevices = computed(() => {
  const k = deviceKeyword.value.trim().toLowerCase()
  return (wall.value.devices || []).filter((d) => {
    if (onlyProblem.value && !(d.counts.high_util || d.counts.errors || d.ports.some((p) => p.stp_blocking))) return false
    if (!k) return true
    return `${d.hostname} ${d.device_ip} ${d.model} ${d.vendor}`.toLowerCase().includes(k)
  })
})

function portMatches(p, k) {
  if (portFilter.value === 'used' && !p.terminal_count && !p.neighbor) return false
  if (portFilter.value === 'down' && p.status !== 'down') return false
  if (portFilter.value === 'problem') {
    const bad = p.in_errors || p.out_errors || Math.max(p.in_util || 0, p.out_util || 0) >= 80 || p.stp_blocking
    if (!bad) return false
  }
  if (!k) return true
  const text = `${p.name} ${p.description} ${p.vlan} ${p.mode} ${p.neighbor?.device || ''} ${p.terminals.map((t) => `${t.ip} ${t.mac} ${t.hostname}`).join(' ')}`.toLowerCase()
  return text.includes(k)
}

const filteredPorts = computed(() => {
  const d = selectedDevice.value
  if (!d) return []
  const k = portKeyword.value.trim().toLowerCase()
  return (d.ports || []).filter((p) => portMatches(p, k))
})

const filteredLogicalPorts = computed(() => {
  const d = selectedDevice.value
  if (!d) return []
  const k = portKeyword.value.trim().toLowerCase()
  return (d.logical_ports || []).filter((p) => portMatches(p, k))
})

function logicalKind(p) {
  const n = String(p?.name || '').toLowerCase()
  if (n.includes('.')) return '子接口'
  if (n.startsWith('vlan')) return 'VLAN 接口'
  if (n.startsWith('null')) return 'NULL 接口'
  if (n.startsWith('inloop') || n.startsWith('loopback') || /^lo\d/.test(n)) return 'LoopBack'
  if (n.startsWith('tunnel') || n.startsWith('tun')) return 'Tunnel'
  if (n.startsWith('dialer') || n.startsWith('dia')) return 'Dialer'
  if (n.startsWith('cellular') || n.startsWith('cell')) return 'Cellular'
  if (n.startsWith('eth-trunk') || n.startsWith('bridge-aggregation') || n.startsWith('bagg') || n.startsWith('port-channel') || /^po\d/.test(n)) return '聚合口'
  if (n.startsWith('stack')) return '堆叠口'
  if (n.startsWith('register') || /^reg\d/.test(n)) return 'Register'
  if (n.startsWith('virtual')) return 'Virtual'
  return p?.mode || '逻辑接口'
}

const primaryTerminal = computed(() => activePort.value?.terminals?.[0] || null)

function portClass(p) {
  return {
    'st-up': p.status === 'up',
    'st-down': p.status === 'down',
    'st-unknown': p.status === 'unknown',
    'has-term': p.terminal_count > 0,
    'is-high': Math.max(p.in_util || 0, p.out_util || 0) >= 80,
    'is-err': (p.in_errors || 0) + (p.out_errors || 0) > 0,
    'is-block': p.stp_blocking,
    'is-logical': p.logical,
  }
}

function portTitle(p, d) {
  const parts = [`${d.hostname} ${shortPort(p.name)}`, `${p.phy_status || '-'}/${p.proto_status || '-'}`]
  if (p.description) parts.push(`描述 ${p.description}`)
  if (p.vlan) parts.push(`${p.mode || ''} VLAN ${p.vlan}`)
  if (p.speed) parts.push(p.speed)
  if (p.neighbor) parts.push(`对端 ${p.neighbor.device} ${p.neighbor.interface || ''}`)
  if (p.terminal_count) parts.push(`${p.terminal_count} 个终端`)
  if (p.in_util || p.out_util) parts.push(`利用率 入${p.in_util}% 出${p.out_util}%`)
  if (p.stp_blocking) parts.push(`STP ${p.stp_state}`)
  return parts.join(' · ')
}

function statusLabel(s) {
  return { free: '空闲', allocated: '已分配', reserved: '保留', observed: '未登记', disabled: '已禁用' }[s] || (s ? '未登记' : '-')
}

// ---------- 端口悬浮信息卡（多行结构化展示，自动避让视口边缘） ----------
const tip = reactive({ visible: false, x: 0, y: 0, port: null, device: null })
const tipEl = ref(null)
let tipX = 0
let tipY = 0

function positionTip() {
  if (!tip.visible) return
  const el = tipEl.value
  const w = el?.offsetWidth || 270
  const h = el?.offsetHeight || 220
  let x = tipX + 16
  let y = tipY + 16
  if (x + w > window.innerWidth - 8) x = tipX - w - 12
  if (y + h > window.innerHeight - 8) y = tipY - h - 12
  tip.x = Math.max(8, x)
  tip.y = Math.max(8, y)
}

function showTip(ev, p, d) {
  if (!p || !d) return
  tipX = ev.clientX
  tipY = ev.clientY
  tip.port = p
  tip.device = d
  tip.visible = true
  requestAnimationFrame(positionTip)
}

function moveTip(ev) {
  if (!tip.visible) return
  tipX = ev.clientX
  tipY = ev.clientY
  positionTip()
}

function hideTip() {
  tip.visible = false
}

async function loadWall() {
  if (!network.value) return
  loading.value = true
  try {
    wall.value = await get(`/api/ops/ports/wall${network.value ? `?network=${encodeURIComponent(network.value)}` : ''}`)
    if (selectedDevice.value) {
      const key = `${selectedDevice.value.network}|${selectedDevice.value.device_ip}`
      const updated = (wall.value.devices || []).find((d) => `${d.network}|${d.device_ip}` === key)
      selectedDevice.value = updated || null
      if (activePort.value && updated) {
        activePort.value = [...updated.ports, ...(updated.logical_ports || [])].find((p) => p.id === activePort.value.id) || null
      }
    }
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

function onNetworkChange(val) {
  setCurrentNetwork(val)
  selectedDevice.value = null
  drawerVisible.value = false
  router.replace({ path: '/ports', query: val ? { network: val } : {} })
  loadWall()
}

function openDevice(d) {
  selectedDevice.value = d
  portFilter.value = 'all'
  portKeyword.value = ''
  router.replace({ path: '/ports', query: { network: d.network, device: d.device_ip } })
  const p = route.query.port
  if (typeof p === 'string' && p) {
    const hit = [...d.ports, ...(d.logical_ports || [])].find((x) => x.name === p || shortPort(x.name) === p)
    if (hit) openPort(hit)
  }
}

function goPortTopology() {
  router.push({ path: '/topology', query: { tab: 'ports', ...(network.value ? { network: network.value } : {}) } })
}
function goDeviceTopology() {
  if (!selectedDevice.value) return
  router.push({ path: '/topology', query: { ...(network.value ? { network: network.value } : {}), focus: selectedDevice.value.device_ip } })
}
function backToWall() {
  selectedDevice.value = null
  drawerVisible.value = false
  activePort.value = null
  router.replace({ path: '/ports', query: network.value ? { network: network.value } : {} })
}

function openPort(p) {
  hideTip()
  activePort.value = p
  drawerVisible.value = true
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success('已复制')
  } catch {
    ElMessage.warning('复制失败，请手动复制')
  }
}

function goDiagnose() {
  const q = primaryTerminal.value?.ip || selectedDevice.value?.device_ip
  if (!q) return
  router.push({ path: '/diagnose', query: { q, network: selectedDevice.value.network } })
}
function goTerminal(t) {
  if (!t?.ip && !t?.mac) return
  router.push({ path: '/terminal', query: { q: t.ip || t.mac, network: selectedDevice.value.network } })
}
function goIpam(t) {
  if (!t?.ip) return
  router.push({ path: '/ipam', query: { q: t.ip, network: selectedDevice.value.network } })
}

watch(
  () => appState.currentNetwork,
  (val) => {
    if (val && val !== network.value) {
      network.value = val
      selectedDevice.value = null
      loadWall()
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
  if (qNet && networks.value.some((n) => n.network === qNet)) setCurrentNetwork(qNet)
  if (!network.value) network.value = appState.networks[0]?.network || ''
  await loadWall()
  const dev = typeof route.query.device === 'string' ? route.query.device : ''
  if (dev) {
    const hit = (wall.value.devices || []).find((d) => d.device_ip === dev)
    if (hit) openDevice(hit)
  }
})
</script>

<style scoped>
.ports-page {
  overflow: auto;
}
.stat-sub {
  font-size: 15px;
  font-weight: 500;
  color: #6b7280;
}
.stat-value.danger {
  color: #dc2626;
}
.wall-toolbar {
  margin-bottom: 12px;
  padding: 10px 14px;
}
.wall-legend {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
  font-size: 11.5px;
  color: #6b7280;
}
.wall-legend span {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.dot {
  width: 9px;
  height: 9px;
  border-radius: 3px;
  display: inline-block;
}
.dot.up { background: #22c55e; }
.dot.down { background: #cbd5e1; }
.dot.warn { background: #f59e0b; }
.dot.block { background: #ef4444; }
.dot.term { background: #3b82f6; }
.wall-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(360px, 1fr));
  gap: 12px;
}
.wall-card {
  padding: 12px 14px;
  cursor: pointer;
  transition: border-color 0.15s, box-shadow 0.15s;
}
.wall-card:hover {
  border-color: #93c5fd;
  box-shadow: 0 6px 18px rgba(37, 99, 235, 0.1);
}
.wall-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 10px;
}
.wall-name {
  font-size: 14px;
  font-weight: 600;
  color: #111827;
  word-break: break-all;
}
.wall-sub {
  font-size: 11.5px;
  color: #6b7280;
  margin-top: 2px;
}
.mini-ports {
  display: flex;
  flex-wrap: wrap;
  gap: 3px;
  padding: 8px;
  background: #f8fafc;
  border-radius: 8px;
  min-height: 52px;
  align-content: flex-start;
}
.mini-port {
  width: 14px;
  height: 14px;
  border-radius: 3px;
  background: #cbd5e1;
  position: relative;
}
.mini-port.st-up { background: #4ade80; }
.mini-port.st-down { background: #cbd5e1; }
.mini-port.st-unknown { background: #e2e8f0; }
.mini-port.has-term { box-shadow: 0 0 0 1.5px #2563eb inset; }
.mini-port.is-high { background: #f59e0b; }
.mini-port.is-err { outline: 1px solid #ef4444; }
.mini-port.is-block { background: #ef4444; }
.wall-foot {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 9px;
  font-size: 12px;
  color: #6b7280;
}
.wall-foot b { color: #111827; }
.wall-foot .danger, .wall-foot .danger b { color: #dc2626; }
.wall-link {
  margin-left: auto;
  color: #2563eb;
}
.device-bar {
  display: flex;
  align-items: center;
  gap: 14px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}
.device-title {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  flex: 1;
  min-width: 240px;
}
.device-name {
  font-size: 16px;
  font-weight: 700;
  color: #111827;
}
.device-counts {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
  font-size: 12px;
  color: #6b7280;
}
.device-counts b { font-size: 15px; margin-right: 2px; }
.dc.up b { color: #16a34a; }
.dc.down b { color: #64748b; }
.dc.term b { color: #2563eb; }
.dc.warn b { color: #d97706; }
.dc.err b { color: #dc2626; }
.dc.logical b { color: #7c3aed; }
.section-head {
  display: flex;
  align-items: baseline;
  gap: 10px;
  flex-wrap: wrap;
  margin: 4px 2px 8px;
}
.section-title {
  font-size: 13px;
  font-weight: 600;
  color: #334155;
}
.section-head.logical-head {
  margin-top: 18px;
  padding-top: 14px;
  border-top: 1px dashed #e2e8f0;
}
.port-tile.is-logical {
  border-left-color: #8b5cf6;
  border-top-style: dashed;
  border-right-style: dashed;
  border-bottom-style: dashed;
  background: #faf8ff;
}
.port-tile.is-logical.st-down { opacity: 0.72; }
.port-tile.is-logical.selected { border-color: #7c3aed; box-shadow: 0 0 0 2px rgba(124, 58, 237, 0.22); }
.port-tile.is-logical .pt-name { font-size: 11.5px; }
.panel-toolbar {
  margin-bottom: 12px;
  padding: 10px 14px;
}
.port-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(136px, 1fr));
  gap: 8px;
}
.port-tile {
  border: 1px solid #e2e8f0;
  border-radius: 9px;
  padding: 8px 9px;
  background: #fff;
  cursor: pointer;
  transition: transform 0.12s, box-shadow 0.12s, border-color 0.12s;
  min-height: 74px;
  display: flex;
  flex-direction: column;
  gap: 4px;
  border-left: 3px solid #cbd5e1;
}
.port-tile:hover {
  transform: translateY(-1px);
  box-shadow: 0 6px 16px rgba(15, 23, 42, 0.1);
  border-color: #93c5fd;
}
.port-tile.st-up { border-left-color: #22c55e; }
.port-tile.st-down { border-left-color: #cbd5e1; opacity: 0.78; }
.port-tile.is-high { background: #fffbeb; border-left-color: #f59e0b; }
.port-tile.is-err { box-shadow: 0 0 0 1px #fca5a5 inset; }
.port-tile.is-block { background: #fef2f2; border-left-color: #ef4444; }
.port-tile.selected { border-color: #2563eb; box-shadow: 0 0 0 2px rgba(37, 99, 235, 0.22); }
.pt-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 4px;
}
.pt-name {
  font-size: 12px;
  font-weight: 600;
  color: #1f2937;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.pt-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #94a3b8;
  flex-shrink: 0;
}
.st-up .pt-dot { background: #22c55e; }
.st-down .pt-dot { background: #cbd5e1; }
.is-block .pt-dot { background: #ef4444; }
.pt-mid {
  font-size: 11px;
  color: #6b7280;
  min-height: 15px;
  overflow: hidden;
}
.pt-terms {
  color: #1d4ed8;
  font-weight: 500;
}
.pt-neighbor {
  display: inline-block;
  max-width: 100%;
  color: #475569;
}
.pt-empty {
  display: inline-block;
  max-width: 100%;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.pt-bottom {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 10.5px;
  color: #94a3b8;
  margin-top: auto;
}
.pt-err {
  color: #dc2626;
  font-weight: 600;
  margin-left: auto;
}
.panel-foot {
  margin-top: 10px;
  text-align: right;
}
.empty-guide {
  display: flex;
  align-items: center;
  justify-content: center;
}
.pd-summary {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 10px;
  font-size: 12px;
  color: #4b5563;
}
.pd-actions {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}
.pd-sub {
  font-size: 13px;
  font-weight: 600;
  color: #374151;
  margin: 10px 0 8px;
}
html.dark .wall-name, html.dark .device-name, html.dark .pt-name { color: #f1f5f9; }
html.dark .port-tile { background: #111827; border-color: #1f2937; }
html.dark .mini-ports { background: #0f172a; }
html.dark .wall-foot b { color: #e5e7eb; }
html.dark .port-tile.is-logical { background: #17132a; border-color: #322a52; }
.port-tip {
  position: fixed;
  z-index: 3000;
  width: 290px;
  max-width: calc(100vw - 16px);
  padding: 10px 12px 8px;
  border-radius: 10px;
  background: rgba(15, 23, 42, 0.96);
  color: #e2e8f0;
  font-size: 12px;
  line-height: 1.5;
  box-shadow: 0 12px 32px rgba(2, 6, 23, 0.38), 0 0 0 1px rgba(148, 163, 184, 0.18);
  pointer-events: none;
}
.ptip-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 2px;
}
.ptip-name {
  font-size: 13px;
  font-weight: 600;
  color: #f8fafc;
  word-break: break-all;
}
.ptip-state {
  flex-shrink: 0;
  padding: 1px 7px;
  border-radius: 999px;
  font-size: 10.5px;
  font-weight: 700;
  letter-spacing: 0.02em;
}
.ptip-state.ps-up { background: rgba(34, 197, 94, 0.2); color: #86efac; }
.ptip-state.ps-down { background: rgba(148, 163, 184, 0.2); color: #cbd5e1; }
.ptip-state.ps-unknown { background: rgba(245, 158, 11, 0.2); color: #fcd34d; }
.ptip-dev {
  font-size: 11px;
  color: #94a3b8;
  padding-bottom: 6px;
  margin-bottom: 6px;
  border-bottom: 1px solid rgba(148, 163, 184, 0.18);
  word-break: break-all;
}
.ptip-rows {
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.ptip-row {
  display: flex;
  align-items: flex-start;
  gap: 8px;
}
.ptip-k {
  flex: 0 0 58px;
  color: #94a3b8;
  font-size: 11px;
  padding-top: 1px;
}
.ptip-v {
  flex: 1;
  min-width: 0;
  color: #f1f5f9;
  word-break: break-word;
}
.ptip-v.err { color: #fca5a5; font-weight: 600; }
.ptip-foot {
  margin-top: 7px;
  padding-top: 6px;
  border-top: 1px solid rgba(148, 163, 184, 0.18);
  font-size: 10.5px;
  color: #64748b;
}

html.dark .section-title { color: #e2e8f0; }
html.dark .section-head.logical-head { border-top-color: #1f2937; }
</style>
