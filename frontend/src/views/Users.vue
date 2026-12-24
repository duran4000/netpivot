<template>
  <div class="page">
    <div class="page-header">
      <div>
        <h2 class="page-title">用户管理</h2>
        <div class="page-subtitle">管理员：全部权限（内置 admin + 最多 1 名额外管理员）｜维护人员：只读查看与排障查询｜网络申请人员：提交 IP/MAC 申请</div>
      </div>
      <div class="toolbar-row">
        <el-button :icon="QuestionFilled" @click="roleGuideVisible = true">权限说明</el-button>
        <el-button :icon="Refresh" @click="loadAll">刷新</el-button>
        <el-button type="primary" :icon="Plus" @click="openUserDialog()">新增用户</el-button>
      </div>
    </div>

    <el-tabs v-model="tab" class="card card-pad">
      <!-- 用户列表 -->
      <el-tab-pane name="users">
        <template #label>
          <span>用户列表</span>
        </template>
        <div class="toolbar-row" style="margin-bottom: 10px">
          <recent-search-input v-model="userKeyword" history-key="users.keyword" placeholder="搜索用户名 / 姓名 / 电话 / 单位" clearable size="small" style="width: 240px">
            <template #prefix><el-icon><Search /></el-icon></template>
          </recent-search-input>
          <el-select v-model="userRoleFilter" placeholder="全部角色" clearable size="small" style="width: 130px">
            <el-option label="管理员" value="admin" />
            <el-option label="维护人员" value="maintainer" />
            <el-option label="网络申请人员" value="requester" />
          </el-select>
          <span class="muted">共 {{ filteredUsers.length }} / {{ users.length }} 个账号</span>
        </div>
        <el-table :data="filteredUsers" size="small" v-loading="loading">
          <el-table-column prop="id" label="ID" width="56" />
          <el-table-column prop="username" label="用户名" min-width="130">
            <template #default="{ row }">
              {{ row.username }}
              <el-tag v-if="row.id === currentUserId" size="small" type="info" style="margin-left: 4px">当前</el-tag>
              <el-tag v-if="row.username === 'admin'" size="small" type="warning" style="margin-left: 4px">内置</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="姓名" width="100">
            <template #default="{ row }">{{ row.name || '-' }}</template>
          </el-table-column>
          <el-table-column label="角色" width="110">
            <template #default="{ row }">
              <el-tag size="small" :type="roleType(row.role)">{{ roleLabel(row.role) }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="电话 / 单位" min-width="160" show-overflow-tooltip>
            <template #default="{ row }">{{ [row.phone, row.org].filter(Boolean).join(' / ') || '-' }}</template>
          </el-table-column>
          <el-table-column label="启用" width="80">
            <template #default="{ row }">
              <el-switch :model-value="row.enabled" :loading="row._toggling" :disabled="row.username === 'admin'"
                         @change="(val) => toggleEnabled(row, val)" />
            </template>
          </el-table-column>
          <el-table-column prop="created_at" label="创建时间" width="160" />
          <el-table-column label="最近登录" width="160">
            <template #default="{ row }">{{ row.last_login || '-' }}</template>
          </el-table-column>
          <el-table-column label="操作" width="130" fixed="right">
            <template #default="{ row }">
              <el-button link size="small" type="primary" @click="openUserDialog(row)">编辑</el-button>
              <el-button link size="small" type="danger" :disabled="row.username === 'admin' || row.id === currentUserId"
                         @click="removeUser(row)">删除</el-button>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>

      <!-- 注册审批 -->
      <el-tab-pane name="registrations">
        <template #label>
          <span>注册审批</span>
          <el-badge v-if="pendingCount" :value="pendingCount" class="tab-badge" />
        </template>
        <div class="req-toolbar">
          <el-radio-group v-model="regFilter" size="small" @change="loadRegistrations">
            <el-radio-button value="">全部</el-radio-button>
            <el-radio-button value="pending">待审批</el-radio-button>
            <el-radio-button value="approved">已通过</el-radio-button>
            <el-radio-button value="rejected">已驳回</el-radio-button>
          </el-radio-group>
        </div>
        <el-table :data="regRequests" size="small" v-loading="regLoading">
          <el-table-column prop="id" label="ID" width="50" />
          <el-table-column prop="username" label="申请用户名" min-width="112" />
          <el-table-column label="申请人" min-width="170">
            <template #default="{ row }">
              <div>{{ row.name }}</div>
              <div class="muted">{{ row.phone }} · {{ row.org }}</div>
            </template>
          </el-table-column>
          <el-table-column label="申请角色" width="108">
            <template #default="{ row }">
              <el-tag size="small" :type="roleType(row.role)">{{ roleLabel(row.role) }}</el-tag>
              <div v-if="row.wecom_account" class="muted" style="margin-top: 2px">企微：{{ row.wecom_account }}</div>
            </template>
          </el-table-column>
          <el-table-column prop="created_at" label="申请时间" width="150" />
          <el-table-column label="状态" width="80">
            <template #default="{ row }">
              <el-tag size="small" :type="regStatusType(row.status)">{{ regStatusLabel(row.status) }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="审批 / 下发" min-width="170" show-overflow-tooltip>
            <template #default="{ row }">
              <span v-if="row.status === 'approved'">
                {{ row.reviewed_by }} · {{ row.delivery_status === 'success' ? `${deliveryLabel(row.delivery_channel)}已发送` : '未发送' }}
              </span>
              <span v-else-if="row.status === 'rejected'">驳回：{{ row.review_note || '-' }}</span>
              <span v-else class="muted">等待审批</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="140" fixed="right">
            <template #default="{ row }">
              <template v-if="row.status === 'pending'">
                <el-button link size="small" type="success" @click="openApprove(row)">通过</el-button>
                <el-button link size="small" type="danger" @click="openReject(row)">驳回</el-button>
                <el-button link size="small" @click="showDetail(row)">详情</el-button>
              </template>
              <el-button v-else link size="small" @click="showDetail(row)">详情</el-button>
            </template>
          </el-table-column>
        </el-table>
        <el-empty v-if="!regRequests.length" description="暂无注册申请" :image-size="64" />
      </el-tab-pane>
    </el-tabs>

    <!-- 用户新增/编辑 -->
    <el-dialog v-model="userDialog.visible" :title="userDialog.form.id ? '编辑用户' : '新增用户'" width="520px">
      <el-form label-width="96px">
        <el-form-item label="用户名">
          <el-input v-model="userDialog.form.username" :disabled="!!userDialog.form.id" placeholder="2-32 位字母/数字/_ . -" />
        </el-form-item>
        <el-form-item label="姓名">
          <el-input v-model="userDialog.form.name" placeholder="真实姓名" />
        </el-form-item>
        <el-form-item label="手机号">
          <el-input v-model="userDialog.form.phone" placeholder="用于短信下发初始密码" />
        </el-form-item>
        <el-form-item label="单位">
          <el-input v-model="userDialog.form.org" placeholder="所在单位 / 部门" />
        </el-form-item>
        <el-form-item label="企业微信">
          <el-input v-model="userDialog.form.wecom_account" placeholder="企业微信账号（可选）" />
        </el-form-item>
        <el-form-item label="角色">
          <el-select v-model="userDialog.form.role" style="width: 100%" :disabled="userDialog.form.username === 'admin'">
            <el-option label="维护人员（只读查看与排障查询）" value="maintainer" />
            <el-option label="网络申请人员（申请 IP / 绑定解绑）" value="requester" />
            <el-option label="管理员（全部权限，最多 1 名额外管理员）" value="admin" />
          </el-select>
        </el-form-item>
        <el-form-item :label="userDialog.form.id ? '重置密码' : '初始密码'">
          <el-input v-model="userDialog.form.password" type="password" show-password
                    :placeholder="userDialog.form.id ? '留空表示不修改密码' : '留空则自动生成随机密码'" />
        </el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="userDialog.form.enabled" :disabled="userDialog.form.username === 'admin'" />
        </el-form-item>
      </el-form>
      <el-alert type="info" :closable="false" show-icon
        title="密码需至少 8 位，包含大写字母、小写字母、数字、特殊符号中的至少 3 类，不能包含用户名。留空由系统自动生成合规随机密码。" />
      <template #footer>
        <el-button @click="userDialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="userDialog.saving" @click="saveUser">保存</el-button>
      </template>
    </el-dialog>

    <!-- 随机密码展示 -->
    <el-dialog v-model="credDialog.visible" title="账号创建成功" width="460px">
      <el-alert type="success" :closable="false" show-icon title="用户已创建，请妥善保管初始密码（仅本次展示）" style="margin-bottom: 12px" />
      <el-descriptions :column="1" border size="small">
        <el-descriptions-item label="用户名">{{ credDialog.username }}</el-descriptions-item>
        <el-descriptions-item label="初始密码">
          <span class="mono" style="font-weight: 600">{{ credDialog.password }}</span>
          <el-button link size="small" type="primary" style="margin-left: 8px" @click="copyText(credDialog.password)">复制</el-button>
        </el-descriptions-item>
      </el-descriptions>
      <div class="hint" style="margin-top: 10px">用户首次登录后可在左下角用户菜单中修改密码。</div>
      <template #footer>
        <el-button type="primary" @click="credDialog.visible = false">知道了</el-button>
      </template>
    </el-dialog>

    <!-- 审批通过 -->
    <el-dialog v-model="approveDialog.visible" title="审批通过注册申请" width="520px">
      <el-descriptions :column="1" border size="small" style="margin-bottom: 12px">
        <el-descriptions-item label="申请人">{{ approveDialog.row?.name }}（{{ approveDialog.row?.username }}）</el-descriptions-item>
        <el-descriptions-item label="电话">{{ approveDialog.row?.phone }}</el-descriptions-item>
        <el-descriptions-item label="单位">{{ approveDialog.row?.org }}</el-descriptions-item>
        <el-descriptions-item label="申请角色">{{ roleLabel(approveDialog.row?.role) }}</el-descriptions-item>
      </el-descriptions>
      <el-form label-width="110px">
        <el-form-item label="密码下发方式">
          <el-radio-group v-model="approveDialog.channel">
            <el-radio value="auto">自动（优先企业微信，其次短信）</el-radio>
            <el-radio value="sms">短信</el-radio>
            <el-radio value="wecom">企业微信</el-radio>
          </el-radio-group>
        </el-form-item>
      </el-form>
      <el-alert type="info" :closable="false" show-icon
        title="审批通过后将自动创建账号并生成合规随机密码；短信网关与企业微信配置可在「系统设置」中维护。若发送失败，本页会显示随机密码供管理员手动告知。" />
      <template #footer>
        <el-button @click="approveDialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="approveDialog.saving" @click="doApprove">通过并创建账号</el-button>
      </template>
    </el-dialog>

    <!-- 审批结果 -->
    <el-dialog v-model="resultDialog.visible" title="审批完成" width="520px">
      <el-alert :type="resultDialog.deliveryOk ? 'success' : 'warning'" :closable="false" show-icon
        :title="resultDialog.deliveryOk ? `初始密码已通过${deliveryLabel(resultDialog.deliveryChannel)}发送` : '账号已创建，但自动下发失败，请手动告知申请人密码'"
        :description="resultDialog.deliveryMessage" style="margin-bottom: 12px" />
      <el-descriptions :column="1" border size="small">
        <el-descriptions-item label="用户名">{{ resultDialog.username }}</el-descriptions-item>
        <el-descriptions-item label="初始密码">
          <span class="mono" style="font-weight: 600">{{ resultDialog.password }}</span>
          <el-button link size="small" type="primary" style="margin-left: 8px" @click="copyText(resultDialog.password)">复制</el-button>
        </el-descriptions-item>
      </el-descriptions>
      <template #footer>
        <el-button type="primary" @click="resultDialog.visible = false">知道了</el-button>
      </template>
    </el-dialog>

    <!-- 驳回 -->
    <el-dialog v-model="rejectDialog.visible" title="驳回注册申请" width="460px">
      <el-form label-width="80px">
        <el-form-item label="驳回原因">
          <el-input v-model="rejectDialog.note" type="textarea" :rows="3" placeholder="请填写驳回原因（可选）" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="rejectDialog.visible = false">取消</el-button>
        <el-button type="danger" :loading="rejectDialog.saving" @click="doReject">确认驳回</el-button>
      </template>
    </el-dialog>

    <!-- 权限说明 -->
    <el-dialog v-model="roleGuideVisible" title="角色与权限说明" width="720px">
      <el-table :data="roleGuideRows" size="small" border>
        <el-table-column prop="role" label="角色" width="110" />
        <el-table-column prop="desc" label="定位" width="170" />
        <el-table-column label="权限范围" min-width="300">
          <template #default="{ row }">
            <ul class="role-perms">
              <li v-for="p in row.perms" :key="p">{{ p }}</li>
            </ul>
          </template>
        </el-table-column>
      </el-table>
      <el-alert type="info" :closable="false" show-icon style="margin-top: 12px"
        title="内置 admin 固定为管理员；除内置 admin 外，系统最多只允许 1 名额外管理员。新用户需通过登录页提交注册申请，由管理员在这里审批后自动创建账号并随机生成密码。" />
    </el-dialog>

    <!-- 申请详情 -->
    <el-dialog v-model="detailDialog.visible" title="注册申请详情" width="560px">
      <el-descriptions :column="1" border size="small">
        <el-descriptions-item label="用户名">{{ detailDialog.row?.username }}</el-descriptions-item>
        <el-descriptions-item label="姓名">{{ detailDialog.row?.name }}</el-descriptions-item>
        <el-descriptions-item label="电话">{{ detailDialog.row?.phone }}</el-descriptions-item>
        <el-descriptions-item label="单位">{{ detailDialog.row?.org }}</el-descriptions-item>
        <el-descriptions-item label="申请角色">{{ roleLabel(detailDialog.row?.role) }}</el-descriptions-item>
        <el-descriptions-item label="企业微信">{{ detailDialog.row?.wecom_account || '-' }}</el-descriptions-item>
        <el-descriptions-item label="申请说明">{{ detailDialog.row?.reason || '-' }}</el-descriptions-item>
        <el-descriptions-item label="状态">{{ regStatusLabel(detailDialog.row?.status) }}</el-descriptions-item>
        <el-descriptions-item label="审批人">{{ detailDialog.row?.reviewed_by || '-' }}</el-descriptions-item>
        <el-descriptions-item label="审批时间">{{ detailDialog.row?.reviewed_at || '-' }}</el-descriptions-item>
        <el-descriptions-item label="下发结果">{{ detailDialog.row?.delivery_detail || detailDialog.row?.review_note || '-' }}</el-descriptions-item>
      </el-descriptions>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh, Plus, QuestionFilled, Search } from '@element-plus/icons-vue'
import { get, post, put, del, qs } from '../api'
import { appState, refreshOverview } from '../store'

const route = useRoute()
const roleGuideVisible = ref(false)
const userKeyword = ref('')
const userRoleFilter = ref('')
const roleGuideRows = [
  { role: '管理员', desc: '系统管理与审批', perms: ['全部功能权限；数据/配置管理、采集与快照解析', '系统设置（大模型、企业微信、短信网关、远程服务器）', '用户管理、注册审批、网络申请审批', '内置 admin 外最多 1 名管理员'] },
  { role: '维护人员', desc: '查看与排障', perms: ['总览、网络拓扑（含导出）、快照查看、资产盘点', '终端追踪、网络分析（路径/VLAN/STP/拓扑体检）', '只读权限：不能修改配置、执行采集解析、查看凭证与设置'] },
  { role: '网络申请人员', desc: '网络使用申请', perms: ['提交分配空闲 IP 申请（支持空闲 IP 推荐）', '提交绑定 / 解绑 IP-MAC 申请', '仅可查看本人申请记录，由管理员审批'] },
]

const ROLE_NAMES = { admin: '管理员', maintainer: '维护人员', requester: '网络申请人员' }
const REG_STATUS = { pending: '待审批', approved: '已通过', rejected: '已驳回' }

const tab = ref('users')
const loading = ref(false)
const regLoading = ref(false)
const users = ref([])
const regRequests = ref([])
const regFilter = ref('')
const pendingCount = ref(0)
const currentUserId = computed(() => appState.auth.user?.id)
const filteredUsers = computed(() => {
  const k = userKeyword.value.trim().toLowerCase()
  return users.value.filter((u) => {
    if (userRoleFilter.value && u.role !== userRoleFilter.value) return false
    if (!k) return true
    return [u.username, u.name, u.phone, u.org].some((v) => String(v || '').toLowerCase().includes(k))
  })
})

const userDialog = reactive({ visible: false, saving: false, form: {} })
const credDialog = reactive({ visible: false, username: '', password: '' })
const approveDialog = reactive({ visible: false, saving: false, row: null, channel: 'auto' })
const resultDialog = reactive({ visible: false, username: '', password: '', deliveryOk: false, deliveryChannel: '', deliveryMessage: '' })
const rejectDialog = reactive({ visible: false, saving: false, row: null, note: '' })
const detailDialog = reactive({ visible: false, row: null })

function roleLabel(r) {
  return ROLE_NAMES[r] || r || '-'
}
function roleType(r) {
  return r === 'admin' ? 'danger' : r === 'requester' ? 'warning' : 'primary'
}
function regStatusLabel(s) {
  return REG_STATUS[s] || s
}
function regStatusType(s) {
  return s === 'approved' ? 'success' : s === 'rejected' ? 'danger' : 'warning'
}
function deliveryLabel(ch) {
  return { sms: '短信', wecom: '企业微信' }[ch] || '未发送'
}
function copyText(text) {
  navigator.clipboard?.writeText(text).then(() => ElMessage.success('已复制')).catch(() => {})
}

async function loadAll() {
  loading.value = true
  try {
    users.value = (await get('/api/auth/users')).map((u) => ({ ...u, _toggling: false }))
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
  loadRegistrations()
  refreshOverview().catch(() => {})
}

async function loadRegistrations() {
  regLoading.value = true
  try {
    const list = await get(`/api/auth/registration-requests${qs({ status: regFilter.value || undefined })}`)
    regRequests.value = list
    if (!regFilter.value) {
      pendingCount.value = list.filter((x) => x.status === 'pending').length
    } else {
      const allPending = await get('/api/auth/registration-requests?status=pending')
      pendingCount.value = allPending.length
    }
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    regLoading.value = false
  }
}

function openUserDialog(row) {
  if (row) {
    userDialog.form = {
      id: row.id, username: row.username, name: row.name || '', phone: row.phone || '',
      org: row.org || '', wecom_account: row.wecom_account || '', role: row.role,
      password: '', enabled: row.enabled,
    }
  } else {
    userDialog.form = {
      username: '', name: '', phone: '', org: '', wecom_account: '', role: 'maintainer',
      password: '', enabled: true,
    }
  }
  userDialog.visible = true
}

async function saveUser() {
  const f = userDialog.form
  if (!f.id && (!f.username || !f.username.trim())) {
    ElMessage.warning('请输入用户名')
    return
  }
  if (f.password && f.password.length > 0 && f.password.length < 8) {
    ElMessage.warning('密码长度至少 8 位（留空则自动生成随机密码）')
    return
  }
  userDialog.saving = true
  try {
    if (f.id) {
      const payload = {
        name: f.name, phone: f.phone, org: f.org, wecom_account: f.wecom_account,
      }
      if (f.username !== 'admin') {
        payload.role = f.role
        payload.enabled = f.enabled
      }
      if (f.password) payload.password = f.password
      await put(`/api/auth/users/${f.id}`, payload)
      ElMessage.success('已保存')
    } else {
      const res = await post('/api/auth/users', {
        username: f.username.trim(), name: f.name, phone: f.phone, org: f.org,
        wecom_account: f.wecom_account, role: f.role, enabled: f.enabled,
        password: f.password || undefined,
      })
      ElMessage.success('用户已创建')
      if (res.generated_password) {
        credDialog.username = res.user.username
        credDialog.password = res.generated_password
        credDialog.visible = true
      }
    }
    userDialog.visible = false
    loadAll()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    userDialog.saving = false
  }
}

async function toggleEnabled(row, val) {
  row._toggling = true
  try {
    await put(`/api/auth/users/${row.id}`, { enabled: val })
    row.enabled = val
    ElMessage.success(val ? '已启用' : '已禁用')
  } catch (e) {
    ElMessage.error(e.message)
    loadAll()
  } finally {
    row._toggling = false
  }
}

async function removeUser(row) {
  try {
    await ElMessageBox.confirm(`确定删除用户「${row.username}」吗？`, '删除确认', { type: 'warning' })
    await del(`/api/auth/users/${row.id}`)
    ElMessage.success('已删除')
    loadAll()
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') ElMessage.error(e.message || String(e))
  }
}

function openApprove(row) {
  approveDialog.row = row
  approveDialog.channel = 'auto'
  approveDialog.visible = true
}

async function doApprove() {
  approveDialog.saving = true
  try {
    const res = await post(`/api/auth/registration-requests/${approveDialog.row.id}/approve`, {
      channel: approveDialog.channel, origin: window.location.origin,
    })
    approveDialog.visible = false
    resultDialog.username = res.user.username
    resultDialog.password = res.password
    resultDialog.deliveryOk = !!(res.delivery && res.delivery.ok)
    resultDialog.deliveryChannel = (res.delivery && res.delivery.channel) || ''
    resultDialog.deliveryMessage = (res.delivery && res.delivery.message) || ''
    resultDialog.visible = true
    loadAll()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    approveDialog.saving = false
  }
}

function openReject(row) {
  rejectDialog.row = row
  rejectDialog.note = ''
  rejectDialog.visible = true
}

async function doReject() {
  rejectDialog.saving = true
  try {
    await post(`/api/auth/registration-requests/${rejectDialog.row.id}/reject`, { note: rejectDialog.note })
    ElMessage.success('已驳回')
    rejectDialog.visible = false
    loadAll()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    rejectDialog.saving = false
  }
}

function showDetail(row) {
  detailDialog.row = row
  detailDialog.visible = true
}

onMounted(() => {
  if (route.query.tab === 'registrations') tab.value = 'registrations'
  loadAll()
})
</script>

<style scoped>
.req-toolbar {
  margin-bottom: 10px;
}
.role-perms {
  margin: 0;
  padding-left: 16px;
  line-height: 1.7;
  color: #4b5563;
}
.tab-badge {
  margin-left: 6px;
  vertical-align: middle;
}
.hint {
  font-size: 12px;
  color: #6b7280;
  line-height: 1.6;
}
</style>
