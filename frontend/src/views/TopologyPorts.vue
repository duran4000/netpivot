<template>
  <div ref="fsRoot" class="page topology-page" :class="{ 'fs-mode': fsMode, 'embedded-topo': embedded }">
    <div v-if="!embedded" class="page-header">
      <div>
        <h2 class="page-title">端口拓扑</h2>
        <div class="page-subtitle">基于 AntV X6 的端口级拓扑：设备面板展示真实端口与状态，链路由 LLDP 记录精确连接到端口，支持拖拽调整与布局保存</div>
      </div>
      <div class="toolbar-row">
        <el-select v-model="network" placeholder="选择网络" filterable style="width: 200px" @change="onNetworkChange">
          <el-option v-for="n in networks" :key="n.network" :label="`${n.network}（${n.devices} 台）`" :value="n.network" />
        </el-select>
        <el-button :icon="Refresh" :loading="loading" @click="loadAll">刷新</el-button>
      </div>
    </div>

    <div v-if="graph" class="toolbar-row toolbar-card card card-pad">
      <el-radio-group v-model="direction" size="small" @change="onDirectionChange">
        <el-radio-button value="TB" title="纵向层次布局">纵向</el-radio-button>
        <el-radio-button value="LR" title="横向层次布局">横向</el-radio-button>
      </el-radio-group>
      <el-button size="small" @click="runAutoLayout">自动布局</el-button>
      <el-select v-model="edgeStyle" size="small" style="width: 132px" title="连线样式">
        <el-option label="连线：曲线" value="curve" />
        <el-option label="连线：折线" value="orth" />
      </el-select>
      <el-select v-model="spacingPreset" size="small" style="width: 132px" title="视图密度预设" @change="onSpacingChange">
        <el-option label="视图：紧凑" value="compact" />
        <el-option label="视图：标准" value="standard" />
        <el-option label="视图：舒展" value="wide" />
      </el-select>
      <el-button size="small" :icon="QuestionFilled" title="查看操作帮助" @click="helpDialog = true">帮助</el-button>
      <el-button size="small" title="撤销 (Ctrl+Z)" @click="canvasRef?.undo()">↶</el-button>
      <el-button size="small" title="重做 (Ctrl+Y)" @click="canvasRef?.redo()">↷</el-button>
      <el-button v-if="canManage" size="small" type="warning" plain @click="manualDialog = true">补充链路</el-button>
      <el-button v-if="canManage" size="small" :type="connectMode ? 'primary' : 'default'" plain @click="toggleConnectMode">
        {{ connectMode ? '退出连线' : '手工连线' }}
      </el-button>
      <span v-if="connectMode" class="muted" style="font-size: 12px; color: #0ea5e9">
        从一台设备的端口按住拖拽到另一台设备的端口即可建立手工链路
      </span>
      <recent-search-input v-model="search" history-key="topology.ports.search" placeholder="搜索设备 / IP / 端口 / 描述 / 对端" clearable style="width: 240px"
        @keyup.enter="doSearch" @clear="doSearch" @select="doSearch()">
        <template #prefix><el-icon><Search /></el-icon></template>
      </recent-search-input>
      <el-button :icon="Search" @click="doSearch">搜索</el-button>
      <el-checkbox v-model="showUnmanaged">未纳管设备</el-checkbox>
      <template v-if="canManage">
        <el-button size="small" :loading="savingLayout" @click="saveLayout">保存布局</el-button>
        <el-button v-if="savedMeta.updated_at" size="small" text type="warning" @click="resetLayout">重置布局</el-button>
      </template>
      <div class="flex1"></div>
      <span class="muted">
        设备 {{ stat.devices }} · 端口 {{ stat.ports }} · 链路 {{ stat.links }}
        <template v-if="stat.manual"> · 手工/补充 {{ stat.manual }}</template>
      </span>
      <el-button size="default" :icon="FullScreen" :title="fsMode ? '退出全屏 (Esc)' : '全屏显示端口拓扑'" @click="toggleFullscreen">
        {{ fsMode ? '退出全屏' : '全屏' }}
      </el-button>
      <el-dropdown @command="onExport">
        <el-button type="primary" size="default" :icon="Download">
          导出<el-icon class="el-icon--right"><ArrowDown /></el-icon>
        </el-button>
        <template #dropdown>
          <el-dropdown-menu>
            <el-dropdown-item command="png">导出 PNG 图片</el-dropdown-item>
            <el-dropdown-item command="svg">导出 SVG 矢量图</el-dropdown-item>
          </el-dropdown-menu>
        </template>
      </el-dropdown>
    </div>

    <el-alert v-if="largeTopo" type="info" :closable="false" show-icon style="margin-bottom: 8px"
      title="当前拓扑规模较大，建议切换「视图：紧凑」并使用折线，或通过搜索/选择网络缩小展示范围，以获得更流畅的交互。" />
    <div v-if="graph" class="topo-body">
      <div ref="graphWrapRef" class="card graph-wrap" v-loading="loading">
        <PortTopologyX6
          ref="canvasRef"
          :key="canvasKey"
          :graph="displayGraph"
          :wall="wall"
          :positions="effectivePositions"
          :direction="direction"
          :edge-style="edgeStyle"
          :spacing="spacing"
          :search="search"
          :connect-mode="connectMode"
          :path-node-ids="activePath.nodeIds"
          :path-edge-ids="activePath.edgeIds"
          @select-node="onSelectNode"
          @select-edge="onSelectEdge"
          @select-cleared="onSelectCleared"
          @connect-request="onConnectRequest"
          @device-action="onDeviceAction"
          @edge-action="onEdgeAction"
        />
        <div
          v-if="legend.visible"
          ref="legendRef"
          class="graph-legend"
          :class="{ dragging: dragType === 'legend' }"
          :style="{ left: legend.x + 'px', top: legend.y + 'px' }"
          title="按住拖动可调整图例位置"
          @mousedown="startDrag('legend', $event)"
        >
          <span class="legend-item"><i class="dot up"></i>UP</span>
          <span class="legend-item"><i class="dot down"></i>DOWN</span>
          <span class="legend-item"><i class="dot unknown"></i>未知</span>
          <span class="legend-item"><i class="dot warn"></i>高负载/错包/阻塞</span>
          <span class="legend-item"><i class="led linked"></i>有链路端口</span>
          <span class="legend-item"><i class="line mutual"></i>双向确认</span>
          <span class="legend-item"><i class="line oneway"></i>单向</span>
          <span class="legend-item"><i class="line manual"></i>手工链路</span>
          <span class="legend-item"><i class="line transit"></i>经传输补充链路</span>
          <span class="legend-tip">拖节点调整 · 空白处拖动平移 · 滚轮缩放 · Ctrl+Z 撤销</span>
          <button type="button" class="legend-close" title="隐藏图例" @mousedown.stop @click="hideLegend">×</button>
        </div>
        <el-button v-else class="legend-restore" size="small" round title="显示图例" @click="showLegend">显示图例</el-button>
      </div>

      <div
        class="card detail-panel"
        :class="{ 'fs-hidden': fsMode && detailHidden, 'fs-floating': fsMode }"
        :style="fsMode ? { transform: `translate(${detailOffset.x}px, ${detailOffset.y}px)` } : undefined"
      >
        <div v-if="fsMode" class="panel-dragbar" title="按住拖动可移动详情面板" @mousedown="startDrag('detail', $event)">
          <span class="drag-grip">⠿ 拖动面板</span>
          <el-button link size="small" @mousedown.stop @click="detailHidden = true">隐藏</el-button>
        </div>
        <template v-if="selectedNode">
          <div class="detail-title">
            <span class="detail-name">{{ selectedNode.label }}</span>
            <el-tag size="small" :type="selectedNode.managed ? 'success' : 'info'">
              {{ selectedNode.managed ? '已纳管' : '未纳管' }}
            </el-tag>
          </div>
          <el-descriptions :column="1" size="small" border>
            <el-descriptions-item label="IP">{{ selectedNode.ip || '-' }}</el-descriptions-item>
            <el-descriptions-item label="角色">
              <el-tag size="small" :color="roleColors[selectedNode.role]" effect="dark" class="role-tag">
                {{ roleLabels[selectedNode.role] || selectedNode.role }}
              </el-tag>
            </el-descriptions-item>
            <el-descriptions-item label="厂商 / 型号">
              {{ selectedNode.vendor || '-' }} {{ selectedNode.model || '' }}
            </el-descriptions-item>
            <el-descriptions-item label="物理端口">
              <template v-if="selectedNode.counts.total">
                显示 {{ selectedNode.counts.shown }} / 共 {{ selectedNode.counts.total }}
                <span v-if="selectedNode.counts.hidden" class="muted">（隐藏 {{ selectedNode.counts.hidden }}）</span>
                <div class="port-count-line">
                  <span class="pc up">UP {{ selectedNode.counts.up }}</span>
                  <span class="pc down">DOWN {{ selectedNode.counts.down }}</span>
                  <span v-if="selectedNode.counts.warn" class="pc warn">异常 {{ selectedNode.counts.warn }}</span>
                  <span class="pc link">链路 {{ selectedNode.counts.linked }}</span>
                </div>
              </template>
              <span v-else class="muted">{{ selectedNode.hasWall ? '无物理端口' : '端口快照未采集' }}</span>
            </el-descriptions-item>
            <el-descriptions-item label="链路数量">{{ neighborLinks.length }}</el-descriptions-item>
          </el-descriptions>
          <div class="radial-hint">
            <el-icon><Connection /></el-icon>
            在设备上点击右键可打开圆盘菜单：端口面板、终端追踪、排障诊断、复制信息、设为路径起终点
          </div>

          <div class="detail-sub">端口级链路</div>
          <div class="neighbor-list">
            <div v-for="l in neighborLinks" :key="l.id" class="neighbor-item" @click="focusNeighbor(l)">
              <div class="neighbor-name">{{ otherName(l) }}</div>
              <div class="neighbor-port mono">
                {{ shortPort(minePortRaw(l)) || '端口未取到' }} ⇄ {{ shortPort(otherPortRaw(l)) || '端口未取到' }}
                <el-tag v-if="!l.mutual" size="small" type="warning" effect="plain">单向</el-tag>
                <el-tag v-if="l.aggregated" size="small" type="info" effect="plain">并行×{{ l.parallelCount }}</el-tag>
              </div>
            </div>
            <div v-if="!neighborLinks.length" class="muted">暂无 LLDP 链路</div>
          </div>
        </template>

        <template v-else-if="selectedEdge">
          <div class="detail-title"><span class="detail-name">链路详情</span></div>
          <el-descriptions :column="1" size="small" border>
            <el-descriptions-item label="源设备">{{ nodeName(selectedEdge.source) }}</el-descriptions-item>
            <el-descriptions-item label="源端口">
              <span class="mono">{{ shortPort(selectedEdge.sourcePortName) || '-' }}</span>
              <span v-if="selectedEdge.sourcePortName" class="muted port-full">（{{ selectedEdge.sourcePortName }}）</span>
            </el-descriptions-item>
            <el-descriptions-item label="目的设备">{{ nodeName(selectedEdge.target) }}</el-descriptions-item>
            <el-descriptions-item label="目的端口">
              <span class="mono">{{ shortPort(selectedEdge.targetPortName) || '-' }}</span>
              <span v-if="selectedEdge.targetPortName" class="muted port-full">（{{ selectedEdge.targetPortName }}）</span>
            </el-descriptions-item>
            <el-descriptions-item label="双向确认">
              <el-tag size="small" :type="selectedEdge.mutual ? 'success' : 'warning'">
                {{ selectedEdge.mutual ? '双向' : '单向' }}
              </el-tag>
            </el-descriptions-item>
            <el-descriptions-item label="并行链路">{{ selectedEdge.parallelCount }}</el-descriptions-item>
            <template v-if="selectedEdge.manual">
              <el-descriptions-item label="链路类型">
                <el-tag size="small" :type="selectedEdge.linkType === 'manual' ? 'primary' : 'warning'" effect="plain">
                  {{ selectedEdge.linkType === 'manual' ? '手工链路' : '补充链路' }}
                </el-tag>
                {{ selectedEdge.transportLabel || (selectedEdge.linkType === 'manual' ? '手工链路' : '经传输链路') }}
              </el-descriptions-item>
              <el-descriptions-item v-if="selectedEdge.circuitNo" label="电路编号">{{ selectedEdge.circuitNo }}</el-descriptions-item>
              <el-descriptions-item v-if="selectedEdge.transportDesc" label="传输说明">{{ selectedEdge.transportDesc }}</el-descriptions-item>
              <el-descriptions-item v-if="selectedEdge.bandwidth" label="带宽">{{ selectedEdge.bandwidth }}</el-descriptions-item>
              <el-descriptions-item v-if="selectedEdge.remark" label="备注">{{ selectedEdge.remark }}</el-descriptions-item>
            </template>
          </el-descriptions>
          <div class="radial-hint">
            <el-icon><Connection /></el-icon>
            在连线上点击右键可打开圆盘菜单：定位源/目的设备、复制链路信息{{ selectedEdge.manual && selectedEdge.manualId ? '、删除链路' : '' }}
          </div>
        </template>

        <template v-else>
          <div class="detail-title"><span class="detail-name">端口拓扑概览</span></div>
          <el-descriptions :column="1" size="small" border>
            <el-descriptions-item label="设备节点">{{ stat.devices }}</el-descriptions-item>
            <el-descriptions-item label="已纳管 / 未纳管">{{ stat.managed }} / {{ stat.devices - stat.managed }}</el-descriptions-item>
            <el-descriptions-item label="端口总数">{{ stat.ports }}</el-descriptions-item>
            <el-descriptions-item label="链路总数">{{ stat.links }}</el-descriptions-item>
            <el-descriptions-item label="双向确认">{{ stat.mutual }}</el-descriptions-item>
            <el-descriptions-item label="手工 / 补充链路">{{ stat.manual }}</el-descriptions-item>
            <el-descriptions-item label="未取到端口的链路">{{ stat.portless }}</el-descriptions-item>
          </el-descriptions>

          <div class="detail-sub">路径查询（LLDP + 手工 / 补充链路）</div>
          <div class="path-box">
            <el-select v-model="pathFrom" filterable placeholder="起点设备" size="small" style="width: 100%">
              <el-option v-for="n in pathNodeOptions" :key="n.id" :label="n.label" :value="n.id" />
            </el-select>
            <el-select v-model="pathTo" filterable placeholder="终点设备" size="small" style="width: 100%">
              <el-option v-for="n in pathNodeOptions" :key="n.id" :label="n.label" :value="n.id" />
            </el-select>
            <div class="path-actions">
              <el-button size="small" type="primary" plain :disabled="!pathFrom || !pathTo || pathFrom === pathTo" @click="runPathQuery">
                查询最短路径
              </el-button>
              <el-button v-if="activePath.edgeIds.length" size="small" text @click="clearPath">清除高亮</el-button>
              <el-button v-if="pathFrom || pathTo" size="small" text @click="swapPath">对调起终点</el-button>
            </div>
            <template v-if="pathResult">
              <div class="path-summary" :class="{ fail: !pathResult.found }">{{ pathResult.summary }}</div>
              <div v-if="pathResult.found" class="path-hops">
                <div v-for="(h, i) in pathResult.hops" :key="i" class="path-hop" @click="canvasRef?.selectEdgeById(h.edgeId)">
                  <span class="hop-idx">{{ i + 1 }}</span>
                  <span class="hop-text">{{ h.text }}</span>
                  <el-tag size="small" :type="h.tagType" effect="plain">{{ h.tag }}</el-tag>
                </div>
              </div>
            </template>
          </div>

          <div class="detail-sub">操作提示</div>
          <ul class="tips">
            <li>节点面板展示设备真实端口排布，圆点表示端口状态</li>
            <li>蓝框端口表示有 LLDP 链路接入，连线精确连到对应端口</li>
            <li>单击设备高亮它的所有链路，单击链路查看端口详情</li>
            <li>右键设备或链路打开圆盘菜单：快照文本 / 解析信息 / 端口面板 / 终端追踪 / 排障诊断 / 复制 / 定位 / 删除等快捷操作</li>
            <li>拖拽节点调整位置，管理员可保存布局</li>
            <li>滚轮缩放、空白处拖动平移，右侧缩略图可快速定位</li>
          </ul>
        </template>
      </div>

      <el-button
        v-if="fsMode && detailHidden"
        class="detail-restore"
        type="primary"
        size="small"
        round
        @click="detailHidden = false"
      >显示设备详情</el-button>
    </div>

    <div v-else-if="!loading" class="card card-pad empty-guide">
      <el-empty description="当前网络暂无拓扑数据，请先解析该网络的快照" :image-size="78">
        <el-button v-if="network" type="primary" @click="$router.push({ path: '/snapshots', query: { network } })">前往快照管理</el-button>
      </el-empty>
    </div>

    <ManualLinksDialog v-model="manualDialog" :network="network" @changed="onManualLinksChanged" />
    <DeviceSnapshotDialog
      v-model="snapDialog.visible"
      :network="network"
      :ip="snapDialog.ip"
      :label="snapDialog.label"
      :initial-tab="snapDialog.tab"
    />

    <el-dialog v-model="connectDialog.visible" title="建立手工链路" width="560px">
      <el-alert type="info" :closable="false" show-icon style="margin-bottom: 12px"
        title="已在拓扑图上拖拽选出两端端口，确认后将保存为“手工链路”并显示在拓扑图中。" />
      <el-descriptions :column="1" border size="small" style="margin-bottom: 12px">
        <el-descriptions-item label="A 端">
          {{ connectDialog.a.label }}（{{ connectDialog.a.ip }}）端口 <span class="mono">{{ connectDialog.a.portName }}</span>
        </el-descriptions-item>
        <el-descriptions-item label="B 端">
          {{ connectDialog.b.label }}（{{ connectDialog.b.ip }}）端口 <span class="mono">{{ connectDialog.b.portName }}</span>
        </el-descriptions-item>
      </el-descriptions>
      <el-form label-width="78px" size="small">
        <el-form-item label="链路标签">
          <el-input v-model="connectDialog.label" placeholder="手工链路" maxlength="120" />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="connectDialog.remark" type="textarea" :rows="2" maxlength="500" placeholder="可选：说明该手工链路用途" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="connectDialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="connectDialog.saving" @click="submitConnect">保存手工链路</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="helpDialog" title="端口拓扑操作帮助" width="620px">
      <div class="help-list">
        <div class="help-item"><b>调整布局</b>：拖拽设备卡片移动到合适位置；按住空白处拖动可平移画布，滚轮缩放。</div>
        <div class="help-item"><b>视图预设</b>：左上「视图」可在紧凑 / 标准 / 舒展之间切换，自动按整图中心缩放间距。</div>
        <div class="help-item"><b>连线样式</b>：折线适合端口密集的对齐场景，曲线更易区分交叉链路（曲线模式下端口标注自动避让）。</div>
        <div class="help-item"><b>查找设备</b>：搜索框支持设备名 / IP / 端口 / 描述 / 对端名称，回车后自动定位并高亮匹配设备。</div>
        <div class="help-item"><b>端口详情</b>：点击设备卡片查看端口状态、负载、错包与 LLDP 对端；点击连线查看两端端口与链路属性。</div>
        <div class="help-item"><b>路径查询</b>：在详情面板选择起止设备，可高亮两端之间的最短链路路径并查看跳数。</div>
        <div class="help-item"><b>保存布局</b>：管理员调整后可「保存布局」，下次进入自动恢复；「重置布局」恢复自动布局。</div>
        <div class="help-item"><b>快捷键</b>：Ctrl+Z 撤销、Ctrl+Y 重做、Esc 退出全屏或手工连线模式。</div>
      </div>
      <template #footer>
        <el-button type="primary" @click="helpDialog = false">知道了</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh, Search, Download, ArrowDown, Connection, FullScreen, QuestionFilled } from '@element-plus/icons-vue'
