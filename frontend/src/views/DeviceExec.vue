<template>
  <div class="page exec-page">
    <div class="page-header">
      <div>
        <h2 class="page-title">设备命令终端</h2>
        <div class="page-subtitle">通过已登记的加密凭证 SSH/Telnet 登录设备：支持单次命令查询与 WebSSH 交互式终端；全程受安全策略限制并写入审计与会话录制</div>
      </div>
      <div class="page-actions">
        <el-button :icon="Refresh" :loading="loadingDevices" @click="loadDevices">刷新设备</el-button>
      </div>
    </div>

    <el-alert type="warning" :closable="false" show-icon class="policy-alert">
      <template #title>
        安全策略：维护人员仅允许只读查询命令；管理员默认可开启只读模式，关闭后可进入完整模式（仍禁止 reboot/reset/save/delete/undo/shutdown 等高危命令）。
      </template>
      <template #default>
        <span>仅可操作设备台账中已登记设备；交互会话 10 分钟无操作或总时长 1 小时自动断开，同一账号最多 3 个并发会话；所有命令输出不保证实时，敏感操作请谨慎确认。</span>
      </template>
    </el-alert>

    <div class="card card-pad device-bar">
      <div class="bar-item">
        <span class="bar-label">目标设备</span>
        <el-select v-model="deviceId" filterable placeholder="选择设备台账中的设备" style="width: 420px" :disabled="connected || connecting">
          <el-option v-for="d in devices" :key="d.id" :label="`${d.name || d.ip}  ·  ${d.ip}  ·  ${vendorLabel(d.vendor)}`" :value="d.id">
            <div class="dev-opt">
              <span class="mono">{{ d.name || d.ip }}</span>
              <span class="muted mono">{{ d.ip }}</span>
              <el-tag size="small" type="info" effect="plain">{{ vendorLabel(d.vendor) }}</el-tag>
              <el-tag size="small" :type="d.credential_name ? 'success' : 'warning'" effect="plain">
                {{ d.credential_name ? '凭证 ' + d.credential_name : 'default 凭证' }}
              </el-tag>
              <span v-if="d.is_locked" class="muted">已锁定</span>
            </div>
          </el-option>
        </el-select>
      </div>
      <div v-if="currentDevice" class="bar-info">
        <el-tag size="small" type="info">{{ vendorLabel(currentDevice.vendor) }}</el-tag>
        <el-tag v-for="n in currentDevice.network_names || []" :key="n" size="small" effect="plain">{{ n }}</el-tag>
        <span class="muted">协议由凭证决定（SSH 22 / Telnet 23），凭证优先设备绑定、否则使用 default 凭证</span>
      </div>
      <div class="bar-role">
        <el-tag :type="isAdmin ? 'success' : 'info'" size="small">{{ isAdmin ? '管理员' : '维护人员（只读）' }}</el-tag>
      </div>
    </div>

    <div class="card card-pad exec-main">
      <el-tabs v-model="tab" @tab-change="onTabChange">
        <!-- 单次执行 -->
        <el-tab-pane label="单次命令执行" name="one">
          <div class="cmd-row">
            <el-input v-model="command" placeholder="输入单条命令，例如 display version / show ip interface brief / ping 192.0.2.1"
                      clearable class="mono cmd-input" @keyup.enter="runOnce">
              <template #prefix><el-icon><CaretRight /></el-icon></template>
            </el-input>
            <el-input-number v-model="timeout" :min="5" :max="120" :step="5" size="default" style="width: 110px" />
            <span class="muted timeout-unit">秒超时</span>
            <el-button type="primary" :icon="VideoPlay" :loading="running" :disabled="!deviceId || !command.trim()" @click="runOnce">
              执行命令
            </el-button>
            <el-button :icon="Delete" @click="clearOutput">清空输出</el-button>
          </div>

          <div class="quick-cmds">
            <span class="muted">常用查询：</span>
            <el-tag v-for="c in quickCommands" :key="c" size="small" class="quick-tag" @click="command = c">{{ c }}</el-tag>
          </div>

          <div class="output-head">
            <div class="oh-left">
              <span class="muted">输出</span>
              <template v-if="lastResult">
                <span class="mono">{{ lastResult.device?.name || lastResult.device?.ip }}</span>
                <el-tag size="small" :type="lastResult.read_only ? 'info' : 'warning'">{{ lastResult.read_only ? '只读' : '完整模式' }}</el-tag>
                <span class="muted">{{ lastResult.duration_ms }} ms</span>
                <el-tag v-if="lastResult.ok" size="small" type="success" effect="plain">成功</el-tag>
              </template>
            </div>
            <div class="oh-right">
              <span class="muted" v-if="history.length">历史：</span>
              <el-tag v-for="(h, i) in history.slice(0, 6)" :key="i" size="small" effect="plain" class="quick-tag" @click="command = h">
                {{ h }}
              </el-tag>
              <el-button v-if="lastResult?.output" link type="primary" size="small" @click="copyOutput">复制输出</el-button>
            </div>
          </div>
          <pre class="output-box mono">{{ displayOutput }}</pre>
        </el-tab-pane>

        <!-- 交互式终端 -->
        <el-tab-pane label="交互式终端（WebSSH）" name="interactive">
          <div class="term-toolbar">
            <div class="tt-left">
              <el-switch v-model="readOnly" :disabled="!isAdmin || connected || connecting" active-text="只读模式" inactive-text="完整模式" />
              <span class="muted">{{ isAdmin ? '只读模式仅允许 display/show/ping 等查询命令；完整模式可进入配置视图但高危命令仍被禁止' : '维护人员固定为只读模式（服务端强制校验）' }}</span>
            </div>
            <div class="tt-right">
              <span class="status-dot" :class="wsStatus"></span>
              <span class="muted">{{ statusText }}</span>
              <el-button :icon="CopyDocument" :disabled="!termLogCount" @click="copyTerminalLog">复制日志</el-button>
              <el-button :icon="Download" :disabled="!termLogCount" @click="downloadTerminalLog">导出日志</el-button>
              <el-button v-if="!connected && !connecting" type="primary" :icon="Connection" :disabled="!deviceId" @click="connectTerminal">连接终端</el-button>
              <el-button v-else type="danger" :icon="SwitchButton" @click="disconnectTerminal">断开会话</el-button>
            </div>
          </div>
          <div class="term-wrap" :class="{ active: connected || connecting }">
            <div ref="termEl" class="term-el"></div>
            <div v-if="!connected && !connecting" class="term-placeholder">
              <el-icon :size="34"><Monitor /></el-icon>
              <div>选择目标设备后点击「连接终端」</div>
              <div class="muted">使用设备凭证建立 SSH/Telnet 会话；输入命令后回车执行，输入 <code>/exit</code> 或点击断开结束会话</div>
            </div>
          </div>
          <div class="term-tip muted">
            支持：回车执行、Tab 补全（命令/子命令/接口名）、退格删除、↑/↓ 历史命令、Ctrl+C 清空当前输入；命令以行模式发送并自动处理分页提示；输出全文实时显示并录制入库。<br />
            切换到其他菜单后会话保持连接，返回本页可继续操作；退出登录、关闭页面或空闲/超时会自动断开。
          </div>
        </el-tab-pane>

        <!-- 会话记录 -->
        <el-tab-pane label="会话记录" name="sessions">
          <div class="sess-toolbar">
            <span class="muted">最近 30 条交互式终端会话；完整转录保存在数据库 device_exec_sessions.transcript，关键操作同时写入操作审计</span>
            <el-button size="small" :icon="Refresh" :loading="loadingSessions" @click="loadSessions">刷新</el-button>
          </div>
          <el-table :data="sessions" size="small" v-loading="loadingSessions">
            <el-table-column label="开始时间" prop="started_at" width="160" />
            <el-table-column label="用户" prop="username" width="120" />
            <el-table-column label="设备" min-width="150">
              <template #default="{ row }">
                <span class="mono">{{ row.device_name || row.device_ip }}</span>
                <span class="muted mono" style="margin-left: 6px">{{ row.device_ip }}</span>
              </template>
            </el-table-column>
            <el-table-column label="模式" width="90">
              <template #default="{ row }">
                <el-tag size="small" :type="row.mode === 'full' ? 'warning' : 'info'" effect="plain">{{ row.mode === 'full' ? '完整' : '只读' }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="命令数" prop="command_count" width="80" />
            <el-table-column label="时长" width="90">
              <template #default="{ row }">{{ ((row.duration_ms || 0) / 1000).toFixed(1) }} s</template>
            </el-table-column>
            <el-table-column label="状态" width="100">
              <template #default="{ row }">
                <el-tag size="small" :type="row.status === 'error' ? 'danger' : (row.status === 'timeout' ? 'warning' : 'success')" effect="plain">{{ statusLabel(row.status) }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="来源 IP" prop="client_ip" width="120" />
            <el-table-column label="备注" min-width="140">
              <template #default="{ row }"><span class="muted">{{ row.error || '-' }}</span></template>
            </el-table-column>
            <el-table-column label="操作" width="220" fixed="right">
              <template #default="{ row }">
                <el-button link type="primary" size="small" @click="openSessionLog(row)">查看日志</el-button>
                <el-button link type="primary" size="small" @click="openReplay(row)">回放</el-button>
                <el-button link type="primary" size="small" @click="copySessionLog(row)">复制</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <!-- 批量只读命令 -->
        <el-tab-pane label="批量只读命令" name="batch">
          <div class="cmd-row">
            <el-select v-model="batchIds" multiple filterable collapse-tags collapse-tags-tooltip placeholder="选择多台设备（最多 60 台）" style="width: 420px">
              <el-option v-for="d in devices" :key="d.id" :label="`${d.name || d.ip} · ${d.ip}`" :value="d.id" />
            </el-select>
            <el-input v-model="batchCommand" placeholder="只读命令，例如 display version / show ip interface brief" clearable class="mono cmd-input" @keyup.enter="runBatch">
              <template #prefix><el-icon><CaretRight /></el-icon></template>
            </el-input>
            <el-input-number v-model="batchTimeout" :min="5" :max="120" :step="5" size="default" style="width: 110px" />
            <el-button type="primary" :icon="VideoPlay" :loading="batchRunning" :disabled="!batchIds.length || !batchCommand.trim()" @click="runBatch">批量执行</el-button>
          </div>
          <div class="quick-cmds">
            <span class="muted">常用查询：</span>
            <el-tag v-for="c in batchQuickCommands" :key="c" size="small" class="quick-tag" @click="batchCommand = c">{{ c }}</el-tag>
            <span class="muted" style="margin-left: 8px">批量模式固定只读策略，禁止配置类命令；相同命令并行采集后横向对比输出</span>
          </div>
          <template v-if="batchResult">
            <div class="output-head">
              <div class="oh-left">
                <span class="mono">{{ batchResult.command }}</span>
                <el-tag size="small" type="success" effect="plain">成功 {{ batchResult.success }}</el-tag>
                <el-tag v-if="batchResult.failed" size="small" type="danger" effect="plain">失败 {{ batchResult.failed }}</el-tag>
                <span class="muted">总耗时 {{ batchResult.duration_ms }} ms</span>
              </div>
              <div class="oh-right">
                <el-button link type="primary" size="small" @click="copyBatchSummary">复制汇总</el-button>
              </div>
            </div>
            <el-table :data="batchResult.results" size="small" max-height="52vh">
              <el-table-column type="expand">
                <template #default="{ row }">
                  <pre class="session-log" style="max-height: 300px">{{ row.ok ? (row.output || '(无输出)') : '[失败] ' + row.error }}</pre>
                </template>
              </el-table-column>
              <el-table-column label="设备" min-width="180">
                <template #default="{ row }"><span class="mono">{{ row.name }}</span> <span class="muted mono">{{ row.ip }}</span></template>
              </el-table-column>
              <el-table-column label="状态" width="90">
                <template #default="{ row }"><el-tag size="small" :type="row.ok ? 'success' : 'danger'">{{ row.ok ? '成功' : '失败' }}</el-tag></template>
              </el-table-column>
              <el-table-column label="耗时" width="90"><template #default="{ row }">{{ row.duration_ms }} ms</template></el-table-column>
              <el-table-column label="输出摘要 / 错误" min-width="280" show-overflow-tooltip>
                <template #default="{ row }">{{ row.ok ? (row.output || '').split('\n').slice(0, 3).join(' ') : row.error }}</template>
              </el-table-column>
            </el-table>
          </template>
        </el-tab-pane>
      </el-tabs>
    </div>

    <el-dialog v-model="logDialog.visible" :title="logDialog.title" width="820px">
      <pre class="session-log">{{ logDialog.text }}</pre>
      <template #footer>
        <el-button :icon="CopyDocument" @click="copyLogText(logDialog.text, '会话日志已复制到剪贴板')">复制日志</el-button>
        <el-button :icon="Download" @click="downloadText(logDialog.text, logDialog.filename)">导出日志</el-button>
        <el-button @click="logDialog.visible = false">关闭</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="replayDialog.visible" :title="replayDialog.title" width="860px">
      <div v-if="replayDialog.loading" class="muted">加载回放数据...</div>
      <template v-else>
        <div class="muted" style="margin-bottom: 8px">
          共 {{ replayDialog.items.length }} 条命令记录；模式：{{ replayDialog.mode === 'full' ? '完整' : '只读' }}，时长 {{ ((replayDialog.duration_ms || 0) / 1000).toFixed(1) }} s
        </div>
        <div v-if="!replayDialog.items.length" class="muted">该会话没有可回放的命令记录</div>
        <div v-for="(it, i) in replayDialog.items" :key="i" class="replay-item" :class="{ blocked: !it.ok }">
          <div class="replay-cmd">
            <span class="muted mono">{{ it.ts }}</span>
            <span class="mono replay-line">$ {{ it.command }}</span>
            <el-tag v-if="!it.ok" size="small" type="danger" effect="plain">{{ it.blocked ? '被拦截' : '失败' }}</el-tag>
          </div>
          <pre v-if="it.blocked" class="replay-out err">{{ it.blocked }}</pre>
          <pre v-else-if="it.error" class="replay-out err">{{ it.error }}</pre>
          <pre v-else class="replay-out">{{ it.output || '(无输出)' }}</pre>
        </div>
      </template>
      <template #footer><el-button @click="replayDialog.visible = false">关闭</el-button></template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, nextTick, onActivated, onBeforeUnmount, onDeactivated, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  Refresh, CaretRight, VideoPlay, Delete, Connection, SwitchButton, Monitor, CopyDocument, Download,
} from '@element-plus/icons-vue'
import { Terminal } from '@xterm/xterm'
import { FitAddon } from '@xterm/addon-fit'
import '@xterm/xterm/css/xterm.css'
import { get, post, shortPort } from '../api'
import { appState, isAdmin as checkAdmin } from '../store'

defineOptions({ name: 'DeviceExec' })

const isAdmin = computed(() => checkAdmin())
const devices = ref([])
const deviceId = ref(null)
const loadingDevices = ref(false)
const tab = ref('one')

const currentDevice = computed(() => devices.value.find((d) => d.id === deviceId.value) || null)
const vendorLabel = (v) => ({
  huawei: '华为', h3c: 'H3C', cisco: '思科', zte: '中兴', tplink: 'TP-Link', linux: 'Linux',
}[String(v || '').toLowerCase()] || v || '未知')

const quickCommands = computed(() => {
  const v = String(currentDevice.value?.vendor || 'huawei').toLowerCase()
  if (v === 'cisco') {
    return ['show version', 'show ip interface brief', 'show interfaces description', 'show arp', 'show mac address-table', 'show lldp neighbors', 'show spanning-tree', 'show ip route']
  }
  if (v === 'linux') {
    return ['uname -a', 'hostname', 'ip addr', 'ip route', 'cat /etc/os-release']
  }
  if (v === 'h3c') {
    return ['display version', 'display interface brief', 'display arp', 'display mac-address', 'display lldp neighbor-information list', 'display stp brief', 'display ip routing-table']
  }
  return ['display version', 'display interface brief', 'display arp', 'display mac-address', 'display lldp neighbor brief', 'display stp brief', 'display ip routing-table', 'display current-configuration']
})

// ---------- 单次命令 ----------
const command = ref('')
const timeout = ref(30)
const running = ref(false)
const lastResult = ref(null)
const errorOutput = ref('')
const history = ref([])
const displayOutput = computed(() => {
  if (errorOutput.value) return errorOutput.value
  if (!lastResult.value) return '尚无输出。选择设备、输入命令并点击「执行命令」。'
  return lastResult.value.output || '(设备未返回内容)'
})

async function loadDevices() {
  loadingDevices.value = true
  try {
    devices.value = await get('/api/devices')
    if (!deviceId.value && devices.value.length) {
      const preferred = devices.value.find((d) => (d.network_names || []).includes(appState.currentNetwork))
      deviceId.value = (preferred || devices.value[0]).id
    }
    loadInterfaces()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loadingDevices.value = false
  }
}

// 拉取当前设备的接口名，用于交互终端 Tab 接口名补全（失败不影响使用）
const interfaceNames = ref([])
let interfacesLoadingFor = ''
async function loadInterfaces() {
  const dev = currentDevice.value
  if (!dev || !dev.ip) return
  const key = `${dev.id}|${dev.ip}`
  if (interfacesLoadingFor === key && interfaceNames.value.length) return
  interfacesLoadingFor = key
  try {
    const net = (dev.network_names || [])[0] || ''
    const data = await get(`/api/ops/ports/panel?network=${encodeURIComponent(net)}&device_ip=${encodeURIComponent(dev.ip)}`)
    interfaceNames.value = [...(data?.ports || []), ...(data?.logical_ports || [])]
      .map((p) => p.name)
      .filter(Boolean)
  } catch {
    interfaceNames.value = []
  }
}

async function runOnce() {
  const cmd = command.value.trim()
  if (!deviceId.value) return ElMessage.warning('请先选择目标设备')
  if (!cmd) return ElMessage.warning('请输入要执行的命令')
  running.value = true
  errorOutput.value = ''
  try {
    let res
    try {
      res = await post('/api/device-exec/run', {
        device_id: deviceId.value, command: cmd, timeout: timeout.value,
        read_only: !isAdmin.value,
      })
    } catch (e) {
      if (String(e.message || '').includes('二次确认')) {
        await ElMessageBox.confirm(
          `命令「${cmd}」可能修改设备配置，目标：${currentDevice.value?.name || currentDevice.value?.ip}。确定继续执行吗？`,
          '高危/配置命令二次确认', { type: 'warning', confirmButtonText: '确认执行', cancelButtonText: '取消' },
        )
        res = await post('/api/device-exec/run', {
          device_id: deviceId.value, command: cmd, timeout: timeout.value,
          read_only: !isAdmin.value, confirm: true,
        })
      } else {
        throw e
      }
    }
    lastResult.value = res
    if (!history.value.includes(cmd)) {
      history.value.unshift(cmd)
      if (history.value.length > 20) history.value.pop()
    }
  } catch (e) {
    if (e === 'cancel' || e === 'close') return
    lastResult.value = null
    errorOutput.value = `[执行失败]\n${e.message}`
    ElMessage.error(e.message)
  } finally {
    running.value = false
  }
}

// ---------- 批量只读命令 ----------
const batchIds = ref([])
const batchCommand = ref('')
const batchTimeout = ref(30)
const batchRunning = ref(false)
const batchResult = ref(null)
const batchQuickCommands = ['display version', 'display interface brief', 'display arp', 'display lldp neighbor brief', 'show version', 'show ip interface brief', 'show arp', 'show lldp neighbors']
async function runBatch() {
  if (!batchIds.value.length) return ElMessage.warning('请先选择设备')
  if (!batchCommand.value.trim()) return ElMessage.warning('请输入命令')
  batchRunning.value = true
  batchResult.value = null
  try {
    batchResult.value = await post('/api/device-exec/batch', {
      device_ids: batchIds.value, command: batchCommand.value.trim(), timeout: batchTimeout.value,
    })
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    batchRunning.value = false
  }
}
async function copyBatchSummary() {
  if (!batchResult.value) return
  const rows = batchResult.value.results.map((r) => `### ${r.name} (${r.ip}) ${r.ok ? '成功' : '失败: ' + r.error}\n${r.output || ''}`)
  await copyLogText(`# 批量命令：${batchResult.value.command}\n\n${rows.join('\n\n')}`, '批量结果已复制')
}

// ---------- 会话回放 ----------
const replayDialog = reactive({ visible: false, loading: false, title: '', items: [], mode: '', duration_ms: 0 })
async function openReplay(row) {
  replayDialog.visible = true
  replayDialog.loading = true
  replayDialog.title = `会话回放 #${row.id} · ${row.device_name || row.device_ip}`
  replayDialog.items = []
  try {
    const d = await get(`/api/device-exec/sessions/${row.id}/replay`)
    replayDialog.title = `会话回放 #${d.id} · ${d.device_name || d.device_ip} · ${d.started_at || ''}`
    replayDialog.items = d.items || []
    replayDialog.mode = d.mode || ''
    replayDialog.duration_ms = d.duration_ms || 0
  } catch (e) {
    ElMessage.error(e.message)
    replayDialog.visible = false
  } finally {
    replayDialog.loading = false
  }
}

function clearOutput() {
  lastResult.value = null
  errorOutput.value = ''
}

async function copyLogText(text, okMsg = '已复制') {
  if (!text) return false
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success(okMsg)
    return true
  } catch {
    try {
      const ta = document.createElement('textarea')
      ta.value = text
      ta.style.position = 'fixed'
      ta.style.left = '-9999px'
      document.body.appendChild(ta)
      ta.select()
      const ok = document.execCommand('copy')
      document.body.removeChild(ta)
      if (ok) {
        ElMessage.success(okMsg)
        return true
      }
    } catch { /* ignore */ }
    ElMessage.warning('复制失败，请手动选择文本复制')
    return false
  }
}

