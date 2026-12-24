<template>
  <div class="page system-page">
    <div class="page-header">
      <div>
        <h2 class="page-title">系统维护</h2>
        <div class="page-subtitle">运行自检、数据库备份与恢复、巡检报告、告警通知与自动化巡检设置</div>
      </div>
      <el-button :icon="Refresh" :loading="loadingDiag" @click="loadDiagnostics">刷新自检</el-button>
    </div>

    <el-tabs v-model="tab" class="card card-pad" @tab-change="onTabChange">
      <!-- 运行自检 -->
      <el-tab-pane label="运行自检" name="diag">
        <div v-if="diag" v-loading="loadingDiag">
          <div class="diag-top">
            <div class="card inner-card">
              <div class="inner-title">服务与运行环境</div>
              <div class="kv-grid">
                <div><span>应用版本</span><b>NetPivot {{ diag.process.app_version }}</b></div>
                <div><span>进程 PID</span><b>{{ diag.process.pid }}</b></div>
                <div><span>运行时长</span><b>{{ fmtUptime(diag.process.uptime_seconds) }}</b></div>
                <div><span>Python</span><b>{{ diag.process.python }}</b></div>
                <div><span>平台</span><b class="ellipsis" :title="diag.process.platform">{{ diag.process.platform }}</b></div>
                <div><span>最近解析</span><b>{{ diag.latest.parsed_at || '-' }}</b></div>
                <div><span>最近采集</span><b>{{ diag.latest.collected_at || '-' }}</b></div>
              </div>
            </div>
            <div class="card inner-card">
              <div class="inner-title">数据规模</div>
              <div class="count-grid">
                <div><b>{{ diag.counts.users }}</b><span>用户</span></div>
                <div><b>{{ diag.counts.networks }}</b><span>网络</span></div>
                <div><b>{{ diag.counts.devices }}</b><span>设备台账</span></div>
                <div><b>{{ diag.counts.assets }}</b><span>已解析设备</span></div>
                <div><b>{{ diag.counts.events }}</b><span>变更事件</span></div>
                <div><b>{{ diag.counts.alerts }}</b><span>未关闭告警</span></div>
              </div>
            </div>
          </div>
          <div class="checks-grid">
            <div v-for="c in diag.checks" :key="c.key" class="check-card" :class="'st-' + c.status">
              <div class="check-icon">
                <el-icon :size="20">
                  <component :is="c.status === 'ok' ? CircleCheckFilled : c.status === 'warn' ? WarningFilled : c.status === 'fail' ? CircleCloseFilled : InfoFilled" />
                </el-icon>
              </div>
              <div class="check-main">
                <div class="check-label">{{ c.label }}</div>
                <div class="check-detail">{{ c.detail }}</div>
              </div>
            </div>
          </div>
          <div class="muted" style="margin-top: 10px">自检时间：{{ diag.generated_at }} · 数据库 {{ (diag.database.size / 1024).toFixed(1) }} KB · 完整性 {{ diag.database.integrity }}</div>
        </div>
      </el-tab-pane>

      <!-- 备份与恢复 -->
      <el-tab-pane label="备份与恢复" name="backup">
        <div class="maint-card">
          <div class="maint-title">下载数据库备份</div>
          <div class="hint">导出当前完整 SQLite 数据库（包含用户、设备台账、IPAM、告警、变更、审计等全部配置与数据），可用于迁移或灾备。</div>
          <div class="toolbar-row" style="margin-top: 10px">
            <el-button type="primary" :loading="backingUp" :icon="Download" @click="downloadBackup">生成并下载备份</el-button>
          </div>
        </div>
        <div class="maint-card">
          <div class="maint-title">上传备份恢复</div>
          <el-alert type="warning" :closable="false" show-icon style="margin: 8px 0"
            title="恢复会覆盖当前数据库全部数据；系统会先自动备份当前数据库，恢复完成后需要重新登录。" />
          <input ref="fileInput" type="file" accept=".db,.sqlite,.sqlite3,.bak" style="display: none" @change="onFilePicked" />
          <el-button :icon="Upload" @click="fileInput?.click()">选择备份文件并恢复</el-button>
        </div>
        <div class="maint-card">
          <div class="maint-title">整机迁移（换电脑部署）</div>
          <div class="hint">
            迁移包 = 数据库 + 主密钥（凭据 / 企微 / TOTP 的加密密钥）+ 快照等运行文件。新电脑装好程序后导入即可完整还原，
            无需手工拷贝 data 目录；导入时会自动把快照目录修正为新机器路径。
          </div>
          <div class="toolbar-row" style="margin-top: 10px">
            <el-checkbox v-model="migrationIncludeFiles">包含快照与文件数据</el-checkbox>
            <el-button type="primary" plain :icon="Download" :loading="exportingMigration" @click="exportMigration">导出迁移包</el-button>
            <el-button :icon="Upload" :loading="importingMigration" @click="migrationInput?.click()">导入迁移包</el-button>
            <input ref="migrationInput" type="file" accept=".zip" style="display: none" @change="onMigrationPicked" />
          </div>
          <el-alert type="warning" :closable="false" show-icon style="margin-top: 8px"
            title="导入会覆盖当前数据库、主密钥与快照文件（系统会先自动备份当前数据库），完成后需要重新登录。" />
          <el-alert v-if="migrationResult" :type="migrationResult.ok ? 'success' : 'error'" :closable="false" show-icon style="margin-top: 8px"
            :title="migrationResult.message" :description="migrationResult.detail" />
        </div>
        <div class="maint-card">
          <div class="maint-title">服务器上的自动备份</div>
          <div class="hint">包含恢复前自动备份与手动生成的备份文件，位于 data/backups/。</div>
          <el-table v-if="backups.length" :data="backups" size="small" style="margin-top: 10px">
            <el-table-column prop="name" label="文件名" min-width="220" />
            <el-table-column label="大小" width="110">
              <template #default="{ row }">{{ (row.size / 1024).toFixed(1) }} KB</template>
            </el-table-column>
            <el-table-column label="时间" width="170">
              <template #default="{ row }">{{ fmtTs(row.mtime) }}</template>
            </el-table-column>
            <el-table-column label="操作" width="110" fixed="right">
              <template #default="{ row }">
                <el-button link size="small" type="danger" @click="restoreByName(row)">恢复此备份</el-button>
              </template>
            </el-table-column>
          </el-table>
          <div v-else class="muted" style="margin-top: 8px">暂无备份文件</div>
        </div>
        <el-alert v-if="restoreResult" :type="restoreResult.ok ? 'success' : 'error'" :closable="false" show-icon
          :title="restoreResult.message" :description="restoreResult.detail" />
      </el-tab-pane>

      <!-- 巡检报告 -->
      <el-tab-pane label="巡检报告" name="reports">
        <div class="ops-form">
          <div class="inner-title">自动巡检与告警通知设置</div>
          <el-form label-width="170px" style="max-width: 720px">
            <el-form-item label="每日自动生成巡检报告">
              <el-switch v-model="ops.report_enabled" />
              <span class="hint" style="margin-left: 10px">每天到点自动生成全量 HTML 巡检报告，并通知管理员</span>
            </el-form-item>
            <el-form-item label="生成时间">
              <el-time-picker v-model="ops.report_time" value-format="HH:mm" format="HH:mm" placeholder="08:00" :disabled="!ops.report_enabled" />
            </el-form-item>
            <el-form-item label="告警推送企业微信">
              <el-switch v-model="ops.alert_wecom_enabled" />
              <span class="hint" style="margin-left: 10px">新告警产生时推送到已配置的企业微信应用（需先在系统设置中配置企业微信）</span>
            </el-form-item>
            <el-form-item label="IP 使用率告警阈值">
              <el-input-number v-model="ops.util_alert_threshold" :min="50" :max="100" :step="1" />
              <span class="hint" style="margin-left: 8px">%</span>
            </el-form-item>
            <el-form-item>
              <el-button type="primary" :loading="savingOps" @click="saveOps">保存设置</el-button>
            </el-form-item>
          </el-form>
        </div>
        <el-divider />
        <div class="toolbar-row">
          <div class="inner-title" style="margin: 0">巡检报告</div>
          <div class="flex1"></div>
          <el-select v-model="reportNetwork" placeholder="全部网络" clearable style="width: 180px">
            <el-option v-for="n in networks" :key="n.network" :label="n.network" :value="n.network" />
          </el-select>
          <el-button :icon="Download" :loading="exportingHealth" @click="exportHealthCsv">导出健康数据 CSV</el-button>
          <el-button type="primary" :icon="Document" :loading="generating" @click="generateReport">立即生成巡检报告</el-button>
        </div>
        <el-table v-if="reports.length" :data="reports" size="small" style="margin-top: 10px">
          <el-table-column prop="name" label="报告文件" min-width="260" show-overflow-tooltip />
          <el-table-column label="大小" width="100">
            <template #default="{ row }">{{ (row.size / 1024).toFixed(1) }} KB</template>
          </el-table-column>
          <el-table-column prop="created_at" label="生成时间" width="170" />
          <el-table-column label="操作" width="150" fixed="right">
            <template #default="{ row }">
              <el-button link size="small" type="primary" @click="previewReport(row)">预览</el-button>
              <el-button link size="small" @click="downloadReportFile(row)">下载</el-button>
            </template>
          </el-table-column>
        </el-table>
        <el-empty v-else description="暂无巡检报告，可点击「立即生成巡检报告」" :image-size="64" />
      </el-tab-pane>

      <!-- 公网安全加固 -->
      <el-tab-pane label="安全加固" name="security">
        <div class="sec-status">
          <div class="sec-pill" :class="sec.public_mode ? 'on' : ''">
            <span>公网模式</span><b>{{ sec.public_mode ? '已开启' : '未开启' }}</b>
          </div>
          <div class="sec-pill" :class="sec.https ? 'on' : 'warn'">
            <span>HTTPS / TLS</span><b>{{ sec.https ? '当前为 HTTPS' : '当前为 HTTP' }}</b>
          </div>
          <div class="sec-pill" :class="sec.default_password_in_use ? 'danger' : 'on'">
            <span>管理员默认口令</span><b>{{ sec.default_password_in_use ? '仍在使用 netpivot' : '已修改' }}</b>
          </div>
          <div class="sec-pill" :class="sec.rate_limit_enabled ? 'on' : 'warn'">
            <span>访问限流</span><b>{{ sec.rate_limit_enabled ? sec.rate_per_min + ' 次/分' : '已关闭' }}</b>
          </div>
          <div class="sec-pill">
            <span>当前客户端 IP</span><b class="mono">{{ sec.client_ip || '-' }}</b>
          </div>
        </div>
        <el-alert v-if="sec.default_password_in_use" type="warning" :closable="false" show-icon style="margin-bottom: 10px"
          title="检测到内置管理员仍在使用默认密码 admin / netpivot：公网模式下所有业务接口会被拒绝，请先点击左下角修改密码。" />
        <el-alert v-if="!sec.https && sec.public_mode" type="warning" :closable="false" show-icon style="margin-bottom: 10px"
          title="公网模式建议启用 HTTPS：可直接用 --ssl-certfile/--ssl-keyfile 启动，或在前面部署 Nginx 反向代理并配置证书。" />
        <div class="ops-form">
          <div class="inner-title">公网暴露安全策略</div>
          <el-form label-width="190px" style="max-width: 860px">
            <el-form-item label="公网模式">
              <el-switch v-model="secForm.sec_public_mode" />
              <span class="hint" style="margin-left: 10px">开启后：关闭 /docs 文档、拒绝跨域请求、高危接口仅本机可调用、默认口令必须修改</span>
            </el-form-item>
            <el-form-item label="IP 白名单（CIDR）">
              <el-input v-model="secForm.sec_ip_allowlist" type="textarea" :rows="2"
                placeholder="例如 192.168.1.0/24, 10.8.0.0/16, 203.0.113.5；留空表示不限制（本机回环始终允许）" />
            </el-form-item>
            <el-form-item label="受信任反向代理">
              <el-input v-model="secForm.sec_trusted_proxies"
                placeholder="如 127.0.0.1, 172.18.0.0/16；仅这些来源的 X-Forwarded-For 会被采信" />
            </el-form-item>
            <el-form-item label="允许的 Host">
              <el-input v-model="secForm.sec_allowed_hosts" placeholder="如 np.example.com, 192.168.1.10；留空不校验 Host" />
            </el-form-item>
            <el-form-item label="允许的跨域来源">
              <el-input v-model="secForm.sec_cors_origins" placeholder="如 https://np.example.com；留空时公网模式仅允许同源" />
            </el-form-item>
            <el-form-item label="访问限流">
              <el-switch v-model="secForm.sec_rate_limit_enabled" />
              <span class="hint" style="margin-left: 8px">普通 API</span>
              <el-input-number v-model="secForm.sec_rate_per_min" :min="10" :max="100000" size="small" style="margin-left: 6px; width: 120px" />
              <span class="hint" style="margin-left: 8px">次/分 · 登录</span>
              <el-input-number v-model="secForm.sec_login_rate_per_min" :min="5" :max="10000" size="small" style="margin-left: 6px; width: 110px" />
              <span class="hint" style="margin-left: 8px">次/分</span>
            </el-form-item>
            <el-form-item label="登录失败 IP 封禁">
              <span class="hint" style="margin-right: 6px">10 分钟内失败</span>
              <el-input-number v-model="secForm.sec_login_fail_limit" :min="3" :max="1000" size="small" style="width: 100px" />
              <span class="hint" style="margin: 0 6px">次封禁</span>
              <el-input-number v-model="secForm.sec_block_minutes" :min="1" :max="1440" size="small" style="width: 100px" />
              <span class="hint" style="margin-left: 6px">分钟</span>
            </el-form-item>
            <el-form-item label="请求体上限">
              <el-input-number v-model="secForm.sec_max_body_mb" :min="1" :max="100" size="small" />
              <span class="hint" style="margin-left: 8px">MB（数据库恢复接口单独放宽至 350MB）</span>
            </el-form-item>
            <el-form-item label="强制 HSTS">
              <el-switch v-model="secForm.sec_hsts" />
              <span class="hint" style="margin-left: 10px">HTTPS 访问时自动下发 HSTS；仅在确认全站 HTTPS 后手动开启</span>
            </el-form-item>
            <el-form-item>
              <el-button type="primary" :loading="savingSec" @click="saveSecurity">保存安全策略</el-button>
              <el-button type="danger" plain :loading="savingSec" @click="hardenPublic">一键公网加固</el-button>
            </el-form-item>
          </el-form>
        </div>

        <div class="sec-cols">
          <div class="ops-form" style="flex: 1; min-width: 280px">
            <div class="inner-title" style="display: flex; justify-content: space-between; align-items: center">
              <span>临时封禁 IP</span>
              <el-button link size="small" :icon="Refresh" @click="loadSecurity">刷新</el-button>
            </div>
            <el-table v-if="sec.blocked_ips?.length" :data="sec.blocked_ips" size="small">
              <el-table-column prop="ip" label="IP" width="150">
                <template #default="{ row }"><span class="mono">{{ row.ip }}</span></template>
              </el-table-column>
              <el-table-column label="剩余时间">
                <template #default="{ row }">{{ row.remaining_seconds }} 秒</template>
              </el-table-column>
              <el-table-column label="操作" width="90">
                <template #default="{ row }">
                  <el-button link size="small" type="primary" @click="unblock(row.ip)">解除</el-button>
                </template>
              </el-table-column>
            </el-table>
            <div v-else class="muted" style="padding: 10px 0">当前没有被封禁的 IP</div>
          </div>
          <div class="ops-form" style="flex: 2; min-width: 320px">
            <div class="inner-title">最近安全事件</div>
            <el-table v-if="secEvents.length" :data="secEvents" size="small" max-height="240">
              <el-table-column prop="ts" label="时间" width="150" />
              <el-table-column prop="ip" label="来源 IP" width="120" />
              <el-table-column prop="target" label="对象" width="140" />
              <el-table-column prop="detail" label="详情" min-width="180" show-overflow-tooltip />
            </el-table>
            <div v-else class="muted" style="padding: 10px 0">暂无安全事件</div>
          </div>
        </div>
      </el-tab-pane>
    </el-tabs>

    <el-dialog v-model="preview.visible" :title="`巡检报告预览 · ${preview.name}`" width="86%" top="4vh">
      <div class="preview-wrap">
        <iframe v-if="preview.html" :srcdoc="preview.html" class="preview-frame" title="巡检报告预览"></iframe>
      </div>
      <template #footer>
        <el-button @click="preview.visible = false">关闭</el-button>
        <el-button type="primary" @click="downloadHtml(preview.name, preview.html)">下载 HTML</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  Refresh, Download, Upload, Document, CircleCheckFilled, WarningFilled, CircleCloseFilled, InfoFilled,
} from '@element-plus/icons-vue'
import { get, post, put } from '../api'
import { appState, clearAuth, refreshOverview } from '../store'