import PortTopologyX6 from '../components/PortTopologyX6.vue'
import ManualLinksDialog from '../components/ManualLinksDialog.vue'
import DeviceSnapshotDialog from '../components/DeviceSnapshotDialog.vue'
import { get, post, put, del, qs, shortPort, ROLE_COLORS, ROLE_LABELS } from '../api'
import { appState, refreshOverview, setCurrentNetwork } from '../store'
import type { DeviceSpec, LinkSpec, PositionMap, TopoEdge, TopoGraph, WallData } from '../x6/portTopology'

const props = defineProps<{ embedded?: boolean }>()
const embedded = computed(() => Boolean(props.embedded))
const route = useRoute()
const router = useRouter()
const networks = computed(() => appState.networks || [])
const canManage = computed(() => appState.auth.user?.role === 'admin')
const network = ref(appState.currentNetwork || '')
const graph = ref<TopoGraph | null>(null)
const wall = ref<WallData | null>(null)
const loading = ref(false)
const direction = ref<'TB' | 'LR'>('TB')
const edgeStyle = ref<'orth' | 'curve'>('curve')
const spacingPreset = ref<'compact' | 'standard' | 'wide'>('standard')
const spacing = computed(() => ({ compact: 0.82, standard: 1, wide: 1.3 })[spacingPreset.value])
const helpDialog = ref(false)
function onSpacingChange() {
  nextTick(() => runAutoLayout())
}
const search = ref('')
function doSearch() {
  const text = String(search.value || '').trim()
  const res = canvasRef.value?.searchNow?.()
  if (!text) return
  const count = Number(res?.count || 0)
  if (count > 0) ElMessage.success(`匹配 ${count} 台设备，已定位到：${res?.label || text}`)
  else ElMessage.warning(`未找到匹配「${text}」的设备、端口或对端`)
}
const showUnmanaged = ref(false)
const selectedNode = ref<DeviceSpec | null>(null)
const selectedEdge = ref<LinkSpec | null>(null)
const canvasRef = ref<InstanceType<typeof PortTopologyX6> | null>(null)
const fsRoot = ref<HTMLElement | null>(null)
const fsMode = ref(false)
let usingNativeFs = false
// 图例浮层（可拖拽 / 隐藏，位置持久化到本地）与全屏模式下的详情面板浮层（可拖拽 / 隐藏）
const graphWrapRef = ref<HTMLElement | null>(null)
const legendRef = ref<HTMLElement | null>(null)
const legend = reactive({ visible: true, x: 14, y: 12 })
const detailHidden = ref(false)
const detailOffset = reactive({ x: 0, y: 0 })
const dragType = ref<'' | 'legend' | 'detail'>('')
const LEGEND_PREF_KEY = 'np_port_topo_legend_v1'
let dragState: {
  type: 'legend' | 'detail'
  startX: number
  startY: number
  baseX: number
  baseY: number
  rect?: DOMRect
} | null = null
const manualDialog = ref(false)
const snapDialog = reactive({ visible: false, ip: '', label: '', tab: 'parsed' })
const connectMode = ref(false)
const connectDialog = reactive({
  visible: false, saving: false, label: '手工链路', remark: '',
  a: { id: '', ip: '', label: '', portKey: '', portName: '' },
  b: { id: '', ip: '', label: '', portKey: '', portName: '' },
})

