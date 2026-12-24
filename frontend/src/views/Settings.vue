<template>
  <div class="page">
    <div class="page-header">
      <div>
        <h2 class="page-title">系统设置</h2>
        <div class="page-subtitle">快照目录、大模型、消息下发通道（企业微信 / 短信网关）、远程服务器与数据维护</div>
      </div>
      <el-button :icon="Refresh" @click="loadAll">刷新</el-button>
    </div>

    <el-tabs v-model="tab" class="card card-pad">
      <!-- 通用 -->
      <el-tab-pane label="通用设置" name="general">
        <el-form label-width="150px" style="max-width: 760px">
          <el-form-item label="快照根目录">
            <el-input v-model="general.snapshot_root" placeholder="例如 D:\NetSnapshots" />
            <div class="hint">目录结构：&lt;根目录&gt;/&lt;网络名&gt;/&lt;批次目录&gt;/&lt;设备IP&gt;.txt；修改后自动创建目录。</div>
          </el-form-item>
          <el-form-item label="自动开启 LLDP">
            <el-switch v-model="general.auto_enable_lldp" />
            <span class="hint" style="margin-left: 10px">开启后采集时会尝试进入系统视图执行 lldp enable（会修改设备配置，请谨慎使用）</span>
          </el-form-item>
          <el-form-item label="采集并发数量">
            <el-input-number v-model="general.collect_max_workers" :min="1" :max="128" :step="1" />
            <span class="hint" style="margin-left: 10px">同时采集的设备数量，默认 16；数值越大采集越快，但可能增加设备与网络压力</span>
          </el-form-item>
          <el-form-item>
            <el-button type="primary" :loading="general.saving" @click="saveGeneral">保存通用设置</el-button>
          </el-form-item>
        </el-form>
      </el-tab-pane>

      <!-- 大模型 -->
      <el-tab-pane label="大模型配置" name="llm">
        <el-form label-width="120px" style="max-width: 860px">
          <el-form-item label="服务模板">
            <div class="template-list">
              <el-button v-for="t in templates" :key="t.key" size="small" round @click="applyTemplate(t)">{{ t.name }}</el-button>
            </div>
          </el-form-item>
          <el-form-item label="API 地址">
            <el-input v-model="llm.api_base" placeholder="https://api.deepseek.com/v1" />
          </el-form-item>
          <el-form-item label="API Key">
            <el-input v-model="llm.api_key" type="password" show-password placeholder="sk-..." />
          </el-form-item>
          <el-form-item label="模型名称">
            <el-input v-model="llm.model" placeholder="deepseek-chat" />
          </el-form-item>
          <el-form-item label="系统提示词">
            <el-input v-model="llm.system_prompt" type="textarea" :rows="8" class="mono" />
          </el-form-item>
          <el-form-item>
            <el-button type="primary" :loading="llm.saving" @click="saveLlm">保存配置</el-button>
            <el-button :loading="llm.testing" @click="testLlm">测试连接</el-button>
          </el-form-item>
          <el-form-item v-if="llm.testResult">
            <el-alert :type="llm.testResult.ok ? 'success' : 'error'" :closable="false" show-icon
              :title="llm.testResult.ok ? '连接成功' : '连接失败'"
              :description="llm.testResult.reply || llm.testResult.message" />
          </el-form-item>
        </el-form>
      </el-tab-pane>

      <!-- 企业微信 -->
      <el-tab-pane name="wecom">
        <template #label>企业微信 <i class="cfg-dot" :class="{ on: wecom.enabled }"></i></template>
        <el-form label-width="150px" style="max-width: 820px">
          <el-form-item label="启用推送"><el-switch v-model="wecom.enabled" /></el-form-item>
          <el-form-item label="企业 ID (corpId)"><el-input v-model="wecom.company_id" placeholder="ww..." /></el-form-item>
          <el-form-item label="应用 AgentId"><el-input v-model="wecom.app_id" placeholder="1000002" /></el-form-item>
          <el-form-item label="应用 Secret"><el-input v-model="wecom.app_secret" type="password" show-password /></el-form-item>
          <el-divider content-position="left">回调服务配置（可选）</el-divider>
          <el-form-item label="回调 URL">
            <el-input :model-value="callbackUrl" readonly>
              <template #append><el-button @click="copyText(callbackUrl)">复制</el-button></template>
            </el-input>
            <div class="hint">在企业微信应用后台配置此 URL，Token 与 EncodingAESKey 与下方一致；需公网可达才能接收消息。</div>
          </el-form-item>
          <el-form-item label="回调 Token"><el-input v-model="wecom.callback_token" placeholder="自定义 Token" /></el-form-item>
          <el-form-item label="EncodingAESKey"><el-input v-model="wecom.callback_aes_key" type="password" show-password placeholder="43 位 EncodingAESKey" /></el-form-item>
          <el-form-item label="测试接收人">
            <el-input v-model="wecom.touser" placeholder="@all 或成员账号" style="width: 220px" />
          </el-form-item>
          <el-form-item>
            <el-button type="primary" :loading="wecom.saving" @click="saveWecom">保存配置</el-button>
            <el-button :loading="wecom.testing" @click="testWecom">发送测试消息</el-button>
          </el-form-item>
          <el-form-item label="发送拓扑图">
            <el-select v-model="wecom.network" placeholder="选择网络" style="width: 200px">
              <el-option v-for="n in networks" :key="n.network" :label="n.network" :value="n.network" />
            </el-select>
            <el-button style="margin-left: 10px" :loading="wecom.sendingTopo" @click="sendWecomTopo">推送最新导出的拓扑 PNG</el-button>
          </el-form-item>
          <el-form-item v-if="wecom.result">
            <el-alert :type="wecom.result.ok ? 'success' : 'warning'" :closable="false" show-icon
              :title="wecom.result.ok ? '发送成功' : '发送失败'" :description="wecom.result.message" />
          </el-form-item>
        </el-form>
      </el-tab-pane>

      <!-- 短信网关 -->
      <el-tab-pane name="sms">
        <template #label>短信网关 <i class="cfg-dot" :class="{ on: sms.enabled && sms.api_url }"></i></template>
        <el-form label-width="150px" style="max-width: 860px">
          <el-form-item label="启用短信网关"><el-switch v-model="sms.enabled" /></el-form-item>
          <el-form-item label="网关地址 / URL 模板">
            <el-input v-model="sms.api_url" placeholder="例如 https://sms.example.com/send?mobile={phone}&content={content}" />
            <div class="hint">支持占位符 <code>{phone}</code> 与 <code>{content}</code>；GET 请求会自动 URL 编码，POST 时用于替换地址查询参数。</div>
          </el-form-item>
          <el-form-item label="请求方法">
            <el-radio-group v-model="sms.method">
              <el-radio-button value="GET">GET</el-radio-button>
              <el-radio-button value="POST">POST</el-radio-button>
            </el-radio-group>
          </el-form-item>
          <el-form-item label="请求头 (JSON)">
            <el-input v-model="sms.headers" type="textarea" :rows="2" class="mono" placeholder='{"Authorization": "Bearer xxx"}' />
          </el-form-item>
          <el-form-item label="请求体模板">
            <el-input v-model="sms.body_template" type="textarea" :rows="2" class="mono"
                      placeholder='JSON 模板，例如 {"mobile":"{phone}","content":"{content}"}；留空默认发送 {"mobile","content"}' />
            <div class="hint">仅 POST 生效；"{content}" 会自动做 JSON 字符串转义。</div>
          </el-form-item>
          <el-form-item>
            <el-button type="primary" :loading="sms.saving" @click="saveSms">保存配置</el-button>
          </el-form-item>
          <el-divider content-position="left">测试发送</el-divider>
          <el-form-item label="测试手机号">
            <el-input v-model="sms.testPhone" placeholder="接收测试短信的手机号" style="width: 220px" />
            <el-button style="margin-left: 10px" :loading="sms.testing" @click="testSms">发送测试短信</el-button>
          </el-form-item>
          <el-form-item v-if="sms.result">
            <el-alert :type="sms.result.ok ? 'success' : 'warning'" :closable="false" show-icon
              :title="sms.result.ok ? '发送成功' : '发送失败'" :description="sms.result.message + (sms.result.detail ? '：' + sms.result.detail : '')" />
          </el-form-item>
          <el-form-item label="用途说明">
            <div class="hint">
              管理员审批注册申请通过后，系统会随机生成符合密码规范的初始密码，并按所选方式（短信/企业微信）发送给申请人；
              若网关未配置或发送失败，审批结果页会展示随机密码供管理员手动告知。
            </div>
          </el-form-item>
        </el-form>
      </el-tab-pane>

      <!-- 远程服务器 -->
      <el-tab-pane name="remote">
        <template #label>远程服务器 <i class="cfg-dot" :class="{ on: remote.enabled }"></i></template>
        <el-form label-width="150px" style="max-width: 820px">
          <el-form-item label="启用远程同步"><el-switch v-model="remote.enabled" /></el-form-item>
          <el-form-item label="主机地址"><el-input v-model="remote.host" placeholder="192.168.1.100 或域名" /></el-form-item>
          <el-form-item label="SSH 端口"><el-input-number v-model="remote.ssh_port" :min="1" :max="65535" /></el-form-item>
          <el-form-item label="用户名"><el-input v-model="remote.username" /></el-form-item>
          <el-form-item label="密码"><el-input v-model="remote.password" type="password" show-password /></el-form-item>
          <el-form-item label="私钥路径">
            <el-input v-model="remote.private_key_path" placeholder="本地私钥文件路径（优先于密码）" />
          </el-form-item>
          <el-form-item label="远程拓扑目录"><el-input v-model="remote.remote_topo_dir" placeholder="/root/wecom/topo" /></el-form-item>
          <el-form-item>
            <el-button type="primary" :loading="remote.saving" @click="saveRemote">保存配置</el-button>
            <el-button :loading="remote.testing" @click="testRemote">测试连接</el-button>
          </el-form-item>
          <el-form-item v-if="remote.result">
            <el-alert :type="remote.result.ok ? 'success' : 'warning'" :closable="false" show-icon
              :title="remote.result.ok ? '成功' : '失败'" :description="remote.result.message" />
          </el-form-item>
          <el-form-item label="上传拓扑文件">
            <el-select v-model="remote.network" placeholder="选择网络" style="width: 200px">
              <el-option v-for="n in networks" :key="n.network" :label="n.network" :value="n.network" />
            </el-select>
            <el-button style="margin-left: 10px" :loading="remote.uploading" @click="uploadRemote">上传到远程服务器</el-button>
          </el-form-item>
          <el-form-item v-if="remote.uploadResult">
            <div class="upload-list">
              <div v-for="(r, i) in remote.uploadResult" :key="i" class="muted">
                <el-tag size="small" :type="r.ok ? 'success' : 'danger'">{{ r.ok ? '成功' : '失败' }}</el-tag>
                {{ r.path }} — {{ r.message }}
              </div>
            </div>
          </el-form-item>
        </el-form>
      </el-tab-pane>

      <!-- 数据维护 -->
      <el-tab-pane label="数据维护" name="maintenance">
        <div style="max-width: 760px">
          <div class="maint-card">
            <div class="maint-title">从 TopoNet 导入配置</div>
            <div class="hint">读取旧版 TopoNet 项目目录下的 db/global_config.db，导入凭证、网络与设备台账（不会导入明文 API Key）。</div>
            <div class="toolbar-row" style="margin-top: 10px">
              <el-input v-model="maint.legacyDir" placeholder="旧版 TopoNet 项目目录，例如 C:\toponet" style="width: 360px" />
              <el-button type="primary" plain :loading="maint.importing" @click="importLegacy">导入配置</el-button>
            </div>
          </div>
          <div class="maint-card">
            <div class="maint-title">清除已解析数据</div>
            <div class="hint">删除解析后的设备资产、LLDP、ARP、MAC、路由、接口、STP 数据（原始快照文件不受影响）。</div>
            <div class="toolbar-row" style="margin-top: 10px">
              <el-select v-model="maint.clearNetwork" placeholder="全部网络" clearable style="width: 200px">
                <el-option v-for="n in networks" :key="n.network" :label="n.network" :value="n.network" />
              </el-select>
              <el-button type="danger" plain @click="clearParsed">清除解析数据</el-button>
            </div>
          </div>
          <div class="maint-card">
            <div class="maint-title">重置配置数据</div>
            <div class="hint">清空网络分组、设备库与凭证库，操作不可恢复，请谨慎使用。</div>
            <div class="toolbar-row" style="margin-top: 10px; gap: 16px">
              <el-checkbox v-model="maint.resetNetworks">网络列表</el-checkbox>
              <el-checkbox v-model="maint.resetDevices">设备库</el-checkbox>
              <el-checkbox v-model="maint.resetCredentials">凭证库</el-checkbox>
              <el-button type="danger" @click="resetConfig">执行重置</el-button>
            </div>
          </div>
        </div>
      </el-tab-pane>

      <!-- 平台扩展 -->
      <el-tab-pane label="平台扩展" name="platform">
        <div style="max-width: 880px">
          <div class="maint-card">
            <div class="maint-title">Webhook 告警推送</div>
            <div class="toolbar-row" style="margin-top: 10px">
              <el-switch v-model="platform.webhook.enabled" active-text="启用" />
              <el-input v-model="platform.webhook.url" placeholder="https://example.com/hook" style="width: 420px" />
              <el-button type="primary" plain :loading="platform.webhook.saving" @click="saveWebhook">保存</el-button>
              <el-button :loading="platform.webhook.testing" @click="testWebhook">测试</el-button>
            </div>
            <div class="toolbar-row" style="margin-top: 8px">
              <span class="muted">推送事件</span>
              <el-checkbox-group v-model="platform.webhook.events">
                <el-checkbox v-for="e in webhookEventOptions" :key="e.value" :value="e.value">{{ e.label }}</el-checkbox>
              </el-checkbox-group>
            </div>
            <div class="hint">可同时订阅多类事件；勾选后保存即生效。测试按钮不受事件订阅限制。</div>
            <div class="hint" v-if="platform.webhook.testResult">{{ platform.webhook.testResult }}</div>
          </div>
          <div class="maint-card">
            <div class="maint-title">数据保留策略</div>
            <div class="hint">开启后调度器每天自动清理过期数据（0 表示不清理该类数据）。</div>
            <div class="toolbar-row" style="margin-top: 10px">
              <el-switch v-model="platform.retention.enabled" active-text="启用自动清理" />
              <span class="muted">快照(天)</span><el-input-number v-model="platform.retention.retention_snapshot_days" :min="0" :max="3650" size="small" />
              <span class="muted">日志(天)</span><el-input-number v-model="platform.retention.retention_log_days" :min="0" :max="3650" size="small" />
              <span class="muted">会话(天)</span><el-input-number v-model="platform.retention.retention_session_days" :min="0" :max="3650" size="small" />
            </div>
            <div class="toolbar-row" style="margin-top: 8px">
              <span class="muted">审计(天)</span><el-input-number v-model="platform.retention.retention_audit_days" :min="0" :max="3650" size="small" />
              <span class="muted">可观测性(天)</span><el-input-number v-model="platform.retention.retention_metric_days" :min="0" :max="3650" size="small" />
              <span class="muted">备份(天)</span><el-input-number v-model="platform.retention.retention_backup_days" :min="0" :max="3650" size="small" />
              <el-button type="primary" plain :loading="platform.retention.saving" @click="saveRetention">保存策略</el-button>
              <el-button :loading="platform.retention.previewing" @click="previewRetention">预览待清理</el-button>
              <el-button type="danger" plain :loading="platform.retention.cleaning" @click="cleanRetention">立即清理</el-button>
            </div>
            <div class="hint" v-if="platform.retention.previewText">{{ platform.retention.previewText }}</div>
          </div>
          <div class="maint-card">
            <div class="maint-title">双因子认证（TOTP）</div>
            <div class="hint">开启后登录除密码外还需输入验证器 App 的 6 位动态验证码。当前状态：{{ appState.auth.user?.totp_enabled ? '已开启' : '未开启' }}</div>
            <div v-if="!appState.auth.user?.totp_enabled" class="toolbar-row" style="margin-top: 10px">
              <el-button type="primary" plain @click="startTotp">生成绑定密钥</el-button>
              <template v-if="platform.totp.secret">
                <el-input v-model="platform.totp.code" placeholder="输入 6 位动态码" style="width: 160px" />
                <el-button type="primary" @click="enableTotp">验证并启用</el-button>
              </template>
            </div>
            <div v-if="platform.totp.secret" class="hint">
              密钥：<span class="mono">{{ platform.totp.secret }}</span>（添加到支持 TOTP 的验证器 App 后输入动态码）
            </div>
            <div v-else-if="appState.auth.user?.totp_enabled" class="toolbar-row" style="margin-top: 10px">
              <el-input v-model="platform.totp.disablePassword" type="password" show-password placeholder="输入登录密码以关闭" style="width: 260px" />
              <el-button type="danger" plain @click="disableTotp">关闭双因子</el-button>
            </div>
          </div>
          <div class="maint-card">
            <div class="maint-title">登录会话</div>
            <div class="hint">查看当前账号的登录设备与来源 IP，发现异常可远程下线；下线后对应浏览器需重新登录。</div>
            <div class="toolbar-row" style="margin-top: 10px">
              <el-button size="small" :loading="platform.sessions.loading" @click="loadSessions">刷新会话</el-button>
              <el-button size="small" type="danger" plain :loading="platform.sessions.revoking" @click="revokeOthers">下线其他设备</el-button>
            </div>
            <el-table :data="platform.sessions.items" size="small" style="margin-top: 8px" empty-text="暂无会话记录">
              <el-table-column label="登录时间" width="160" prop="created_at" />
              <el-table-column label="来源 IP" width="140">
                <template #default="{ row }">{{ row.ip || '-' }}</template>
              </el-table-column>
              <el-table-column label="客户端" min-width="220" show-overflow-tooltip>
                <template #default="{ row }">{{ row.user_agent || '-' }}</template>
              </el-table-column>
              <el-table-column label="状态" width="110">
                <template #default="{ row }">
                  <el-tag size="small" effect="plain" :type="row.current ? 'success' : row.active ? 'info' : 'warning'">
                    {{ row.current ? '当前会话' : row.active ? '在线' : '已过期' }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column label="操作" width="80">
                <template #default="{ row }">
                  <el-button v-if="!row.current" link size="small" type="danger" @click="revokeSession(row)">下线</el-button>
                </template>
              </el-table-column>
            </el-table>
          </div>
          <div class="maint-card">
            <div class="maint-title">API 令牌（集成 / 只读抓取）</div>
            <div class="hint">令牌只在创建时显示一次，服务端仅保存 SHA-256 摘要；维护人员角色令牌仅可访问只读接口。</div>
            <div class="toolbar-row" style="margin-top: 10px">
              <el-input v-model="platform.tokenForm.name" placeholder="令牌名称，例如 Prometheus 抓取" style="width: 260px" />
              <el-select v-model="platform.tokenForm.role" style="width: 150px">
                <el-option label="维护人员（只读）" value="maintainer" /><el-option label="管理员" value="admin" />
              </el-select>
              <el-input-number v-model="platform.tokenForm.days" :min="1" :max="3650" size="small" style="width: 110px" />
              <span class="muted">有效天数</span>
              <el-button type="primary" plain :loading="platform.tokenForm.saving" @click="createToken">创建令牌</el-button>
            </div>
            <el-alert v-if="platform.newToken" type="success" :closable="false" style="margin-top: 8px" :title="`新令牌已生成（请立即保存）：${platform.newToken}`" />
            <el-table :data="platform.tokens" size="small" style="margin-top: 10px">
              <el-table-column prop="id" label="#" width="60" />
              <el-table-column prop="name" label="名称" min-width="140" />
              <el-table-column prop="role" label="角色" width="100" />
              <el-table-column prop="created_by" label="创建人" width="100" />
              <el-table-column prop="created_at" label="创建时间" width="160" />
              <el-table-column prop="expires_at" label="过期时间" width="160" />
              <el-table-column label="操作" width="80">
                <template #default="{ row }"><el-button link type="danger" size="small" @click="revokeToken(row)">吊销</el-button></template>
              </el-table-column>
            </el-table>
          </div>
        </div>
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh } from '@element-plus/icons-vue'
import { del, get, post, put } from '../api'
import { appState, refreshOverview } from '../store'

