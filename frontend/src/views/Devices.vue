<template>
  <div class="page">
    <div class="page-header">
      <div>
        <h2 class="page-title">网络与设备</h2>
        <div class="page-subtitle">维护网络分组、设备台账与登录凭证；设备库用于采集任务，快照解析结果单独存放在数据仓库</div>
      </div>
      <el-button :icon="Refresh" @click="loadAll">刷新</el-button>
    </div>

    <load-error :message="loadError" @retry="loadAll" />

    <div class="flow-strip card">
      <span class="flow-label">首次配置顺序：</span>
      <span class="flow-step" :class="{ done: credentials.length > 0 }" @click="tab = 'credentials'">
        <b>1</b> 新增登录凭证
      </span>
      <el-icon class="flow-arrow"><ArrowRight /></el-icon>
      <span class="flow-step" :class="{ done: networks.length > 0 }" @click="tab = 'networks'">
        <b>2</b> 新建网络分组
      </span>
      <el-icon class="flow-arrow"><ArrowRight /></el-icon>
      <span class="flow-step" :class="{ done: devices.length > 0 }" @click="tab = 'devices'">
        <b>3</b> 添加纳管设备
      </span>
      <el-icon class="flow-arrow"><ArrowRight /></el-icon>
      <span class="flow-step" @click="$router.push('/collect')">
        <b>4</b> 采集设备快照
      </span>
    </div>

    <el-tabs v-model="tab" class="card card-pad">
      <!-- 设备 -->
      <el-tab-pane name="devices">
        <template #label>设备管理 <span class="tab-count">{{ devices.length }}</span></template>
        <div class="toolbar-row" style="margin-bottom: 10px">
          <el-select v-model="deviceFilter.network_id" placeholder="全部网络" clearable style="width: 160px" @change="loadDevices">
            <el-option v-for="n in networks" :key="n.id" :label="n.name" :value="n.id" />
          </el-select>
          <recent-search-input v-model="deviceFilter.q" history-key="devices.q" placeholder="搜索别名 / 名称 / IP / 厂商" clearable style="width: 210px" @keyup.enter="loadDevices" @clear="loadDevices" @select="loadDevices()">
            <template #prefix><el-icon><Search /></el-icon></template>
          </recent-search-input>
          <el-button @click="loadDevices">查询</el-button>
          <div class="flex1"></div>
          <el-button size="small" plain :disabled="!selectedDevices.length" @click="openBatchNet">批量设置网络</el-button>
          <el-button size="small" plain :disabled="!selectedDevices.length" @click="openBatchVendor">批量设置厂商</el-button>
          <el-button size="small" plain :disabled="!selectedDevices.length" @click="openBatchCred">批量设置凭证</el-button>
          <el-button size="small" plain :disabled="!selectedDevices.length" @click="openBatchAttach">设置为附属 IP</el-button>
          <el-button size="small" type="danger" plain :disabled="!selectedDevices.length" @click="batchDelete">
            批量删除 ({{ selectedDevices.length }})
          </el-button>
          <el-button size="small" plain @click="exportDevicesCsv">导出 CSV</el-button>
          <el-button size="small" plain @click="openCsvDialog">导入 CSV</el-button>
          <el-button size="small" plain @click="openDiscover">自动发现</el-button>
          <el-button size="small" plain @click="openDuplicates">重复检测</el-button>
          <el-button plain @click="openBatchAdd">批量添加</el-button>
          <el-button type="primary" :icon="Plus" @click="openDeviceDialog()">新建设备</el-button>
        </div>
        <el-table v-if="devices.length" :data="devices" size="small" v-loading="loading" @selection-change="(rows) => (selectedDevices = rows)">
          <el-table-column type="selection" width="42" />
          <el-table-column type="index" label="序号" width="60" />
          <el-table-column label="别名" min-width="100" show-overflow-tooltip>
            <template #default="{ row }">
              <span v-if="row.alias" class="alias-text">{{ row.alias }}</span>
              <span v-else class="muted">-</span>
            </template>
          </el-table-column>
          <el-table-column prop="name" label="名称" min-width="180" show-overflow-tooltip />
          <el-table-column prop="ip" label="IP 地址" width="120" />
          <el-table-column label="所属主设备" min-width="110">
            <template #default="{ row }">
              <el-tag v-if="row.parent_ip" size="small" type="warning" effect="plain" class="mono" title="该 IP 是主设备的附属 IP：不参与采集与分析，拓扑中挂在该主设备节点上展示">→ {{ row.parent_ip }}</el-tag>
              <span v-else class="muted">-</span>
            </template>
          </el-table-column>
          <el-table-column label="设备标识（唯一）" min-width="130" show-overflow-tooltip>
            <template #default="{ row }">
              <span v-if="row.device_uid" class="mono uid-text" title="设备唯一标识，IP / 名称变化不改变；点击复制" @click="copyUid(row.device_uid)">{{ row.device_uid }}</span>
              <span v-else class="muted">-</span>
            </template>
          </el-table-column>
          <el-table-column prop="vendor" label="厂商" width="84" />
          <el-table-column label="角色" width="90">
            <template #default="{ row }">
              <el-tag size="small" :color="roleColors[row.device_type] || '#dee2e6'" effect="dark" style="border: none; color: #111">
                {{ roleLabels[row.device_type] || row.device_type }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="凭证" width="96" show-overflow-tooltip>
            <template #default="{ row }">{{ row.credential_name || 'default' }}</template>
          </el-table-column>
          <el-table-column label="所属网络" min-width="100">
            <template #default="{ row }">
              <el-tag v-for="n in row.network_names" :key="n" size="small" style="margin-right: 4px">{{ n }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="锁定" width="60">
            <template #default="{ row }">
              <el-tag size="small" :type="row.is_locked ? 'danger' : 'info'">{{ row.is_locked ? '是' : '否' }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="绑定生效" width="78">
            <template #default="{ row }">
              <el-tag v-if="row.arp_bind_enforce" size="small" type="warning"
                      title="IP-MAC 绑定生效设备：解析其 ARP 表时若存在动态 ARP 表项将产生告警">是</el-tag>
              <span v-else class="muted">-</span>
            </template>
          </el-table-column>
          <el-table-column label="已采集" width="72">
            <template #default="{ row }">
              <el-tag size="small" :type="row.collected ? 'success' : 'info'" :title="row.collected ? '已有快照文件或解析入库的资产数据' : '尚无快照与解析数据'">{{ row.collected ? '是' : '否' }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="description" label="描述" min-width="100" show-overflow-tooltip />
          <el-table-column label="操作" width="150" fixed="right">
            <template #default="{ row }">
              <el-button link size="small" type="primary" @click="openDeviceDialog(row)">编辑</el-button>
              <el-button link size="small" type="success" :loading="collectingIp === row.ip" :disabled="!canCollect(row)" :title="collectHint(row)" @click="collectDevice(row)">采集</el-button>
              <el-button link size="small" type="danger" @click="removeDevice(row)">删除</el-button>
            </template>
          </el-table-column>
        </el-table>
        <el-empty v-else-if="!loading" description="暂无设备，点击上方「新建设备」或「批量添加」即可开始" :image-size="68" />
      </el-tab-pane>

      <!-- 网络 -->
      <el-tab-pane name="networks">
        <template #label>网络管理 <span class="tab-count">{{ networks.length }}</span></template>
        <div class="toolbar-row" style="margin-bottom: 10px">
          <span class="muted">网络名称对应快照目录 &lt;快照根目录&gt;/&lt;网络名&gt;，请与设备侧命名保持一致</span>
          <div class="flex1"></div>
          <el-button type="primary" :icon="Plus" @click="openNetDialog()">新建网络</el-button>
        </div>
        <el-table v-if="networks.length" :data="networks" size="small" v-loading="loading">
          <el-table-column prop="name" label="网络名称" min-width="140" />
          <el-table-column prop="description" label="描述" min-width="160" show-overflow-tooltip />
          <el-table-column label="根设备" min-width="190" show-overflow-tooltip>
            <template #default="{ row }">
              <template v-if="row.root_ip">
                <span>{{ row.root_name || row.root_ip }}</span>
                <span class="mono muted"> {{ row.root_ip }}</span>
              </template>
              <span v-else class="muted">未设置</span>
            </template>
          </el-table-column>
          <el-table-column prop="device_count" label="纳管设备" width="90" />
          <el-table-column prop="parsed_devices" label="已解析设备" width="96" />
          <el-table-column label="快照目录" width="90">
            <template #default="{ row }">
              <el-tag size="small" :type="row.on_disk ? 'success' : 'info'">{{ row.on_disk ? '存在' : '无' }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="130">
            <template #default="{ row }">
              <el-button link size="small" type="primary" @click="openNetDialog(row)">编辑</el-button>
              <el-button v-if="row.name !== 'default'" link size="small" type="danger" @click="removeNetwork(row)">删除</el-button>
              <el-tooltip v-else content="默认网络用于承载未指定归属的设备，不可删除或重命名" placement="top">
                <el-tag size="small" type="info" effect="plain">默认</el-tag>
              </el-tooltip>
            </template>
          </el-table-column>
        </el-table>
        <el-empty v-else-if="!loading" description="暂无网络分组，点击上方「新建网络」创建" :image-size="68" />
      </el-tab-pane>

      <!-- 凭证 -->
      <el-tab-pane name="credentials">
        <template #label>凭证管理 <span class="tab-count">{{ credentials.length }}</span></template>
        <div class="toolbar-row" style="margin-bottom: 10px">
          <span class="muted">凭证用于 SSH / Telnet 登录设备采集；未指定凭证的设备将使用名为 default 的凭证</span>
          <div class="flex1"></div>
          <el-button type="primary" :icon="Plus" @click="openCredDialog()">新增凭证</el-button>
        </div>
        <el-table v-if="credentials.length" :data="credentials" size="small">
          <el-table-column prop="name" label="凭证名称" min-width="140" />
          <el-table-column label="协议" width="82">
            <template #default="{ row }">
              <el-tag size="small" :type="row.protocol === 'ssh' ? 'success' : 'info'">{{ row.protocol }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="username" label="用户名" min-width="110" />
          <el-table-column label="密码" min-width="110">
            <template #default="{ row }"><span class="mono">{{ mask(row.password) }}</span></template>
          </el-table-column>
          <el-table-column label="Secret" min-width="110">
            <template #default="{ row }"><span class="mono">{{ mask(row.secret) }}</span></template>
          </el-table-column>
          <el-table-column prop="description" label="描述" min-width="150" show-overflow-tooltip />
          <el-table-column label="操作" width="120">
            <template #default="{ row }">
              <el-button link size="small" type="primary" @click="openCredDialog(row)">编辑</el-button>
              <el-button link size="small" type="danger" @click="removeCred(row)">删除</el-button>
            </template>
          </el-table-column>
        </el-table>
        <el-empty v-else-if="!loading" description="暂无登录凭证" :image-size="68">
          <el-button type="primary" :icon="Plus" @click="openCredDialog()">新增凭证</el-button>
        </el-empty>
      </el-tab-pane>
    </el-tabs>

    <!-- 网络弹窗 -->
    <NetworkDialog v-model="netDialogVisible" :row="netDialogRow" @saved="reloadAllAndOverview" />
    <!-- 设备弹窗 -->
    <DeviceDialog
      v-model="deviceDialogVisible"
      :row="deviceDialogRow"
      :networks="networks"
      :credentials="credentials"
      :devices="devices"
      :vendor-options="vendorOptions"
      @saved="reloadAllAndOverview"
    />
    <!-- 凭证弹窗 -->
    <CredentialDialog v-model="credDialogVisible" :row="credDialogRow" @saved="loadAll" />
    <!-- CSV 导入 -->
    <CsvImportDialog v-model="csvVisible" :network="currentNetworkName" @saved="reloadAllAndOverview" />
    <!-- 自动发现 -->
    <DiscoverDialog v-model="discoverVisible" :networks="networks" :default-network-id="deviceFilter.network_id" @saved="reloadAllAndOverview" />
    <!-- 批量设置所属网络 -->
    <BatchNetDialog
      v-model="batchNetVisible"
      :networks="networks"
      :selected-devices="selectedDevices"
      :default-network-id="deviceFilter.network_id"
      @saved="reloadAllAndOverview"
    />
    <!-- 批量添加设备 -->
    <BatchAddDialog
      v-model="batchAddVisible"
      :networks="networks"
      :credentials="credentials"
      :vendor-options="vendorOptions"
      :default-network-id="deviceFilter.network_id"
      @saved="reloadAllAndOverview"
    />
    <!-- 批量设置厂商 / 凭证 / 附属 IP -->
    <BatchVendorDialog v-model="batchVendorVisible" :selected-devices="selectedDevices" :vendor-options="vendorOptions" @saved="loadDevices" />
    <BatchCredDialog v-model="batchCredVisible" :selected-devices="selectedDevices" :credentials="credentials" @saved="loadDevices" />
    <BatchAttachDialog v-model="batchAttachVisible" :selected-devices="selectedDevices" :devices="devices" @saved="loadDevices" />
    <!-- 重复设备检测 -->
    <DuplicatesDialog v-model="dupVisible" :network="currentNetworkName" @saved="reloadAllAndOverview" />
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh, Plus, Search, ArrowRight } from '@element-plus/icons-vue'
import { get, post, del, qs, ROLE_COLORS, ROLE_LABELS } from '../api'
import { refreshOverview } from '../store'
import NetworkDialog from '../components/devices/NetworkDialog.vue'
import DeviceDialog from '../components/devices/DeviceDialog.vue'
import CredentialDialog from '../components/devices/CredentialDialog.vue'
import CsvImportDialog from '../components/devices/CsvImportDialog.vue'
import DiscoverDialog from '../components/devices/DiscoverDialog.vue'
import BatchNetDialog from '../components/devices/BatchNetDialog.vue'
import BatchAddDialog from '../components/devices/BatchAddDialog.vue'
import BatchVendorDialog from '../components/devices/BatchVendorDialog.vue'
import BatchCredDialog from '../components/devices/BatchCredDialog.vue'
import BatchAttachDialog from '../components/devices/BatchAttachDialog.vue'
import DuplicatesDialog from '../components/devices/DuplicatesDialog.vue'

const tab = ref('devices')
const loading = ref(false)
const loadError = ref('')
const networks = ref([])
const devices = ref([])
const credentials = ref([])
const selectedDevices = ref([])
const deviceFilter = reactive({ network_id: '', q: '' })
const roleColors = ROLE_COLORS
const roleLabels = ROLE_LABELS

const vendorOptions = [
  { value: 'huawei', label: '华为 / Hikvision' },
  { value: 'h3c', label: 'H3C / HP' },
  { value: 'cisco', label: '思科 Cisco' },
  { value: 'zte', label: '中兴 ZTE' },
  { value: 'tplink', label: 'TP-Link' },
  { value: 'linux', label: 'Linux' },
]

const currentNetworkName = computed(() => networks.value.find((n) => n.id === deviceFilter.network_id)?.name || '')

const netDialogVisible = ref(false)
const netDialogRow = ref(null)
const deviceDialogVisible = ref(false)
const deviceDialogRow = ref(null)
const credDialogVisible = ref(false)
const credDialogRow = ref(null)
const csvVisible = ref(false)
const discoverVisible = ref(false)
const batchNetVisible = ref(false)
const batchAddVisible = ref(false)
const batchVendorVisible = ref(false)
const batchCredVisible = ref(false)
const batchAttachVisible = ref(false)
const dupVisible = ref(false)

function reloadAllAndOverview() {
  loadAll()
  refreshOverview().catch(() => {})
}

function openNetDialog(row) {
  netDialogRow.value = row || null
  netDialogVisible.value = true
}
function openDeviceDialog(row) {
  deviceDialogRow.value = row || null
  deviceDialogVisible.value = true
}
function openCredDialog(row) {
  credDialogRow.value = row || null
  credDialogVisible.value = true
}
function openCsvDialog() {
  csvVisible.value = true
}
function openDiscover() {
  discoverVisible.value = true
}
function openBatchNet() {
  batchNetVisible.value = true
}
function openBatchAdd() {
  batchAddVisible.value = true
}
function openBatchVendor() {
  batchVendorVisible.value = true
}
function openBatchCred() {
  batchCredVisible.value = true
}
function openBatchAttach() {
  batchAttachVisible.value = true
}
function openDuplicates() {
  dupVisible.value = true
}

async function exportDevicesCsv() {
  try {
    const csvText = await get(`/api/assets/devices/export${qs({ network: currentNetworkName.value })}`)
    const blob = new Blob([csvText], { type: 'text/csv;charset=utf-8' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = `netpivot-devices-${new Date().toISOString().slice(0, 10)}.csv`
    a.click()
    URL.revokeObjectURL(a.href)
    ElMessage.success('已导出当前筛选网络下的设备清单')
  } catch (e) {
    ElMessage.error(e.message)
  }
}

function mask(v) {
  if (!v) return '-'
  return '•'.repeat(Math.min(String(v).length, 8))
}

async function loadAll() {
  loading.value = true
  loadError.value = ''
  try {
    const [nets, creds] = await Promise.all([get('/api/networks'), get('/api/credentials')])
    networks.value = nets
    credentials.value = creds
    await loadDevices()
  } catch (e) {
    loadError.value = e.message || '加载失败'
  } finally {
    loading.value = false
  }
}

async function loadDevices() {
  loadError.value = ''
  try {
    devices.value = await get(`/api/devices${qs({ network_id: deviceFilter.network_id, q: deviceFilter.q })}`)
  } catch (e) {
    loadError.value = e.message || '加载失败'
  }
}

const collectingIp = ref('')

function canCollect(row) {
  return !row.parent_ip && !row.is_locked && (row.network_names || []).length > 0 && collectingIp.value !== row.ip
}

function collectHint(row) {
  if (row.parent_ip) return '附属 IP 不参与采集'
  if (row.is_locked) return '设备已锁定，不参与采集'
  if (!(row.network_names || []).length) return '该设备未归属网络'
  return `立即采集 ${row.ip}（网络 ${(row.network_names || [])[0]}）`
}

async function waitTask(taskId) {
  for (let i = 0; i < 200; i += 1) {
    try {
      const t = await get(`/api/tasks/${taskId}`)
      if (t.status !== 'running') return t
    } catch (e) {
      return null
    }
    await new Promise((resolve) => setTimeout(resolve, 3000))
  }
  return null
}

async function collectDevice(row) {
  const net = (row.network_names || [])[0]
  if (!net) return ElMessage.warning('该设备未归属网络')
  collectingIp.value = row.ip
  try {
    const res = await post('/api/backups/run', { network: net, ips: [row.ip], profile: 'full_snapshot' })
    ElMessage.success(`已启动采集：${row.ip}（${net}）`)
    const task = await waitTask(res.task_id)
    if (task && task.status === 'failed') {
      ElMessage.error(`采集失败：${task.message || '请到「采集中心」查看日志'}`)
    } else if (task) {
      ElMessage.success(`采集完成：${row.ip}`)
    }
    await loadDevices()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    collectingIp.value = ''
  }
}

async function copyUid(uid) {
  if (!uid) return
  try {
    await navigator.clipboard.writeText(uid)
    ElMessage.success(`已复制设备标识：${uid}`)
  } catch {
    ElMessage.info(`设备标识：${uid}`)
  }
}

async function removeNetwork(row) {
  try {
    await ElMessageBox.confirm(`确定删除网络「${row.name}」吗？关联的设备归属关系会一并移除，磁盘快照文件不会被删除。`, '删除确认', { type: 'warning' })
    await del(`/api/networks/${row.id}`)
    ElMessage.success('已删除')
    await loadAll()
    refreshOverview().catch(() => {})
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error(e.message || String(e))
  }
}

async function removeDevice(row) {
  try {
    await ElMessageBox.confirm(`确定删除设备「${row.name || row.ip}」吗？`, '删除确认', { type: 'warning' })
    await del(`/api/devices/${row.id}`)
    ElMessage.success('已删除')
    await loadAll()
    refreshOverview().catch(() => {})
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error(e.message || String(e))
  }
}

async function batchDelete() {
  try {
    await ElMessageBox.confirm(`确定删除选中的 ${selectedDevices.value.length} 台设备吗？`, '批量删除', { type: 'warning' })
    await post('/api/devices/batch', { action: 'delete', ids: selectedDevices.value.map((d) => d.id) })
    ElMessage.success('已删除')
    await loadAll()
    refreshOverview().catch(() => {})
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error(e.message || String(e))
  }
}

async function removeCred(row) {
  try {
    await ElMessageBox.confirm(`确定删除凭证「${row.name}」吗？使用该凭证的设备将回退到 default 凭证。`, '删除确认', { type: 'warning' })
    await del(`/api/credentials/${row.id}`)
    ElMessage.success('已删除')
    await loadAll()
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error(e.message || String(e))
  }
}

onMounted(loadAll)
</script>

<style scoped>
.uid-text {
  cursor: pointer;
  color: #2563eb;
  font-size: 12px;
  letter-spacing: 0.2px;
}
.uid-text:hover { text-decoration: underline; }
.alias-text { font-weight: 600; color: #0f766e; }
.flow-strip {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding: 9px 14px;
  margin-bottom: 12px;
  background: #f8fafc;
}
.flow-label {
  font-size: 12px;
  color: #6b7280;
}
.flow-step {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  color: #374151;
  padding: 3px 6px;
  border-radius: 6px;
  cursor: pointer;
  transition: background 0.15s;
}
.flow-step:hover {
  background: #e0edff;
  color: #1d4ed8;
}
.flow-step b {
  width: 16px;
  height: 16px;
  border-radius: 50%;
  background: #cbd5e1;
  color: #fff;
  font-size: 10px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.flow-step.done b {
  background: #22c55e;
}
.flow-arrow {
  color: #cbd5e1;
  font-size: 12px;
}
.tab-count {
  display: inline-block;
  margin-left: 4px;
  padding: 0 5px;
  border-radius: 8px;
  background: #eef2f7;
  color: #64748b;
  font-size: 11px;
  line-height: 16px;
  vertical-align: 1px;
}
:deep(.el-tabs__header) {
  margin-bottom: 12px;
}
</style>