const savedPositions = ref<PositionMap>({})
const savedMeta = ref<{ updated_at?: string; updated_by?: string }>({})
const tempPositions = ref<PositionMap>({})
const savingLayout = ref(false)
const roleColors = ROLE_COLORS
const roleLabels = ROLE_LABELS
/** 数据加载完成后才更新，保证 X6 画布用新数据重建，而不是先挂载旧数据 */
const loadedNetwork = ref('')
const dataVersion = ref(0)

const canvasKey = computed(() => `${loadedNetwork.value}|${showUnmanaged.value}|${dataVersion.value}`)

const displayGraph = computed<TopoGraph | null>(() => {
  const g = graph.value
  if (!g) return null
  if (showUnmanaged.value) return g
  const nodes = g.nodes.filter((n) => n.managed)
  const ids = new Set(nodes.map((n) => n.id))
  return { ...g, nodes, edges: g.edges.filter((e) => ids.has(e.source) && ids.has(e.target)) }
})

const effectivePositions = computed<PositionMap>(() => ({
  ...savedPositions.value,
  ...tempPositions.value,
}))

const largeTopo = computed(() => {
  const g = displayGraph.value
  if (!g) return false
  return g.nodes.length > 150 || g.edges.length > 450
})

const stat = computed(() => {
  const g = displayGraph.value
  if (!g) return { devices: 0, managed: 0, ports: 0, links: 0, mutual: 0, portless: 0, manual: 0 }
  const ips = new Set(g.nodes.map((n) => n.ip).filter(Boolean))
  let ports = 0
  for (const d of wall.value?.devices || []) {
    if (ips.has(d.device_ip)) ports += Number(d.counts?.total) || 0
  }
  return {
    devices: g.nodes.length,
    managed: g.nodes.filter((n) => n.managed).length,
    ports,
    links: g.edges.length,
    mutual: g.edges.filter((e) => e.mutual).length,
    portless: g.edges.filter((e) => !e.sourcePort || !e.targetPort).length,
    manual: g.edges.filter((e) => e.manual).length,
  }
})