const tab = ref('general')
const networks = computed(() => appState.networks || [])
const callbackUrl = computed(() => `${window.location.origin}/wecom/callback`)

const general = reactive({ snapshot_root: '', auto_enable_lldp: false, collect_max_workers: 16, saving: false })
const llm = reactive({ api_base: '', api_key: '', model: '', system_prompt: '', saving: false, testing: false, testResult: null })
const templates = ref([])
const wecom = reactive({
  enabled: false, company_id: '', app_id: '', app_secret: '', callback_token: '', callback_aes_key: '',
  touser: '@all', network: '', saving: false, testing: false, sendingTopo: false, result: null,
})
const sms = reactive({
  enabled: false, api_url: '', method: 'GET', headers: '', body_template: '',
  saving: false, testing: false, testPhone: '', result: null,
})
const remote = reactive({
  enabled: false, host: '', ssh_port: 22, username: '', password: '', private_key_path: '',
  remote_topo_dir: '/root/wecom/topo', saving: false, testing: false, uploading: false, network: '',
  result: null, uploadResult: null,
})
const maint = reactive({
  clearNetwork: '', resetNetworks: true, resetDevices: true, resetCredentials: false,
  legacyDir: '', importing: false,
})
const platform = reactive({
  webhook: { enabled: false, url: '', events: ['alert'], saving: false, testing: false, testResult: '' },
  retention: {
    enabled: false, retention_snapshot_days: 90, retention_log_days: 180, retention_session_days: 180,
    retention_audit_days: 365, retention_metric_days: 30, retention_backup_days: 30,
    saving: false, previewing: false, cleaning: false, previewText: '',
  },
  totp: { secret: '', code: '', disablePassword: '' },
  sessions: { items: [], loading: false, revoking: false },
  tokenForm: { name: '', role: 'maintainer', days: 90, saving: false },
  tokens: [],
  newToken: '',
})