const router = useRouter()
const tab = ref('diag')
const diag = ref(null)
const loadingDiag = ref(false)
const backups = ref([])
const reports = ref([])
const networks = ref([])
const reportNetwork = ref('')
const generating = ref(false)
const exportingHealth = ref(false)
const backingUp = ref(false)
const savingOps = ref(false)
const fileInput = ref(null)
const restoreResult = ref(null)
const ops = reactive({ report_enabled: false, report_time: '08:00', alert_wecom_enabled: false, util_alert_threshold: 90 })
const preview = reactive({ visible: false, name: '', html: '' })
const sec = reactive({ blocked_ips: [] })
const secEvents = ref([])
const savingSec = ref(false)
const secForm = reactive({
  sec_public_mode: false, sec_ip_allowlist: '', sec_trusted_proxies: '', sec_allowed_hosts: '',
  sec_cors_origins: '', sec_rate_limit_enabled: true, sec_rate_per_min: 600, sec_login_rate_per_min: 60,
  sec_login_fail_limit: 20, sec_block_minutes: 30, sec_max_body_mb: 8, sec_hsts: false,
})

function fillSecForm(data) {
  // 后端状态接口返回的字段不带 sec_ 前缀（如 public_mode、rate_per_min），表单使用 sec_ 前缀
  for (const k of Object.keys(secForm)) {
    const short = k.replace(/^sec_/, '')
    const val = k in data ? data[k] : data[short]
    if (val !== undefined && val !== null) secForm[k] = val
  }
}