// ---------- 路径查询（LLDP + 手工/补充链路） ----------
const pathFrom = ref('')
const pathTo = ref('')
const activePath = reactive({ nodeIds: [] as string[], edgeIds: [] as string[] })
const pathResult = ref<{
  found: boolean
  summary: string
  hops: Array<{ edgeId: string; text: string; tag: string; tagType: 'primary' | 'warning' | 'success' | 'info' }>
} | null>(null)

const pathNodeOptions = computed(() => {
  const nodes = [...(displayGraph.value?.nodes || [])]
  nodes.sort((a, b) => {
    const am = a.managed !== b.managed ? (a.managed ? -1 : 1) : 0
    if (am) return am
    return String(a.label || '').localeCompare(String(b.label || ''))
  })
  return nodes.map((n) => {
    const ips = [n.ip, ...(n.attachedIps || [])].filter(Boolean).join(' / ')
    return { id: n.id, label: `${n.label}${ips ? ' · ' + ips : ''}${n.managed ? '' : '（未纳管）'}` }
  })
})

function clearPath() {
  activePath.nodeIds = []
  activePath.edgeIds = []
  pathResult.value = null
}

function swapPath() {
  const a = pathFrom.value
  pathFrom.value = pathTo.value
  pathTo.value = a
  clearPath()
}