const webhookEventOptions = [
  { value: 'alert', label: '告警事件' },
  { value: 'device', label: '设备变更' },
  { value: 'ip', label: 'IP 分配/回收' },
  { value: 'ticket', label: '工单流转' },
  { value: 'report', label: '巡检报告' },
]

async function loadSessions() {
  platform.sessions.loading = true
  try {
    const res = await get('/api/auth/sessions')
    platform.sessions.items = res.items || []
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    platform.sessions.loading = false
  }
}
async function revokeSession(row) {
  try {
    await del(`/api/auth/sessions/${row.sid}`)
    ElMessage.success('已下线该会话')
    await loadSessions()
  } catch (e) {
    ElMessage.error(e.message)
  }
}
async function revokeOthers() {
  platform.sessions.revoking = true
  try {
    const res = await del('/api/auth/sessions')
    ElMessage.success(`已下线 ${res.revoked || 0} 个其他会话`)
    await loadSessions()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    platform.sessions.revoking = false
  }
}

async function loadPlatform() {
  try {
    const [wh, ret, tok] = await Promise.all([
      get('/api/observability/webhook'),
      get('/api/system/retention'),
      get('/api/auth/tokens').catch(() => ({ items: [] })),
    ])
    platform.webhook.enabled = !!wh.enabled
    platform.webhook.url = wh.url || ''
    platform.webhook.events = Array.isArray(wh.events) && wh.events.length ? wh.events : ['alert']
    Object.assign(platform.retention, ret || {})
    platform.tokens = tok.items || []
  } catch (e) {
    ElMessage.error(e.message)
  }
}
async function saveWebhook() {
  platform.webhook.saving = true
  try {
    const res = await put('/api/observability/webhook', {
      enabled: platform.webhook.enabled,
      url: platform.webhook.url,
      events: platform.webhook.events,
    })
    platform.webhook.enabled = !!res.enabled
    platform.webhook.url = res.url || ''
    platform.webhook.events = Array.isArray(res.events) && res.events.length ? res.events : ['alert']
    ElMessage.success('Webhook 设置已保存')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    platform.webhook.saving = false
  }
}
async function testWebhook() {
  platform.webhook.testing = true
  platform.webhook.testResult = ''
  try {
    const res = await post('/api/observability/webhook/test', { url: platform.webhook.url })
    platform.webhook.testResult = res.ok ? `测试成功：${res.message}` : `测试失败：${res.message}`
  } catch (e) {
    platform.webhook.testResult = `测试失败：${e.message}`
  } finally {
    platform.webhook.testing = false
  }
}
async function saveRetention() {
  platform.retention.saving = true
  try {
    const payload = { ...platform.retention }
    delete payload.saving; delete payload.previewing; delete payload.cleaning; delete payload.previewText
    const res = await put('/api/system/retention', payload)
    Object.assign(platform.retention, res || {})
    ElMessage.success('保留策略已保存')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    platform.retention.saving = false
  }
}
function formatRetentionPreview(res) {
  const tables = Object.entries(res.tables || {}).filter(([, v]) => v > 0).map(([k, v]) => `${k}:${v}`).join('，')
  return `待清理：快照目录 ${res.snapshots || 0} 个，备份文件 ${res.backups || 0} 个${tables ? '，数据表 ' + tables : ''}`
}
async function previewRetention() {
  platform.retention.previewing = true
  try {
    platform.retention.previewText = formatRetentionPreview(await post('/api/system/retention/preview', {}))
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    platform.retention.previewing = false
  }
}
async function cleanRetention() {
  try {
    await ElMessageBox.confirm('将按当前已保存的保留策略删除过期快照、日志、会话与备份文件，确定继续吗？', '清理确认', { type: 'warning' })
  } catch {
    return
  }
  platform.retention.cleaning = true
  try {
    const res = await post('/api/system/retention/clean', {})
    platform.retention.previewText = `清理完成：${formatRetentionPreview(res)}`
    ElMessage.success('清理完成')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    platform.retention.cleaning = false
  }
}
async function startTotp() {
  try {
    const res = await post('/api/auth/totp/setup', {})
    platform.totp.secret = res.secret || ''
    ElMessage.success('已生成密钥，请添加到验证器后输入动态码验证')
  } catch (e) {
    ElMessage.error(e.message)
  }
}
async function enableTotp() {
  try {
    await post('/api/auth/totp/enable', { code: platform.totp.code })
    if (appState.auth.user) appState.auth.user.totp_enabled = true
    platform.totp.secret = ''
    platform.totp.code = ''
    ElMessage.success('双因子认证已启用')
  } catch (e) {
    ElMessage.error(e.message)
  }
}
async function disableTotp() {
  try {
    await post('/api/auth/totp/disable', { password: platform.totp.disablePassword })
    if (appState.auth.user) appState.auth.user.totp_enabled = false
    platform.totp.disablePassword = ''
    ElMessage.success('已关闭双因子认证')
  } catch (e) {
    ElMessage.error(e.message)
  }
}
async function createToken() {
  if (!platform.tokenForm.name.trim()) return ElMessage.warning('请输入令牌名称')
  platform.tokenForm.saving = true
  try {
    const res = await post('/api/auth/tokens', {
      name: platform.tokenForm.name.trim(), role: platform.tokenForm.role, days: platform.tokenForm.days,
    })
    platform.newToken = res.token || ''
    platform.tokenForm.name = ''
    ElMessage.success('令牌已创建，请立即复制保存')
    const tok = await get('/api/auth/tokens')
    platform.tokens = tok.items || []
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    platform.tokenForm.saving = false
  }
}
async function revokeToken(row) {
  try {
    await ElMessageBox.confirm(`确定吊销令牌「${row.name}」吗？`, '吊销确认', { type: 'warning' })
    await del(`/api/auth/tokens/${row.id}`)
    ElMessage.success('令牌已吊销')
    const tok = await get('/api/auth/tokens')
    platform.tokens = tok.items || []
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error(e?.message || String(e))
  }
}