async function loadSecurity() {
  try {
    const res = await get('/api/settings/security')
    Object.assign(sec, res)
    fillSecForm(res)
    try {
      const ev = await get('/api/security/events?limit=30')
      secEvents.value = ev.items || []
    } catch {
      secEvents.value = []
    }
  } catch (e) {
    ElMessage.error(e.message)
  }
}

async function saveSecurity() {
  savingSec.value = true
  try {
    const res = await put('/api/settings/security', { ...secForm })
    Object.assign(sec, res)
    fillSecForm(res)
    ElMessage.success('安全策略已保存')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    savingSec.value = false
  }
}

async function hardenPublic() {
  try {
    await ElMessageBox.confirm(
      '将开启公网模式（关闭接口文档、拒绝跨域请求、高危接口仅本机可用）、启用更严格限流（普通 300 次/分、登录 30 次/分，登录失败 20 次/10 分钟封禁 30 分钟）。若管理员仍使用默认密码，需立即修改密码。确定继续？',
      '一键公网加固', { type: 'warning', confirmButtonText: '确认加固', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  savingSec.value = true
  try {
    const payload = {
      ...secForm,
      sec_public_mode: true,
      sec_rate_limit_enabled: true,
      sec_rate_per_min: 300,
      sec_login_rate_per_min: 30,
      sec_login_fail_limit: 20,
      sec_block_minutes: 30,
      sec_max_body_mb: 8,
    }
    const res = await put('/api/settings/security', payload)
    Object.assign(sec, res)
    fillSecForm(res)
    ElMessage.success('已完成公网加固配置')
    if (res.default_password_in_use) {
      ElMessage({ type: 'warning', message: '请立即通过左下角用户菜单修改 admin 默认密码，否则公网模式下业务接口会被拒绝', duration: 6000 })
    }
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    savingSec.value = false
  }
}

async function unblock(ip) {
  try {
    const res = await post('/api/security/unblock', { ip })
    Object.assign(sec, res)
    ElMessage.success(`已解除对 ${ip} 的封禁`)
  } catch (e) {
    ElMessage.error(e.message)
  }
}

function fmtUptime(sec) {
  if (!sec && sec !== 0) return '-'
  const h = Math.floor(sec / 3600)
  const m = Math.floor((sec % 3600) / 60)
  const s = sec % 60
  return `${h} 小时 ${m} 分 ${s} 秒`
}
function fmtTs(ts) {
  if (!ts) return ''
  return new Date(ts * 1000).toLocaleString('zh-CN', { hour12: false })
}

async function loadDiagnostics() {
  loadingDiag.value = true
  try {
    diag.value = await get('/api/system/diagnostics')
    backups.value = (await get('/api/system/backups')).items || []
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loadingDiag.value = false
  }
}

async function loadOps() {
  try {
    const res = await get('/api/settings/ops')
    Object.assign(ops, res)
  } catch (e) {
    ElMessage.error(e.message)
  }
}

async function loadReports() {
  try {
    reports.value = (await get('/api/reports')).items || []
  } catch (e) {
    ElMessage.error(e.message)
  }
}

async function saveOps() {
  savingOps.value = true
  try {
    const res = await put('/api/settings/ops', {
      report_enabled: ops.report_enabled,
      report_time: ops.report_time || '08:00',
      alert_wecom_enabled: ops.alert_wecom_enabled,
      util_alert_threshold: ops.util_alert_threshold,
    })
    Object.assign(ops, res)
    ElMessage.success('设置已保存')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    savingOps.value = false
  }
}

async function downloadBackup() {
  backingUp.value = true
  try {
    const token = localStorage.getItem('netpivot.token') || ''
    const resp = await fetch('/api/system/backup', { headers: { Authorization: `Bearer ${token}` } })
    if (!resp.ok) throw new Error(`备份失败: HTTP ${resp.status}`)
    const blob = await resp.blob()
    const cd = resp.headers.get('content-disposition') || ''
    const m = cd.match(/filename="?([^";]+)"?/)
    saveBlob(blob, m ? m[1] : `netpivot-backup-${Date.now()}.db`)
    ElMessage.success('备份已生成并开始下载')
    backups.value = (await get('/api/system/backups')).items || []
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    backingUp.value = false
  }
}

function saveBlob(blob, filename) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 1500)
}

function readFileBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => {
      const s = String(reader.result || '')
      resolve(s.includes(',') ? s.split(',')[1] : s)
    }
    reader.onerror = () => reject(new Error('读取文件失败'))
    reader.readAsDataURL(file)
  })
}

async function onFilePicked(ev) {
  const file = ev.target.files?.[0]
  ev.target.value = ''
  if (!file) return
  try {
    await ElMessageBox.confirm(`确定使用「${file.name}」恢复数据库？当前数据将被覆盖（系统会先自动备份当前数据库）。`, '恢复数据库备份', {
      type: 'warning', confirmButtonText: '确认恢复', cancelButtonText: '取消',
    })
  } catch {
    return
  }
  try {
    const b64 = await readFileBase64(file)
    const res = await post('/api/system/restore', { data_base64: b64 })
    handleRestoreSuccess(res)
  } catch (e) {
    restoreResult.value = { ok: false, message: '恢复失败', detail: e.message }
    ElMessage.error(e.message)
  }
}

async function restoreByName(row) {
  try {
    await ElMessageBox.confirm(`确定恢复到备份「${row.name}」？当前数据将被覆盖（系统会先自动备份当前数据库）。`, '恢复数据库备份', {
      type: 'warning', confirmButtonText: '确认恢复', cancelButtonText: '取消',
    })
  } catch {
    return
  }
  try {
    const res = await post('/api/system/restore', { name: row.name })
    handleRestoreSuccess(res)
  } catch (e) {
    restoreResult.value = { ok: false, message: '恢复失败', detail: e.message }
    ElMessage.error(e.message)
  }
}