function runPathQuery() {
  const g = displayGraph.value
  if (!g || !pathFrom.value || !pathTo.value) return
  if (pathFrom.value === pathTo.value) {
    ElMessage.warning('起点和终点不能是同一台设备')
    return
  }
  const adj = new Map<string, Array<{ node: string; edge: TopoEdge }>>()
  for (const n of g.nodes) adj.set(n.id, [])
  for (const e of g.edges) {
    if (!adj.has(e.source) || !adj.has(e.target)) continue
    adj.get(e.source)!.push({ node: e.target, edge: e })
    adj.get(e.target)!.push({ node: e.source, edge: e })
  }
  const prev = new Map<string, { node: string; edge: TopoEdge }>()
  const queue = [pathFrom.value]
  prev.set(pathFrom.value, { node: '', edge: null as any })
  while (queue.length && !prev.has(pathTo.value)) {
    const cur = queue.shift()!
    for (const nb of adj.get(cur) || []) {
      if (prev.has(nb.node)) continue
      prev.set(nb.node, { node: cur, edge: nb.edge })
      queue.push(nb.node)
    }
  }
  if (!prev.has(pathTo.value)) {
    clearPath()
    pathResult.value = { found: false, summary: `未找到从「${nodeName(pathFrom.value)}」到「${nodeName(pathTo.value)}」的连通路径（可检查是否缺少 LLDP 或手工/补充链路）`, hops: [] }
    return
  }
  const nodeIds: string[] = []
  const edges: TopoEdge[] = []
  let cur = pathTo.value
  while (cur) {
    nodeIds.unshift(cur)
    const p = prev.get(cur)!
    if (!p.node) break
    edges.unshift(p.edge)
    cur = p.node
  }
  activePath.nodeIds = nodeIds
  activePath.edgeIds = edges.map((e) => e.id)
  const hops = edges.map((e) => {
    const isManual = Boolean(e.manual)
    const kindManual = isManual && (e.linkType === 'manual' || e.kind === 'manual')
    const tag = isManual ? (kindManual ? '手工' : '经传输') : (e.mutual ? 'LLDP' : 'LLDP(单向)')
    const tagType: 'primary' | 'warning' | 'success' | 'info' = isManual ? (kindManual ? 'primary' : 'warning') : 'success'
    const text = `${nodeName(e.source)} [${shortPort(e.sourcePort) || '-'}] ⇄ ${nodeName(e.target)} [${shortPort(e.targetPort) || '-'}]`
    return { edgeId: e.id, text, tag, tagType }
  })
  const manualCount = edges.filter((e) => e.manual).length
  pathResult.value = {
    found: true,
    summary: `共 ${edges.length} 跳，经过 ${nodeIds.length} 台设备${manualCount ? `（其中手工/补充链路 ${manualCount} 条）` : ''}`,
    hops,
  }
}

const nodeNameMap = computed(() => {
  const m: Record<string, string> = {}
  for (const n of graph.value?.nodes || []) m[n.id] = n.label || n.ip || n.id
  return m
})

const neighborLinks = computed(() => {
  const id = selectedNode.value?.id
  if (!id || !graph.value) return []
  return graph.value.edges.filter((e) => e.source === id || e.target === id)
})

function fmtTime(t?: string) {
  if (!t) return ''
  return String(t).slice(0, 16)
}

function nodeName(id: string) {
  return nodeNameMap.value[id] || id
}

function otherId(l: { source: string; target: string }) {
  return l.source === selectedNode.value?.id ? l.target : l.source
}

function otherName(l: { source: string; target: string }) {
  return nodeName(otherId(l))
}

/** 设备详情里的链路列表来自原始拓扑边（含未纳管对端），端口字段名为 sourcePort / targetPort */
function minePortRaw(l: TopoEdge) {
  return l.source === selectedNode.value?.id ? l.sourcePort : l.targetPort
}

function otherPortRaw(l: TopoEdge) {
  return l.source === selectedNode.value?.id ? l.targetPort : l.sourcePort
}

function onSelectNode(dev: DeviceSpec | null) {
  selectedNode.value = dev
  if (dev) selectedEdge.value = null
}

function onSelectEdge(link: LinkSpec | null) {
  selectedEdge.value = link
  if (link) selectedNode.value = null
}

function onSelectCleared() {
  selectedNode.value = null
  selectedEdge.value = null
}

async function focusNeighbor(l: LinkSpec | TopoEdge, side?: 'source' | 'target') {
  let targetId = ''
  if (side === 'source') targetId = l.source
  else if (side === 'target') targetId = l.target
  else targetId = selectedNode.value?.id === l.source ? l.target : l.source
  if (!targetId) return
  const visibleIds = new Set((displayGraph.value?.nodes || []).map((n) => n.id))
  if (!visibleIds.has(targetId) && (graph.value?.nodes || []).some((n) => n.id === targetId)) {
    showUnmanaged.value = true
    await nextTick()
  }
  canvasRef.value?.focusNode(targetId)
  canvasRef.value?.selectNodeById?.(targetId)
}

function goPorts(ip: string) {
  router.push({ path: '/ports', query: { network: network.value, device: ip } })
}
function goTerminal(ip: string) {
  router.push({ path: '/terminal', query: { q: ip, ...(network.value ? { network: network.value } : {}) } })
}
function goDiagnose(ip: string) {
  router.push({ path: '/diagnose', query: { q: ip, ...(network.value ? { network: network.value } : {}) } })
}

async function loadData() {
  if (!network.value) return
  loading.value = true
  selectedNode.value = null
  selectedEdge.value = null
  clearPath()
  pathFrom.value = ''
  pathTo.value = ''
  tempPositions.value = {}
  try {
    const [g, w, ly] = await Promise.all([
      get(`/api/topology/${encodeURIComponent(network.value)}`),
      get(`/api/ops/ports/wall${qs({ network: network.value })}`).catch(() => null),
      get(`/api/topology/${encodeURIComponent(network.value)}/x6-layout`).catch(() => ({ positions: {} })),
    ])
    graph.value = g
    wall.value = w && Array.isArray(w.devices) ? w : { devices: [], totals: {} }
    savedPositions.value = ly.positions || {}
    savedMeta.value = { updated_at: ly.updated_at || '', updated_by: ly.updated_by || '' }
    loadedNetwork.value = network.value
    dataVersion.value += 1
  } catch (e) {
    ElMessage.error(e instanceof Error ? e.message : String(e))
    graph.value = null
  } finally {
    loading.value = false
  }
}

function loadAll() {
  return loadData()
}

function onManualLinksChanged() {
  loadData()
}

function openSnapshotDialog(d: any, tab: string) {
  if (!d?.ip) {
    ElMessage.warning('该设备没有 IP 地址，无法查看快照')
    return
  }
  snapDialog.ip = d.ip
  snapDialog.label = d.label || d.ip || ''
  snapDialog.tab = tab === 'text' ? 'text' : 'parsed'
  snapDialog.visible = true
}

function onDeviceAction({ action, device }: any) {
  const d = device || {}
  if (action === 'snapshot') {
    openSnapshotDialog(d, 'text')
  } else if (action === 'info') {
    openSnapshotDialog(d, 'parsed')
  } else if (action === 'ports') {
    if (d.managed && d.ip) goPorts(d.ip)
  } else if (action === 'terminal') {
    if (d.ip) goTerminal(d.ip)
  } else if (action === 'diagnose') {
    if (d.ip) goDiagnose(d.ip)
  } else if (action === 'copy') {
    copyText(`${d.label || ''} ${d.ip || ''}`.trim())
  } else if (action === 'path-from') {
    pathFrom.value = d.id
    clearPath()
    ElMessage.success(`已设为路径起点：${d.label || d.id}`)
  } else if (action === 'path-to') {
    pathTo.value = d.id
    clearPath()
    ElMessage.success(`已设为路径终点：${d.label || d.id}`)
  }
}