function applyTemplate(t) {
  llm.api_base = t.api_base
  llm.model = t.model
}

async function loadAll() {
  try {
    const [s, w, r, t, sm] = await Promise.all([
      get('/api/settings'),
      get('/api/settings/wecom'),
      get('/api/settings/remote'),
      get('/api/settings/llm/templates'),
      get('/api/settings/sms'),
    ])
    general.snapshot_root = s.snapshot_root
    general.auto_enable_lldp = !!s.auto_enable_lldp
    general.collect_max_workers = Number(s.collect_max_workers) > 0 ? Number(s.collect_max_workers) : 16
    Object.assign(llm, s.llm_config || {})
    Object.assign(wecom, w)
    Object.assign(remote, r)
    Object.assign(sms, sm)
    templates.value = t.templates || []
    if (!llm.system_prompt) llm.system_prompt = t.default_system_prompt
    if (!wecom.network) wecom.network = appState.currentNetwork || appState.networks[0]?.network || ''
    if (!remote.network) remote.network = appState.currentNetwork || appState.networks[0]?.network || ''
    loadPlatform()
    loadSessions()
  } catch (e) {
    ElMessage.error(e.message)
  }
}

async function saveGeneral() {
  general.saving = true
  try {
    await put('/api/settings', {
      snapshot_root: general.snapshot_root,
      auto_enable_lldp: general.auto_enable_lldp,
      collect_max_workers: general.collect_max_workers,
    })
    ElMessage.success('已保存')
    refreshOverview().catch(() => {})
    loadAll()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    general.saving = false
  }
}