// ===== 整机迁移 =====
const exportingMigration = ref(false)
const importingMigration = ref(false)
const migrationIncludeFiles = ref(true)
const migrationInput = ref(null)
const migrationResult = ref(null)

async function exportMigration() {
  exportingMigration.value = true
  try {
    const token = localStorage.getItem('netpivot.token') || ''
    const url = `/api/system/migration/export?include_files=${migrationIncludeFiles.value ? 'true' : 'false'}`
    const resp = await fetch(url, { headers: { Authorization: `Bearer ${token}` } })
    if (!resp.ok) throw new Error(`导出失败: HTTP ${resp.status}`)
    const blob = await resp.blob()
    const cd = resp.headers.get('content-disposition') || ''
    const m = cd.match(/filename="?([^";]+)"?/)
    saveBlob(blob, m ? m[1] : `netpivot-migration-${Date.now()}.zip`)
    ElMessage.success('迁移包已生成并开始下载')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    exportingMigration.value = false
  }
}

async function onMigrationPicked(ev) {
  const file = ev.target.files?.[0]
  ev.target.value = ''
  if (!file) return
  try {
    await ElMessageBox.confirm(
      `确定导入迁移包「${file.name}」？当前数据库、主密钥与快照文件将被覆盖（系统会先自动备份当前数据库）。`,
      '导入整机迁移包', { type: 'warning', confirmButtonText: '确认导入', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  importingMigration.value = true
  try {
    const b64 = await readFileBase64(file)
    const res = await post('/api/system/migration/import', { data_base64: b64 })
    handleMigrationSuccess(res)
  } catch (e) {
    migrationResult.value = { ok: false, message: '导入失败', detail: e.message }
    ElMessage.error(e.message)
  } finally {
    importingMigration.value = false
  }
}

function handleMigrationSuccess(res) {
  const files = res.files || {}
  const parts = [
    `恢复前自动备份：${res.pre_backup || '-'}`,
    `数据：用户 ${res.counts?.users} / 网络 ${res.counts?.networks} / 设备 ${res.counts?.devices} / 资产 ${res.counts?.assets}`,
    `主密钥：${res.master_key_restored ? '已还原（凭据可正常解密）' : '未变更'}`,
    `文件：${Object.entries(files).map(([k, v]) => `${k} ${v} 个`).join('、') || '无'}`,
  ]
  if (res.snapshot_root_to) parts.push(`快照目录已改为：${res.snapshot_root_to}`)
  migrationResult.value = { ok: true, message: res.message || '导入成功', detail: parts.join('；') }
  ElMessage.success('迁移包导入成功，即将重新登录')
  clearAuth()
  setTimeout(() => router.replace('/login'), 1500)
}

function handleRestoreSuccess(res) {
  restoreResult.value = {
    ok: true, message: res.message || '恢复成功',
    detail: `恢复前自动备份：${res.pre_backup || '-'}；恢复后数据：用户 ${res.counts?.users} / 网络 ${res.counts?.networks} / 设备 ${res.counts?.devices} / 资产 ${res.counts?.assets}`,
  }
  ElMessage.success('恢复成功，即将重新登录')
  clearAuth()
  setTimeout(() => router.replace('/login'), 1200)
}

async function generateReport() {
  generating.value = true
  try {
    const res = await post('/api/reports/generate', { network: reportNetwork.value || '' })
    ElMessage.success(`报告已生成：${res.name}（健康分 ${res.score}）`)
    await loadReports()
    preview.name = res.name
    preview.html = res.html
    preview.visible = true
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    generating.value = false
  }
}

async function exportHealthCsv() {
  exportingHealth.value = true
  try {
    const net = reportNetwork.value || ''
    const text = await get(`/api/health/export${net ? `?network=${encodeURIComponent(net)}` : ''}`)
    const blob = new Blob([String(text || '')], { type: 'text/csv;charset=utf-8' })
    saveBlob(blob, `netpivot-health-${new Date().toISOString().slice(0, 10)}.csv`)
    ElMessage.success('健康数据已导出，可用 Excel 打开')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    exportingHealth.value = false
  }
}

async function previewReport(row) {
  try {
    const res = await get(`/api/reports/${encodeURIComponent(row.name)}`)
    preview.name = row.name
    preview.html = res.html || ''
    preview.visible = true
  } catch (e) {
    ElMessage.error(e.message)
  }
}

async function downloadReportFile(row) {
  try {
    const res = await get(`/api/reports/${encodeURIComponent(row.name)}`)
    downloadHtml(row.name, res.html || '')
  } catch (e) {
    ElMessage.error(e.message)
  }
}

function downloadHtml(name, html) {
  const blob = new Blob([html || ''], { type: 'text/html;charset=utf-8' })
  saveBlob(blob, name || 'report.html')
}

function onTabChange(name) {
  if (name === 'diag') loadDiagnostics()
  if (name === 'backup') loadDiagnostics()
  if (name === 'reports') {
    loadOps()
    loadReports()
  }
  if (name === 'security') loadSecurity()
}

onMounted(async () => {
  loadDiagnostics()
  loadOps()
  loadReports()
  loadSecurity()
  try {
    if (!appState.networks.length) await refreshOverview()
    networks.value = appState.networks || []
  } catch {
    /* ignore */
  }
})
</script>

<style scoped>
.system-page {
  overflow: auto;
}
.diag-top {
  display: grid;
  grid-template-columns: 1.2fr 1fr;
  gap: 12px;
  margin-bottom: 12px;
}
@media (max-width: 900px) {
  .diag-top {
    grid-template-columns: 1fr;
  }
}
.inner-card {
  border: 1px solid #e5e7eb;
  border-radius: 9px;
  padding: 12px 14px;
  background: #fbfcfe;
}
.inner-title {
  font-size: 13.5px;
  font-weight: 600;
  color: #374151;
  margin-bottom: 10px;
}
.kv-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px 14px;
  font-size: 12.5px;
}
.kv-grid > div {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
}
.kv-grid span {
  color: #6b7280;
  flex-shrink: 0;
}
.kv-grid b {
  color: #111827;
  font-weight: 500;
  text-align: right;
}
.count-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 8px;
}
.count-grid > div {
  background: #fff;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  padding: 8px;
  text-align: center;
}
.count-grid b {
  display: block;
  font-size: 19px;
  color: #111827;
}
.count-grid span {
  font-size: 11px;
  color: #6b7280;
}
.checks-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
  gap: 10px;
}
.check-card {
  display: flex;
  gap: 10px;
  align-items: flex-start;
  border: 1px solid #e5e7eb;
  border-left: 3px solid #94a3b8;
  border-radius: 9px;
  padding: 10px 12px;
  background: #fff;
}
.check-card.st-ok { border-left-color: #16a34a; }
.check-card.st-warn { border-left-color: #f59e0b; }
.check-card.st-fail { border-left-color: #dc2626; }
.check-icon { color: #64748b; margin-top: 1px; }
.check-card.st-ok .check-icon { color: #16a34a; }
.check-card.st-warn .check-icon { color: #d97706; }
.check-card.st-fail .check-icon { color: #dc2626; }
.check-label {
  font-size: 13px;
  font-weight: 600;
  color: #111827;
  margin-bottom: 2px;
}
.check-detail {
  font-size: 12px;
  color: #6b7280;
  line-height: 1.55;
  word-break: break-all;
}
.maint-card {
  border: 1px solid #e5e7eb;
  border-radius: 9px;
  padding: 14px 16px;
  margin-bottom: 12px;
  background: #fbfcfe;
  max-width: 860px;
}
.maint-title {
  font-size: 14px;
  font-weight: 600;
  color: #374151;
}
.ops-form {
  border: 1px solid #e5e7eb;
  border-radius: 9px;
  padding: 14px 16px;
  background: #fbfcfe;
}
.preview-wrap {
  height: 72vh;
  background: #f1f5f9;
  border-radius: 8px;
  overflow: hidden;
}
.preview-frame {
  width: 100%;
  height: 100%;
  border: none;
  background: #fff;
}
.sec-status {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
  gap: 10px;
  margin-bottom: 12px;
}
.sec-pill {
  border: 1px solid #e5e7eb;
  border-radius: 9px;
  padding: 9px 12px;
  background: #fbfcfe;
}
.sec-pill span {
  display: block;
  font-size: 11.5px;
  color: #6b7280;
}
.sec-pill b {
  display: block;
  font-size: 14px;
  color: #111827;
  margin-top: 3px;
}
.sec-pill.on {
  border-color: #86efac;
  background: #f0fdf4;
}
.sec-pill.on b { color: #15803d; }
.sec-pill.warn {
  border-color: #fcd34d;
  background: #fffbeb;
}
.sec-pill.warn b { color: #b45309; }
.sec-pill.danger {
  border-color: #fca5a5;
  background: #fef2f2;
}
.sec-pill.danger b { color: #b91c1c; }
.sec-cols {
  display: flex;
  gap: 12px;
  margin-top: 12px;
  flex-wrap: wrap;
}
html.dark .inner-card, html.dark .maint-card, html.dark .ops-form, html.dark .check-card { background: #0f172a; border-color: #1f2937; }
html.dark .inner-title, html.dark .maint-title, html.dark .check-label, html.dark .kv-grid b, html.dark .count-grid b { color: #e5e7eb; }
</style>