function onEdgeAction({ action, link }: any) {
  if (!link) return
  if (action === 'locate-source') {
    canvasRef.value?.focusNode(link.source)
  } else if (action === 'locate-target') {
    canvasRef.value?.focusNode(link.target)
  } else if (action === 'copy') {
    copyText(edgeCopyText(link))
  } else if (action === 'delete') {
    deleteManualLink(link)
  }
}

function edgeCopyText(link: LinkSpec) {
  const base = `${nodeName(link.source)} [${link.sourcePortName || '-'}] ⇄ ${nodeName(link.target)} [${link.targetPortName || '-'}]`
  if (!link.manual) return base
  const kind = link.linkType === 'manual' ? '手工链路' : '补充链路'
  const extra = [link.transportLabel, link.circuitNo, link.transportDesc, link.bandwidth, link.remark].filter(Boolean).join(' · ')
  return `${base} | ${kind}：${extra}`
}

async function copyText(text: string) {
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success('已复制')
  } catch {
    ElMessage.warning('复制失败，请手动复制')
  }
}

function onFullscreenChange() {
  // 浏览器原生全屏被 Esc 或系统退出时，同步退出页面全屏模式
  if (!document.fullscreenElement && fsMode.value && usingNativeFs) {
    usingNativeFs = false
    fsMode.value = false
    refitCanvas()
  }
}

function loadLegendPref() {
  try {
    const saved = JSON.parse(localStorage.getItem(LEGEND_PREF_KEY) || '{}')
    if (typeof saved.x === 'number' && Number.isFinite(saved.x)) legend.x = saved.x
    if (typeof saved.y === 'number' && Number.isFinite(saved.y)) legend.y = saved.y
    if (typeof saved.visible === 'boolean') legend.visible = saved.visible
  } catch {
    /* ignore */
  }
}

function saveLegendPref() {
  try {
    localStorage.setItem(LEGEND_PREF_KEY, JSON.stringify({ x: legend.x, y: legend.y, visible: legend.visible }))
  } catch {
    /* ignore */
  }
}

function clampLegend() {
  const wrap = graphWrapRef.value?.getBoundingClientRect()
  const el = legendRef.value
  if (!wrap || !el) return
  const w = el.offsetWidth || 240
  const h = el.offsetHeight || 36
  legend.x = Math.min(Math.max(4, legend.x), Math.max(4, wrap.width - w - 4))
  legend.y = Math.min(Math.max(4, legend.y), Math.max(4, wrap.height - h - 4))
}

function hideLegend() {
  legend.visible = false
  saveLegendPref()
}

function showLegend() {
  legend.visible = true
  nextTick(() => {
    clampLegend()
    saveLegendPref()
  })
}

function refitCanvas() {
  nextTick(() =>
    setTimeout(() => {
      clampLegend()
      canvasRef.value?.fit?.()
    }, 140),
  )
}

function onDragMove(e: MouseEvent) {
  if (!dragState) return
  const dx = e.clientX - dragState.startX
  const dy = e.clientY - dragState.startY
  if (dragState.type === 'legend') {
    const wrap = graphWrapRef.value?.getBoundingClientRect()
    const el = legendRef.value
    const w = el?.offsetWidth || 240
    const h = el?.offsetHeight || 36
    const maxX = wrap ? Math.max(4, wrap.width - w - 4) : Math.max(4, window.innerWidth - w - 4)
    const maxY = wrap ? Math.max(4, wrap.height - h - 4) : Math.max(4, window.innerHeight - h - 4)
    legend.x = Math.min(Math.max(4, dragState.baseX + dx), maxX)
    legend.y = Math.min(Math.max(4, dragState.baseY + dy), maxY)
  } else {
    const rect = dragState.rect
    if (!rect) return
    const minDx = 8 - rect.left
    const maxDx = window.innerWidth - rect.width - 8 - rect.left
    const minDy = 8 - rect.top
    const maxDy = window.innerHeight - rect.height - 8 - rect.top
    detailOffset.x = dragState.baseX + Math.min(Math.max(dx, minDx), Math.max(minDx, maxDx))
    detailOffset.y = dragState.baseY + Math.min(Math.max(dy, minDy), Math.max(minDy, maxDy))
  }
}

function onDragEnd() {
  if (dragState?.type === 'legend') saveLegendPref()
  dragState = null
  dragType.value = ''
  window.removeEventListener('mousemove', onDragMove)
  window.removeEventListener('mouseup', onDragEnd)
}

function startDrag(type: 'legend' | 'detail', e: MouseEvent) {
  if (e.button !== 0) return
  if (type === 'detail' && !fsMode.value) return
  e.preventDefault()
  const el = type === 'legend'
    ? legendRef.value
    : ((e.currentTarget as HTMLElement | null)?.closest('.detail-panel') as HTMLElement | null)
  dragState = {
    type,
    startX: e.clientX,
    startY: e.clientY,
    baseX: type === 'legend' ? legend.x : detailOffset.x,
    baseY: type === 'legend' ? legend.y : detailOffset.y,
    rect: type === 'detail' && el ? el.getBoundingClientRect() : undefined,
  }
  dragType.value = type
  window.addEventListener('mousemove', onDragMove)
  window.addEventListener('mouseup', onDragEnd)
}

function enterFullscreen() {
  fsMode.value = true
  usingNativeFs = false
  detailHidden.value = false
  detailOffset.x = 0
  detailOffset.y = 0
  document.addEventListener('fullscreenchange', onFullscreenChange)
  const el = fsRoot.value
  if (el?.requestFullscreen) {
    el.requestFullscreen().then(() => { usingNativeFs = true }).catch(() => { usingNativeFs = false })
  }
  refitCanvas()
}

function exitFullscreen() {
  if (document.fullscreenElement) document.exitFullscreen?.().catch(() => {})
  usingNativeFs = false
  fsMode.value = false
  detailHidden.value = false
  detailOffset.x = 0
  detailOffset.y = 0
  document.removeEventListener('fullscreenchange', onFullscreenChange)
  refitCanvas()
}

function toggleFullscreen() {
  if (fsMode.value) exitFullscreen()
  else enterFullscreen()
}

function onGlobalKeydown(e: KeyboardEvent) {
  if (e.key !== 'Escape') return
  // 全屏模式下 Esc 优先退出全屏（原生全屏已由 fullscreenchange 处理）
  if (fsMode.value && !document.fullscreenElement) {
    exitFullscreen()
    e.preventDefault()
    return
  }
  if (connectMode.value) {
    connectMode.value = false
    connectDialog.visible = false
    e.preventDefault()
    return
  }
  if (activePath.edgeIds.length) {
    clearPath()
    e.preventDefault()
  }
}