async function saveLlm() {
  llm.saving = true
  try {
    await put('/api/settings', {
      llm_config: { api_base: llm.api_base, api_key: llm.api_key, model: llm.model, system_prompt: llm.system_prompt },
    })
    ElMessage.success('已保存')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    llm.saving = false
  }
}

async function testLlm() {
  llm.testing = true
  llm.testResult = null
  try {
    llm.testResult = await post('/api/settings/llm/test', {
      api_base: llm.api_base, api_key: llm.api_key, model: llm.model,
    })
  } catch (e) {
    llm.testResult = { ok: false, message: e.message }
  } finally {
    llm.testing = false
  }
}

async function saveWecom() {
  wecom.saving = true
  try {
    await put('/api/settings/wecom', wecom)
    ElMessage.success('已保存')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    wecom.saving = false
  }
}

async function testWecom() {
  wecom.testing = true
  wecom.result = null
  try {
    wecom.result = await post('/api/settings/wecom/test', { touser: wecom.touser || '@all' })
  } catch (e) {
    wecom.result = { ok: false, message: e.message }
  } finally {
    wecom.testing = false
  }
}

async function sendWecomTopo() {
  if (!wecom.network) {
    ElMessage.warning('请选择网络')
    return
  }
  wecom.sendingTopo = true
  wecom.result = null
  try {
    wecom.result = await post('/api/settings/wecom/send-topo', { network: wecom.network, touser: wecom.touser || '@all' })
  } catch (e) {
    wecom.result = { ok: false, message: e.message }
  } finally {
    wecom.sendingTopo = false
  }
}