function downloadText(text, filename = 'netpivot-log.txt') {
  if (!text) return
  try {
    const blob = new Blob([text], { type: 'text/plain;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    document.body.appendChild(a)
    a.click()
    a.remove()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  } catch {
    ElMessage.warning('导出失败，请使用复制日志')
  }
}

async function copyOutput() {
  await copyLogText(displayOutput.value, '已复制输出')
}

// ---------- 交互式终端 ----------
const readOnly = ref(true)
const termEl = ref(null)
const connected = ref(false)
const connecting = ref(false)
const wsStatus = ref('idle')
const statusText = ref('未连接')
let term = null
let fitAddon = null
let ws = null
let line = ''
let busy = false
let prompt = '> '
let lineHistory = []
let histIndex = -1
let resizeHandler = null
let termLog = []
const termLogCount = ref(0)

function pushLog(text) {
  termLog.push(String(text ?? ''))
  termLogCount.value = termLog.length
}
function resetTermLog() {
  termLog = []
  termLogCount.value = 0
}
async function copyTerminalLog() {
  if (!termLog.length) return ElMessage.warning('暂无终端日志可复制')
  await copyLogText(termLog.join('\n'), '终端日志已复制到剪贴板')
}
function downloadTerminalLog() {
  if (!termLog.length) return ElMessage.warning('暂无终端日志可导出')
  const ts = new Date().toISOString().replace(/[-:T]/g, '').slice(0, 14)
  downloadText(termLog.join('\n'), `netpivot-device-log-${currentDevice.value?.name || currentDevice.value?.ip || 'device'}-${ts}.txt`)
}

const logDialog = reactive({ visible: false, title: '', text: '', filename: 'netpivot-session.txt' })
async function fetchSessionLog(row) {
  return await get(`/api/device-exec/sessions/${row.id}`)
}
async function openSessionLog(row) {
  try {
    const d = await fetchSessionLog(row)
    logDialog.title = `会话日志 #${d.id} · ${d.device_name || d.device_ip} · ${d.started_at || ''}`
    logDialog.text = d.text || ''
    logDialog.filename = `netpivot-session-${d.id}.txt`
    logDialog.visible = true
  } catch (e) {
    ElMessage.error(e.message)
  }
}
async function copySessionLog(row) {
  try {
    const d = await fetchSessionLog(row)
    await copyLogText(d.text || '', '会话日志已复制到剪贴板')
  } catch (e) {
    ElMessage.error(e.message)
  }
}

function ensureTerminal() {
  if (term) return
  term = new Terminal({
    cursorBlink: true,
    fontSize: 13,
    fontFamily: 'Consolas, "Courier New", Menlo, monospace',
    convertEol: true,
    scrollback: 3000,
    theme: { background: '#0b1220', foreground: '#e2e8f0', cursor: '#38bdf8', selectionBackground: '#334155' },
  })
  fitAddon = new FitAddon()
  term.loadAddon(fitAddon)
  term.open(termEl.value)
  try { fitAddon.fit() } catch { /* ignore */ }
  term.onData(handleTermData)
  resizeHandler = () => {
    if (terminalVisible()) {
      try { fitAddon.fit() } catch { /* ignore */ }
    }
  }
  window.addEventListener('resize', resizeHandler)
}

function terminalVisible() {
  return tab.value === 'interactive' && !!termEl.value && termEl.value.clientWidth > 0
}

watch([tab, termEl], async () => {
  if (tab.value === 'interactive') {
    await nextTick()
    ensureTerminal()
    setTimeout(() => { try { fitAddon.fit(); term.focus() } catch { /* ignore */ } }, 60)
  }
})

watch(deviceId, () => {
  interfaceNames.value = []
  interfacesLoadingFor = ''
  loadInterfaces()
  if (!connected.value && !connecting.value) {
    lastResult.value = null
    errorOutput.value = ''
  }
})

function writeInfo(msg) { if (term) term.write(`\r\n\x1b[36m[NetPivot] ${msg}\x1b[0m\r\n`) }
function writeErr(msg) { if (term) term.write(`\r\n\x1b[31m[拒绝/错误] ${msg}\x1b[0m\r\n`) }
function writePrompt() {
  if (!term) return
  term.write(`\x1b[32m${prompt}\x1b[0m `)
}

function redrawLine() {
  if (!term) return
  // 清除当前提示后的输入行并重绘
  term.write('\r')
  term.write('\x1b[2K')
  term.write(`\x1b[32m${prompt}\x1b[0m `)
  if (line) term.write(line)
}

// ---------- Tab 补全（命令/子命令/接口名，离线补全不依赖设备端回显） ----------
const HUAWEI_TREE = {
  display: {
    children: {
      version: {},
      'current-configuration': {},
      interface: { interfaces: true, children: { brief: {}, description: {} } },
      ip: { children: { 'routing-table': {}, interface: { interfaces: true, children: { brief: {} } } } },
      arp: {},
      'mac-address': {},
      lldp: { children: { neighbor: { children: { brief: {} } }, 'neighbor-information': { children: { list: {} } } } },
      stp: { children: { brief: {} } },
      vlan: { children: { summary: {} } },
      'eth-trunk': {},
      'cpu-usage': {},
      'memory-usage': {},
      users: {},
      clock: {},
      logbuffer: {},
      device: {},
      elabel: {},
      'local-user': {},
    },
  },
  ping: {},
  tracert: {},
  dir: {},
  pwd: {},
  'screen-length': { children: { '0': { children: { temporary: {} } } } },
  quit: {},
  return: {},
}

const CISCO_TREE = {
  show: {
    children: {
      version: {},
      ip: { children: { interface: { interfaces: true, children: { brief: {} } }, route: {} } },
      interfaces: { interfaces: true, children: { status: {}, description: {} } },
      arp: {},
      mac: { children: { 'address-table': {} } },
      lldp: { children: { neighbors: { children: { detail: {} } } } },
      'spanning-tree': { children: { brief: {} } },
      vlan: { children: { brief: {} } },
      'running-config': {},
      'startup-config': {},
      logging: {},
      clock: {},
      cdp: { children: { neighbors: { children: { detail: {} } } } },
    },
  },
  ping: {},
  traceroute: {},
  dir: {},
  pwd: {},
  terminal: { children: { length: {}, width: {} } },
  quit: {},
  exit: {},
}

const LINUX_TREE = {
  uname: { children: { '-a': {} } },
  hostname: {},
  ip: { children: { addr: { children: { show: {} } }, route: { children: { show: {} } } } },
  cat: {},
  ls: {},
  pwd: {},
  ifconfig: {},
  netstat: {},
  whoami: {},
  uptime: {},
  df: {},
  free: {},
}

function completionRoot() {
  const v = String(currentDevice.value?.vendor || 'huawei').toLowerCase()
  if (v === 'cisco') return CISCO_TREE
  if (v === 'linux') return LINUX_TREE
  return HUAWEI_TREE
}

function nodeChildren(node) {
  const out = []
  if (!node) return out
  for (const [key, child] of Object.entries(node.children || {})) {
    out.push({ value: key, node: child, hasChildren: !!(child && child.children && Object.keys(child.children).length) || !!child?.interfaces })
  }
  if (node.interfaces) {
    for (const name of interfaceNames.value) {
      out.push({ value: name, alias: shortPort(name).toLowerCase(), node: {}, hasChildren: false, isInterface: true })
    }
  }
  return out
}

function resolvePath(tokens) {
  let node = { children: completionRoot() }
  for (const tok of tokens) {
    const low = tok.toLowerCase()
    const cands = nodeChildren(node)
    let hit = cands.find((c) => c.value.toLowerCase() === low)
    if (!hit) {
      const pref = cands.filter((c) => c.value.toLowerCase().startsWith(low) || (c.alias && c.alias.startsWith(low)))
      if (pref.length === 1) hit = pref[0]
    }
    if (!hit) return null
    node = hit.node || {}
  }
  return node
}

function commonPrefix(list) {
  if (!list.length) return ''
  let p = list[0]
  for (const s of list.slice(1)) {
    while (p && !s.startsWith(p)) p = p.slice(0, -1)
  }
  return p
}

function handleTab() {
  if (!term || !connected.value || busy) return
  const trailing = /\s$/.test(line)
  const trimmed = line.trim()
  if (!trimmed && !trailing) {
    // 空行按 Tab：列出顶层可用命令
    const top = nodeChildren({ children: completionRoot() })
    term.write('\r\n' + top.map((c) => c.value).join('   ') + '\r\n')
    writePrompt()
    return
  }
  const tokens = trimmed ? trimmed.split(/\s+/) : []
  if (trailing) tokens.push('')
  const partial = tokens[tokens.length - 1] || ''
  const parentTokens = tokens.slice(0, -1)
  const node = resolvePath(parentTokens)
  if (!node) return
  const low = partial.toLowerCase()
  const cands = nodeChildren(node).filter(
    (c) => c.value.toLowerCase().startsWith(low) || (c.alias && c.alias.startsWith(low)),
  )
  if (!cands.length) return
  if (cands.length === 1) {
    const c = cands[0]
    const completed = c.value + (c.hasChildren ? ' ' : '')
    line = line.slice(0, line.length - partial.length) + completed
    redrawLine()
    return
  }
  // 多候选：先补全公共前缀，公共前缀无法推进时列出候选
  const values = cands.map((c) => c.value)
  const common = commonPrefix(values)
  if (common.length > partial.length) {
    line = line.slice(0, line.length - partial.length) + common
    redrawLine()
    return
  }
  term.write('\r\n')
  term.write(values.join('   '))
  term.write('\r\n')
  writePrompt()
  term.write(line)
}

function handleTermData(data) {
  if (!connected.value || !ws || busy) return
  if (data === '\t') {
    handleTab()
    return
  }
  if (data === '\r') {
    const cmd = line.trim()
    term.write('\r\n')
    line = ''
    histIndex = -1
    if (!cmd) { writePrompt(); return }
    if (!lineHistory.includes(cmd)) lineHistory.unshift(cmd)
    pushLog(`${prompt}${cmd}`)
    busy = true
    try {
      ws.send(JSON.stringify({ type: 'command', command: cmd }))
    } catch (e) {
      busy = false
      writeErr('发送命令失败，连接可能已断开')
    }
    return
  }
  if (data === '\x7f' || data === '\b') {
    if (line.length) {
      line = line.slice(0, -1)
      term.write('\b \b')
    }
    return
  }
  if (data === '\x03') {
    line = ''
    term.write('^C\r\n')
    writePrompt()
    return
  }
  if (data === '\x1b[A') { // up
    if (lineHistory.length && histIndex < lineHistory.length - 1) {
      histIndex += 1
      line = lineHistory[lineHistory.length - 1 - histIndex] || lineHistory[histIndex] || ''
      redrawLine()
    }
    return
  }
  if (data === '\x1b[B') { // down
    if (histIndex > 0) {
      histIndex -= 1
      line = lineHistory[lineHistory.length - 1 - histIndex] || lineHistory[histIndex] || ''
      redrawLine()
    } else if (histIndex === 0) {
      histIndex = -1
      line = ''
      redrawLine()
    }
    return
  }
  if (data.startsWith('\x1b')) return // 忽略其他方向键/功能键转义
  const printable = data.replace(/[\x00-\x1f\x7f]/g, '')
  if (!printable) return
  line += printable
  term.write(printable)
}

async function connectTerminal() {
  if (!deviceId.value) return ElMessage.warning('请先选择目标设备')
  if (connecting.value || connected.value) return
  connecting.value = true
  wsStatus.value = 'connecting'
  statusText.value = '连接中…'
  await nextTick()
  ensureTerminal()
  loadInterfaces()
  try { fitAddon.fit() } catch { /* ignore */ }
  term.reset()
  term.focus()
  resetTermLog()
  line = ''
  busy = true
  try {
    const res = await post('/api/device-exec/session', {
      device_id: deviceId.value,
      read_only: isAdmin.value ? readOnly.value : true,
    })
    if (!isAdmin.value) readOnly.value = true
    const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
    const url = `${proto}://${window.location.host}${res.ws_path}?ticket=${encodeURIComponent(res.ticket)}`
    ws = new WebSocket(url)
    ws.onopen = () => {
      connecting.value = false
      connected.value = true
      wsStatus.value = 'online'
      statusText.value = res.read_only ? '已连接（只读模式）' : '已连接（完整模式）'
    }
    ws.onmessage = (ev) => {
      let msg
      try { msg = JSON.parse(ev.data) } catch { term.write(ev.data); return }
      if (msg.type === 'info') {
        writeInfo(msg.message || '会话已建立')
        pushLog(`[NetPivot] ${msg.message || '会话已建立'}`)
      } else if (msg.type === 'output') {
        if (msg.data) {
          term.write(String(msg.data) + '\r\n')
          pushLog(String(msg.data))
        }
      } else if (msg.type === 'error') {
        writeErr(msg.message || '命令执行失败')
        pushLog(`[拒绝/错误] ${msg.message || '命令执行失败'}`)
      } else if (msg.type === 'prompt') {
        prompt = msg.prompt || '> '
        if (!prompt.endsWith(' ')) prompt += ' '
        busy = false
        writePrompt()
      } else if (msg.type === 'closed') {
        if (msg.message) {
          writeInfo(msg.message)
          pushLog(`[会话结束] ${msg.message}`)
        }
        cleanupWs()
      }
    }
    ws.onerror = () => {
      if (connecting.value || connected.value) {
        writeErr('WebSocket 连接错误，请检查网络或服务状态')
      }
    }
    ws.onclose = () => {
      const wasActive = connecting.value || connected.value
      cleanupWs()
      if (wasActive) writeInfo('连接已断开')
    }
  } catch (e) {
    connecting.value = false
    connected.value = false
    wsStatus.value = 'idle'
    statusText.value = '未连接'
    busy = false
    ElMessage.error(e.message)
    writeErr(e.message)
  }
}

function cleanupWs() {
  try { if (ws) ws.close() } catch { /* ignore */ }
  ws = null
  connected.value = false
  connecting.value = false
  busy = false
  wsStatus.value = 'idle'
  statusText.value = '未连接'
  line = ''
}

function disconnectTerminal() {
  if (ws && ws.readyState === WebSocket.OPEN) {
    try { ws.send(JSON.stringify({ type: 'close' })) } catch { /* ignore */ }
    // 若服务端未立即关闭，稍后强制关闭
    setTimeout(() => { if (ws) cleanupWs() }, 1200)
  } else {
    cleanupWs()
  }
  statusText.value = '断开中…'
  wsStatus.value = 'idle'
}

function statusLabel(s) {
  return ({ closed: '正常结束', disconnected: '断开', timeout: '超时断开', error: '异常' }[s] || s || '-')
}

// ---------- 会话记录 ----------
const sessions = ref([])
const loadingSessions = ref(false)

async function loadSessions() {
  loadingSessions.value = true
  try {
    sessions.value = await get('/api/device-exec/sessions?limit=30')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loadingSessions.value = false
  }
}

function onTabChange(name) {
  if (name === 'sessions') loadSessions()
  if (name === 'interactive') {
    loadInterfaces()
    nextTick(() => {
      ensureTerminal()
      setTimeout(() => { try { fitAddon.fit(); if (!connected.value) term.focus() } catch { /* ignore */ } }, 60)
    })
  }
}

onMounted(loadDevices)

// 页面通过 keep-alive 缓存：切换到其他菜单时保持终端连接与内容，返回时自适应尺寸并聚焦
onActivated(() => {
  if (tab.value === 'interactive') {
    nextTick(() => {
      ensureTerminal()
      setTimeout(() => {
        try { fitAddon.fit() } catch { /* ignore */ }
        if (connected.value) {
          try { term.focus() } catch { /* ignore */ }
        }
      }, 60)
    })
  }
})

onDeactivated(() => {
  try { if (term) term.blur() } catch { /* ignore */ }
})

// 退出登录 / 登录失效时主动断开（组件真正销毁前也会触发）
watch(() => appState.auth.token, (t) => {
  if (!t && (connected.value || connecting.value || ws)) {
    cleanupWs()
  }
})

onBeforeUnmount(() => {
  if (ws && ws.readyState === WebSocket.OPEN) {
    try { ws.send(JSON.stringify({ type: 'close' })) } catch { /* ignore */ }
  }
  cleanupWs()
  if (resizeHandler) window.removeEventListener('resize', resizeHandler)
  if (term) { try { term.dispose() } catch { /* ignore */ } }
  term = null
})
</script>

<style scoped>
.exec-page { overflow: auto; }
.policy-alert { margin-bottom: 12px; }
.device-bar {
  display: flex;
  align-items: center;
  gap: 14px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}
.bar-item { display: flex; align-items: center; gap: 8px; }
.bar-label { font-size: 13px; color: #4b5563; font-weight: 500; }
.bar-info { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; font-size: 12px; flex: 1; min-width: 220px; }
.bar-role { flex-shrink: 0; }
.dev-opt { display: flex; align-items: center; gap: 8px; font-size: 12.5px; }
.exec-main { min-height: 520px; }
.cmd-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.cmd-input { flex: 1; min-width: 300px; }
.quick-cmds { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; margin: 9px 0 4px; font-size: 12px; }
.quick-tag { cursor: pointer; user-select: none; }
.output-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin: 10px 0 6px;
  font-size: 12px;
}
.oh-left, .oh-right { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; }
.output-box {
  margin: 0;
  background: #0b1220;
  color: #dbeafe;
  border-radius: 8px;
  padding: 12px 14px;
  height: 360px;
  overflow: auto;
  font-size: 12.5px;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-word;
}
.term-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 8px;
}
.tt-left { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; font-size: 12px; }
.tt-right { display: flex; align-items: center; gap: 8px; }
.status-dot { width: 9px; height: 9px; border-radius: 50%; background: #9ca3af; display: inline-block; }
.status-dot.online { background: #22c55e; box-shadow: 0 0 0 3px rgba(34, 197, 94, .18); }
.status-dot.connecting { background: #f59e0b; }
.term-wrap {
  position: relative;
  background: #0b1220;
  border-radius: 8px;
  padding: 8px;
  height: 430px;
  overflow: hidden;
  border: 1px solid #1e293b;
}
.term-el { width: 100%; height: 100%; }
.term-placeholder {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  color: #cbd5e1;
  font-size: 13px;
  background: rgba(11, 18, 32, .92);
  text-align: center;
  padding: 20px;
}
.term-placeholder code {
  background: #1e293b;
  padding: 1px 5px;
  border-radius: 4px;
  color: #93c5fd;
}
.term-tip { margin-top: 8px; font-size: 11.5px; }
.session-log {
  margin: 0;
  background: #0b1220;
  color: #dbeafe;
  border-radius: 8px;
  padding: 12px 14px;
  max-height: 460px;
  overflow: auto;
  font-size: 12.5px;
  line-height: 1.65;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: Consolas, "Courier New", Menlo, monospace;
}
.sess-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 8px;
  font-size: 12px;
}
html.dark .bar-label { color: #cbd5e1; }
html.dark .output-box, html.dark .term-wrap { border: 1px solid #1e293b; }
.replay-item { border: 1px solid #e5e7eb; border-radius: 8px; padding: 8px 10px; margin-bottom: 10px; }
.replay-item.blocked { border-color: #fca5a5; background: #fef2f2; }
.replay-cmd { display: flex; align-items: center; gap: 8px; margin-bottom: 6px; flex-wrap: wrap; }
.replay-line { font-weight: 600; }
.replay-out { margin: 0; max-height: 200px; overflow: auto; background: #0b1220; color: #dbeafe; border-radius: 6px; padding: 8px 10px; font-size: 12px; line-height: 1.55; white-space: pre-wrap; word-break: break-word; }
.replay-out.err { background: #1f0a0a; color: #fecaca; }
</style>