async function deleteManualLink(link: LinkSpec) {
  if (!link?.manualId || !network.value) return
  const kind = link.linkType === 'manual' ? '手工链路' : '补充链路'
  try {
    await ElMessageBox.confirm(
      `确定删除${kind}：${nodeName(link.source)}(${shortPort(link.sourcePortName) || '-'}) ⇄ ${nodeName(link.target)}(${shortPort(link.targetPortName) || '-'}) 吗？`,
      '删除链路',
      { type: 'warning' },
    )
  } catch {
    return
  }
  try {
    await del(`/api/topology/${encodeURIComponent(network.value)}/manual-links/${link.manualId}`)
    ElMessage.success('链路已删除')
    selectedEdge.value = null
    await loadData()
  } catch (e: any) {
    ElMessage.error(e?.message || String(e))
  }
}

function toggleConnectMode() {
  connectMode.value = !connectMode.value
  if (connectMode.value) {
    ElMessage.info('手工连线：从一台设备的端口按住拖拽到另一台设备的端口')
  }
}

function onConnectRequest(payload: any) {
  if (payload?.source?.portKey === '__same__') {
    ElMessage.warning('暂不支持同一台设备的端口之间手工连线')
    return
  }
  connectDialog.a = { ...payload.source }
  connectDialog.b = { ...payload.target }
  connectDialog.label = '手工链路'
  connectDialog.remark = ''
  connectDialog.visible = true
}

async function submitConnect() {
  if (!network.value) return
  connectDialog.saving = true
  try {
    await post(`/api/topology/${encodeURIComponent(network.value)}/manual-links`, {
      a_device_ip: connectDialog.a.ip,
      a_port: connectDialog.a.portName,
      b_device_ip: connectDialog.b.ip,
      b_port: connectDialog.b.portName,
      label: connectDialog.label || '手工链路',
      remark: connectDialog.remark,
      link_type: 'manual',
    })
    ElMessage.success('手工链路已建立')
    connectDialog.visible = false
    connectMode.value = false
    await loadData()
  } catch (e: any) {
    ElMessage.error(e?.message || String(e))
  } finally {
    connectDialog.saving = false
  }
}

function onNetworkChange(val: string) {
  connectMode.value = false
  setCurrentNetwork(val)
  if (val) router.replace({ path: '/topology', query: { network: val, tab: 'ports' } })
  loadData()
}

function runAutoLayout() {
  canvasRef.value?.autoLayout(direction.value)
}

function onDirectionChange() {
  runAutoLayout()
}

function onToggleUnmanaged() {
  // 切换未纳管设备显示前，先记住当前画布节点位置，避免重建后跳回自动布局
  const cur = canvasRef.value?.getPositions?.() || {}
  tempPositions.value = { ...tempPositions.value, ...cur }
}

watch(showUnmanaged, () => {
  onToggleUnmanaged()
  selectedNode.value = null
  selectedEdge.value = null
})

async function saveLayout() {
  const pos = canvasRef.value?.getPositions?.() || {}
  if (!Object.keys(pos).length) {
    ElMessage.warning('当前没有可保存的节点位置')
    return
  }
  savingLayout.value = true
  try {
    await put(`/api/topology/${encodeURIComponent(network.value)}/x6-layout`, { positions: pos })
    savedPositions.value = pos
    tempPositions.value = {}
    savedMeta.value = { updated_at: new Date().toISOString().slice(0, 19).replace('T', ' '), updated_by: appState.auth.user?.username || '' }
    ElMessage.success(`布局已保存（${Object.keys(pos).length} 个节点）`)
  } catch (e) {
    ElMessage.error(e instanceof Error ? e.message : String(e))
  } finally {
    savingLayout.value = false
  }
}

async function resetLayout() {
  try {
    await ElMessageBox.confirm('确定清除手工保存的端口拓扑布局，恢复自动布局？', '重置布局', { type: 'warning' })
  } catch {
    return
  }
  try {
    await del(`/api/topology/${encodeURIComponent(network.value)}/x6-layout`)
    savedPositions.value = {}
    tempPositions.value = {}
    savedMeta.value = {}
    runAutoLayout()
    ElMessage.success('已重置为自动布局')
  } catch (e) {
    ElMessage.error(e instanceof Error ? e.message : String(e))
  }
}

function onExport(cmd: string) {
  const safe = (network.value || 'topology').replace(/[\\/:*?"<>|]/g, '_')
  if (cmd === 'png') canvasRef.value?.exportPNG(`${safe}-ports.png`)
  else if (cmd === 'svg') canvasRef.value?.exportSVG(`${safe}-ports.svg`)
}

watch(graph, (g) => {
  if (g) nextTick(() => clampLegend())
})

watch(
  () => appState.currentNetwork,
  (val) => {
    if (val && val !== network.value) {
      network.value = val
      loadData()
    }
  },
)

onMounted(async () => {
  window.addEventListener('keydown', onGlobalKeydown)
  loadLegendPref()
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
  await loadData()
})

defineExpose({ refresh: loadAll, loadAll })

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onGlobalKeydown)
  window.removeEventListener('mousemove', onDragMove)
  window.removeEventListener('mouseup', onDragEnd)
  document.removeEventListener('fullscreenchange', onFullscreenChange)
  if (document.fullscreenElement) document.exitFullscreen?.().catch(() => {})
})
</script>