async function saveSms() {
  sms.saving = true
  try {
    await put('/api/settings/sms', {
      enabled: sms.enabled, api_url: sms.api_url, method: sms.method,
      headers: sms.headers, body_template: sms.body_template,
    })
    ElMessage.success('短信网关配置已保存')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    sms.saving = false
  }
}

async function testSms() {
  if (!sms.testPhone.trim()) {
    ElMessage.warning('请填写测试手机号')
    return
  }
  sms.testing = true
  sms.result = null
  try {
    await put('/api/settings/sms', {
      enabled: sms.enabled, api_url: sms.api_url, method: sms.method,
      headers: sms.headers, body_template: sms.body_template,
    })
    sms.result = await post('/api/settings/sms/test', { phone: sms.testPhone.trim() })
  } catch (e) {
    sms.result = { ok: false, message: e.message }
  } finally {
    sms.testing = false
  }
}

async function saveRemote() {
  remote.saving = true
  try {
    await put('/api/settings/remote', remote)
    ElMessage.success('已保存')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    remote.saving = false
  }
}

async function testRemote() {
  remote.testing = true
  remote.result = null
  try {
    remote.result = await post('/api/settings/remote/test', remote)
  } catch (e) {
    remote.result = { ok: false, message: e.message }
  } finally {
    remote.testing = false
  }
}

async function uploadRemote() {
  if (!remote.network) {
    ElMessage.warning('请选择网络')
    return
  }
  remote.uploading = true
  remote.uploadResult = null
  try {
    await put('/api/settings/remote', remote)
    const res = await post('/api/settings/remote/upload', { network: remote.network })
    remote.uploadResult = res.results || []
    if (!remote.uploadResult.length) ElMessage.info('没有找到该网络可上传的拓扑文件')
    else if (remote.uploadResult.every((r) => r.ok)) ElMessage.success('上传完成')
    else ElMessage.warning('部分文件上传失败')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    remote.uploading = false
  }
}

async function clearParsed() {
  try {
    const scope = maint.clearNetwork ? `网络「${maint.clearNetwork}」` : '全部网络'
    await ElMessageBox.confirm(`确定清除 ${scope} 的已解析数据吗？原始快照文件不会被删除。`, '清除确认', { type: 'warning' })
    await post('/api/maintenance/clear-parsed', { network: maint.clearNetwork || undefined })
    ElMessage.success('已清除')
    refreshOverview().catch(() => {})
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error(e.message || String(e))
  }
}

async function resetConfig() {
  if (!maint.resetNetworks && !maint.resetDevices && !maint.resetCredentials) {
    ElMessage.warning('请至少选择一项')
    return
  }
  try {
    await ElMessageBox.confirm('此操作将清空所选配置数据，且不可恢复。确定继续吗？', '重置确认', { type: 'error', confirmButtonText: '确定重置' })
    await post('/api/maintenance/reset-config', {
      networks: maint.resetNetworks, devices: maint.resetDevices, credentials: maint.resetCredentials,
    })
    ElMessage.success('已重置')
    refreshOverview().catch(() => {})
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error(e.message || String(e))
  }
}

async function importLegacy() {
  if (!maint.legacyDir.trim()) {
    ElMessage.warning('请输入旧版 TopoNet 目录')
    return
  }
  maint.importing = true
  try {
    const res = await post('/api/maintenance/import-legacy', { base_dir: maint.legacyDir.trim() })
    const s = res.stats || {}
    ElMessage.success(`导入完成：凭证 ${s.credentials}，网络 ${s.networks}，设备 ${s.devices}`)
    refreshOverview().catch(() => {})
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    maint.importing = false
  }
}

function copyText(text) {
  navigator.clipboard?.writeText(text).then(() => ElMessage.success('已复制')).catch(() => {})
}

onMounted(loadAll)
</script>

<style scoped>
.hint {
  font-size: 12px;
  color: #6b7280;
  line-height: 1.6;
  margin-top: 4px;
}
.cfg-dot {
  display: inline-block;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #cbd5e1;
  margin-left: 3px;
  vertical-align: 2px;
}
.cfg-dot.on {
  background: #22c55e;
}
.template-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.maint-card {
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  padding: 14px 16px;
  margin-bottom: 14px;
}
.maint-title {
  font-size: 14px;
  font-weight: 600;
  color: #374151;
}
.upload-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  width: 100%;
}
</style>