<style scoped>
.topology-page {
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
/* 并入「网络拓扑」页签后作为子视图渲染：去掉自身页面留白并撑满容器 */
.topology-page.embedded-topo {
  flex: 1;
  min-height: 0;
  height: auto;
  padding: 0;
  overflow: hidden;
}
/* 页面全屏模式：固定覆盖整个视口，隐藏页面标题，最大化拓扑画布（即使浏览器不支持原生全屏也可用） */
.topology-page.fs-mode {
  position: fixed;
  inset: 0;
  z-index: 2100;
  margin: 0;
  padding: 10px 14px;
  background: var(--el-bg-color-page, #f5f7fa);
  height: auto;
  max-width: none;
  overflow: hidden;
}
.topology-page.fs-mode .page-header {
  display: none;
}
.topology-page.fs-mode .topo-body {
  min-height: 0;
}
.topology-page.fs-mode .graph-wrap {
  height: 100%;
}
/* 全屏模式下详情面板浮在画布上方，可拖动标题条移动或隐藏 */
.topology-page.fs-mode .detail-panel {
  position: fixed;
  right: 16px;
  top: 78px;
  width: 340px;
  max-height: calc(100vh - 98px);
  z-index: 2120;
  box-shadow: 0 12px 32px rgba(15, 23, 42, 0.18);
}
.topology-page.fs-mode .detail-panel.fs-hidden {
  display: none;
}
.panel-dragbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin: -6px -2px 10px;
  padding: 2px 4px 6px;
  border-bottom: 1px dashed #e5e7eb;
  color: #6b7280;
  font-size: 12px;
  cursor: move;
  user-select: none;
  touch-action: none;
}
.panel-dragbar .drag-grip {
  letter-spacing: 1px;
}
.detail-restore {
  position: fixed;
  right: 18px;
  bottom: 20px;
  z-index: 2121;
  box-shadow: 0 6px 18px rgba(37, 99, 235, 0.28);
}
.toolbar-card {
  margin-bottom: 6px;
  padding: 6px 10px;
  flex-shrink: 0;
}
.topo-body {
  flex: 1;
  min-height: 420px;
  display: flex;
  gap: 8px;
  overflow: hidden;
}
.graph-wrap {
  flex: 1;
  min-width: 0;
  position: relative;
  padding: 0;
  overflow: hidden;
}
.graph-wrap > :deep(.np-x6-wrap) {
  border-radius: var(--np-card-radius);
  min-height: 0;
}
.graph-legend {
  position: absolute;
  left: 14px;
  top: 12px;
  z-index: 8;
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
  align-items: center;
  max-width: calc(100% - 28px);
  background: rgba(255, 255, 255, 0.92);
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  padding: 5px 10px;
  font-size: 12px;
  color: #374151;
  cursor: grab;
  user-select: none;
  touch-action: none;
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.06);
}
.graph-legend.dragging {
  cursor: grabbing;
  box-shadow: 0 6px 18px rgba(15, 23, 42, 0.14);
}
.legend-close {
  border: none;
  background: transparent;
  color: #6b7280;
  font-size: 16px;
  line-height: 1;
  padding: 0 4px;
  margin-left: 2px;
  cursor: pointer;
  border-radius: 4px;
}
.legend-close:hover {
  color: #ef4444;
  background: #fee2e2;
}
.legend-restore {
  position: absolute;
  left: 14px;
  top: 12px;
  z-index: 9;
  box-shadow: 0 2px 8px rgba(15, 23, 42, 0.1);
}
.graph-legend .legend-tip {
  color: #9ca3af;
  font-size: 11px;
  border-left: 1px solid #e5e7eb;
  padding-left: 10px;
}
.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.legend-item .dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 50%;
}
.legend-item .dot.up { background: #22c55e; }
.legend-item .dot.down { background: #94a3b8; }
.legend-item .dot.unknown { background: #f59e0b; }
.legend-item .dot.warn { background: #ef4444; }
.legend-item .led.linked {
  display: inline-block;
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: #eff6ff;
  border: 1.5px solid #2563eb;
}
.legend-item .line {
  display: inline-block;
  width: 18px;
  height: 0;
  border-top: 2px solid #64748b;
}
.legend-item .line.manual {
  border-top-color: #0ea5e9;
  border-top-style: dashed;
}
.legend-item .line.transit {
  border-top-color: #8b5cf6;
  border-top-style: dashed;
}
.radial-hint {
  display: flex;
  align-items: flex-start;
  gap: 5px;
  margin: 8px 0 4px;
  padding: 6px 8px;
  font-size: 11.5px;
  line-height: 1.5;
  color: #64748b;
  background: #f8fafc;
  border: 1px dashed #cbd5e1;
  border-radius: 6px;
}
html.dark .radial-hint {
  color: #94a3b8;
  background: #0f172a;
  border-color: #334155;
}
.path-box {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-bottom: 8px;
}
.path-actions {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-wrap: wrap;
}
.path-summary {
  font-size: 12px;
  color: #15803d;
  background: #f0fdf4;
  border: 1px solid #bbf7d0;
  border-radius: 6px;
  padding: 5px 8px;
  line-height: 1.5;
}
.path-summary.fail {
  color: #b45309;
  background: #fffbeb;
  border-color: #fde68a;
}
.path-hops {
  display: flex;
  flex-direction: column;
  gap: 4px;
  max-height: 170px;
  overflow: auto;
}
.path-hop {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  padding: 4px 6px;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  cursor: pointer;
  font-size: 11.5px;
  background: #fff;
}
.path-hop:hover {
  border-color: #86efac;
  background: #f0fdf4;
}
.hop-idx {
  flex: 0 0 18px;
  height: 18px;
  line-height: 18px;
  text-align: center;
  border-radius: 50%;
  background: #dcfce7;
  color: #15803d;
  font-weight: 600;
  font-size: 10.5px;
}
.hop-text {
  flex: 1;
  min-width: 0;
  word-break: break-all;
  line-height: 1.45;
  color: #334155;
}
html.dark .path-hop { background: #111827; border-color: #1f2937; }
html.dark .hop-text { color: #e2e8f0; }
html.dark .path-summary { background: #052e16; border-color: #166534; color: #86efac; }
.legend-item .line.oneway {
  border-top: 2px dashed #d97706;
}
.empty-guide {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
}
.detail-panel {
  width: 300px;
  flex-shrink: 0;
  padding: 12px;
  overflow: auto;
}
.detail-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 10px;
}
.detail-name {
  font-size: 15px;
  font-weight: 600;
  word-break: break-all;
}
.detail-sub {
  font-size: 13px;
  font-weight: 600;
  color: #374151;
  margin: 14px 0 8px;
}
.role-tag {
  border: none;
  color: #111;
}
.port-count-line {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 5px;
  font-size: 11px;
}
.port-count-line .pc {
  padding: 0 5px;
  border-radius: 4px;
  line-height: 18px;
}
.port-count-line .pc.up { background: #dcfce7; color: #15803d; }
.port-count-line .pc.down { background: #f1f5f9; color: #475569; }
.port-count-line .pc.warn { background: #fee2e2; color: #b91c1c; }
.port-count-line .pc.link { background: #dbeafe; color: #1d4ed8; }
.action-col {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 10px;
}
.action-col .el-button {
  margin-left: 0;
  width: 100%;
}
.neighbor-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.neighbor-item {
  border: 1px solid var(--np-border);
  border-radius: 8px;
  padding: 7px 9px;
  cursor: pointer;
  transition: border-color 0.15s, background 0.15s;
}
.neighbor-item:hover {
  border-color: #93c5fd;
  background: #f8fbff;
}
.neighbor-name {
  font-size: 12.5px;
  font-weight: 600;
  color: #1f2937;
  word-break: break-all;
}
.neighbor-port {
  margin-top: 3px;
  font-size: 11.5px;
  color: #475569;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 5px;
}
.port-full {
  word-break: break-all;
}
.tips {
  margin: 0;
  padding-left: 16px;
  font-size: 12px;
  color: var(--np-text-muted);
  line-height: 1.8;
}
html.dark .graph-legend {
  background: rgba(17, 24, 39, 0.92);
  border-color: #273244;
  color: #cbd5e1;
}
html.dark .detail-sub {
  color: #cbd5e1;
}
html.dark .neighbor-name {
  color: #e5e7eb;
}
html.dark .neighbor-port {
  color: #94a3b8;
}
html.dark .neighbor-item:hover {
  border-color: #2563eb;
  background: #0f172a;
}
.help-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  font-size: 13px;
  line-height: 1.7;
  color: #334155;
}
.help-item b {
  display: inline-block;
  min-width: 84px;
  color: #0f172a;
}
</style>
