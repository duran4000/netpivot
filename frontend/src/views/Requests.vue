<template>
  <div class="page">
    <div class="page-header">
      <div>
        <h2 class="page-title">网络申请</h2>
        <div class="page-subtitle">
          {{ isAdmin ? '集中审批网络使用申请：分配空闲 IP、绑定 / 解绑 IP-MAC；也可代提交申请' : '申请分配空闲 IP、绑定或解绑 IP-MAC，提交后由管理员审批，结果在本页查看' }}
        </div>
      </div>
      <el-button :icon="Refresh" @click="loadAll">刷新</el-button>
    </div>

    <load-error :message="loadError" @retry="loadAll" />

    <div v-if="!isAdmin" class="flow-strip card">
      <span class="flow-step"><b>1</b> 填写并提交申请</span>
      <el-icon class="flow-arrow"><ArrowRight /></el-icon>
      <span class="flow-step"><b>2</b> 管理员审批并分配资源</span>
      <el-icon class="flow-arrow"><ArrowRight /></el-icon>
      <span class="flow-step"><b>3</b> 在「我的申请」查看结果与处理意见</span>
    </div>

    <el-tabs v-model="tab" class="card card-pad">
      <!-- 管理员审批 -->
      <el-tab-pane v-if="isAdmin" name="review">
        <template #label>
          申请审批
          <span v-if="pendingReviewCount" class="tab-count warn">{{ pendingReviewCount }}</span>
        </template>
        <div class="toolbar-row" style="margin-bottom: 10px">
          <el-radio-group v-model="reviewFilter" size="small" @change="loadReviewList">
            <el-radio-button value="pending">待审批</el-radio-button>
            <el-radio-button value="">全部</el-radio-button>
            <el-radio-button value="approved">已通过</el-radio-button>
            <el-radio-button value="rejected">已驳回</el-radio-button>
          </el-radio-group>
          <span class="muted">通过后可填写最终分配的 IP 与处理意见</span>
        </div>
        <el-table v-if="allRequests.length" :data="allRequests" size="small" v-loading="reviewLoading">
          <el-table-column prop="id" label="编号" width="58" />
          <el-table-column label="申请人" min-width="150">
            <template #default="{ row }">
              <div>{{ row.requester_name || row.requester_username }}</div>
              <div class="muted">{{ row.requester_phone }} · {{ row.requester_org }}</div>
            </template>
          </el-table-column>
          <el-table-column prop="request_type_label" label="类型" width="136" />
          <el-table-column prop="network_name" label="网络" width="96" />
          <el-table-column label="申请内容" min-width="190">
            <template #default="{ row }">{{ detailText(row) }}</template>
          </el-table-column>
          <el-table-column prop="purpose" label="用途" min-width="130" show-overflow-tooltip />
          <el-table-column label="状态" width="84">
            <template #default="{ row }">
              <el-tag size="small" :type="statusType(row.status)">{{ statusLabel(row.status) }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="created_at" label="提交时间" width="148" />
          <el-table-column label="操作" width="120" fixed="right">
            <template #default="{ row }">
              <template v-if="row.status === 'pending'">
                <el-button link size="small" type="success" @click="openReview(row, 'approve')">通过</el-button>
                <el-button link size="small" type="danger" @click="openReview(row, 'reject')">驳回</el-button>
              </template>
              <template v-else>
                <span class="muted">{{ row.reviewed_by || '-' }}</span>
                <el-button v-if="row.status === 'approved' && row.ip_address" link size="small" type="primary"
                           style="margin-left: 6px" @click="goIpam(row)">IP 台账</el-button>
              </template>
            </template>
          </el-table-column>
        </el-table>
        <el-empty v-else-if="!reviewLoading" description="暂无符合条件的申请" :image-size="64" />
      </el-tab-pane>

      <!-- 提交申请 -->
      <el-tab-pane label="提交申请" name="submit">
        <el-form label-width="100px" style="max-width: 780px">
          <el-form-item label="申请类型">
            <el-radio-group v-model="form.request_type">
              <el-radio-button value="allocate_ip">申请分配空闲 IP</el-radio-button>
              <el-radio-button value="bind_ip_mac">申请绑定 IP-MAC</el-radio-button>
              <el-radio-button value="unbind_ip_mac">申请解绑 IP-MAC</el-radio-button>
            </el-radio-group>
          </el-form-item>
          <el-form-item label="目标网络">
            <el-select v-model="form.network_name" placeholder="选择网络" filterable allow-create default-first-option style="width: 100%">
              <el-option v-for="n in networkOptions" :key="n" :label="n" :value="n" />
            </el-select>
          </el-form-item>

          <template v-if="form.request_type === 'allocate_ip'">
            <el-form-item label="网段与数量">
              <div class="toolbar-row" style="width: 100%">
                <el-input v-model="form.subnet" placeholder="网段，例如 192.168.1.0/24（留空自动取该网络最常见的 /24）" style="flex: 1; min-width: 220px" />
                <el-input-number v-model="form.quantity" :min="1" :max="10" />
                <el-button :loading="freeLoading" @click="queryFreeIps">查询空闲 IP</el-button>
              </div>
            </el-form-item>
            <el-form-item v-if="freeResult" label="空闲推荐">
              <div class="free-box">
                <div class="muted">
                  网段 {{ freeResult.subnet }}：共 {{ freeResult.total_hosts }} 个主机地址，已使用 {{ freeResult.used_count }} 个
                  <span v-if="freeResult.message">（{{ freeResult.message }}）</span>
                </div>
                <div v-if="freeResult.free_ips?.length" class="free-list">
                  <el-tag v-for="ip in freeResult.free_ips" :key="ip" type="success" effect="plain" class="clickable-tag" @click="pickPreferredIp(ip)">
                    {{ ip }}
                  </el-tag>
                  <span class="muted">点击 IP 可填入下方「期望 IP」</span>
                </div>
              </div>
            </el-form-item>
            <el-form-item label="期望 IP">
              <el-input v-model="form.ip_address" placeholder="可选：填写期望分配的 IP 地址，或从下方方块图中点选空闲 IP" clearable />
            </el-form-item>
            <el-form-item v-if="form.network_name" label="可视化选 IP">
              <MiniIpGrid v-model="form.ip_address" :network="form.network_name" />
            </el-form-item>
          </template>

          <template v-if="form.request_type === 'bind_ip_mac'">
            <el-form-item label="IP 与 MAC">
              <div class="pair-row">
                <el-input v-model="form.ip_address" placeholder="IP 地址，例如 192.168.1.100" />
                <el-input v-model="form.mac_address" placeholder="MAC 地址，例如 00e0-fc09-bcf9" />
              </div>
            </el-form-item>
          </template>

          <template v-if="form.request_type === 'unbind_ip_mac'">
            <el-form-item label="IP 与 MAC">
              <div class="pair-col">
                <div class="pair-row">
                  <el-input v-model="form.ip_address" placeholder="要解绑的 IP（IP 与 MAC 至少填一项）" />
                  <el-input v-model="form.mac_address" placeholder="要解绑的 MAC（IP 与 MAC 至少填一项）" />
                </div>
              </div>
            </el-form-item>
          </template>

          <el-form-item label="申请用途">
            <el-input v-model="form.purpose" type="textarea" :rows="3" maxlength="500" show-word-limit
                      placeholder="请说明设备/业务用途、使用期限等，便于管理员审批" />
          </el-form-item>
          <el-form-item>
            <el-button type="primary" :loading="submitting" :icon="Promotion" @click="submitRequest">提交申请</el-button>
            <span class="muted" style="margin-left: 12px">提交后可在「我的申请」中查看审批进度</span>
          </el-form-item>
        </el-form>
      </el-tab-pane>

      <!-- 我的申请 -->
      <el-tab-pane label="我的申请" name="mine">
        <el-table v-if="myRequests.length" :data="myRequests" size="small" v-loading="mineLoading">
          <el-table-column prop="id" label="编号" width="60" />
          <el-table-column prop="request_type_label" label="类型" width="140" />
          <el-table-column prop="network_name" label="网络" width="100" />
          <el-table-column label="申请内容" min-width="190">
            <template #default="{ row }">{{ detailText(row) }}</template>
          </el-table-column>
          <el-table-column prop="purpose" label="用途" min-width="140" show-overflow-tooltip />
          <el-table-column label="状态" width="86">
            <template #default="{ row }">
              <el-tag size="small" :type="statusType(row.status)">{{ statusLabel(row.status) }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="审批信息" min-width="180" show-overflow-tooltip>
            <template #default="{ row }">
              <span v-if="row.status === 'pending'" class="muted">等待管理员审批</span>
              <span v-else>{{ row.review_note || '-' }}<span class="muted">（{{ row.reviewed_by }} {{ row.reviewed_at }}）</span></span>
            </template>
          </el-table-column>
          <el-table-column prop="created_at" label="提交时间" width="148" />
        </el-table>
        <el-empty v-else-if="!mineLoading" description="暂无申请记录，提交后可在此查看审批进度" :image-size="64">
          <el-button type="primary" plain @click="tab = 'submit'">去提交申请</el-button>
        </el-empty>
      </el-tab-pane>
    </el-tabs>

    <el-dialog v-model="reviewDialog.visible"
               :title="reviewDialog.action === 'approve' ? '通过申请' : '驳回申请'" width="540px">
      <el-descriptions :column="2" border size="small" style="margin-bottom: 12px">
        <el-descriptions-item label="申请人">{{ reviewDialog.row?.requester_name }}（{{ reviewDialog.row?.requester_username }}）</el-descriptions-item>
        <el-descriptions-item label="联系电话">{{ reviewDialog.row?.requester_phone }}</el-descriptions-item>
        <el-descriptions-item label="类型">{{ reviewDialog.row?.request_type_label }}</el-descriptions-item>
        <el-descriptions-item label="网络">{{ reviewDialog.row?.network_name }}</el-descriptions-item>
        <el-descriptions-item label="申请内容" :span="2">{{ detailText(reviewDialog.row || {}) }}</el-descriptions-item>
        <el-descriptions-item label="用途" :span="2">{{ reviewDialog.row?.purpose }}</el-descriptions-item>
      </el-descriptions>
      <el-form label-width="92px">
        <template v-if="reviewDialog.action === 'approve' && canAssignIp">
          <el-form-item label="分配 IP">
            <div style="width: 100%">
              <div class="toolbar-row">
                <el-input v-model="reviewDialog.assigned_ip" placeholder="最终分配的 IP（留空则不修改）" style="flex: 1" />
                <el-button v-if="reviewDialog.row?.request_type === 'allocate_ip'" :loading="reviewDialog.freeLoading" @click="queryApproveFreeIps">
                  查询空闲 IP
                </el-button>
              </div>
              <div v-if="reviewDialog.freeIps.length" class="free-list" style="margin-top: 8px">
                <el-tag v-for="ip in reviewDialog.freeIps" :key="ip" type="success" effect="plain" class="clickable-tag"
                        @click="reviewDialog.assigned_ip = ip">{{ ip }}</el-tag>
              </div>
            </div>
          </el-form-item>
          <el-form-item v-if="reviewDialog.row?.request_type === 'allocate_ip'" label="可视化选 IP">
            <MiniIpGrid v-model="reviewDialog.assigned_ip" :network="reviewDialog.row?.network_name || ''" />
          </el-form-item>
        </template>
        <el-form-item label="处理意见">
          <el-input v-model="reviewDialog.note" type="textarea" :rows="3" placeholder="填写审批意见 / 驳回原因" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="reviewDialog.visible = false">取消</el-button>
        <el-button :type="reviewDialog.action === 'approve' ? 'primary' : 'danger'" :loading="reviewDialog.saving" @click="submitReview">
          {{ reviewDialog.action === 'approve' ? '确认通过' : '确认驳回' }}
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Refresh, Promotion, ArrowRight } from '@element-plus/icons-vue'
import { get, post, api, qs } from '../api'
import { appState, refreshOverview } from '../store'
import MiniIpGrid from '../components/MiniIpGrid.vue'

const router = useRouter()
const isAdmin = computed(() => appState.auth.user?.role === 'admin')
const loadError = ref('')
const tab = ref('submit')
const networkOptions = ref([])

const form = reactive({
  request_type: 'allocate_ip', network_name: '', subnet: '', quantity: 1,
  ip_address: '', mac_address: '', purpose: '',
})
const freeResult = ref(null)
const freeLoading = ref(false)
const submitting = ref(false)

const myRequests = ref([])
const mineLoading = ref(false)
const allRequests = ref([])
const reviewLoading = ref(false)
const reviewFilter = ref('pending')
const pendingReviewCount = computed(() => allRequests.value.filter((x) => x.status === 'pending').length)

const reviewDialog = reactive({
  visible: false, saving: false, action: 'approve', row: null, note: '', assigned_ip: '',
  freeIps: [], freeLoading: false,
})
const canAssignIp = computed(() => {
  const t = reviewDialog.row?.request_type
  return t === 'allocate_ip' || t === 'bind_ip_mac'
})

function statusLabel(s) {
  return { pending: '待审批', approved: '已通过', rejected: '已驳回' }[s] || s
}
function statusType(s) {
  return s === 'approved' ? 'success' : s === 'rejected' ? 'danger' : 'warning'
}
function detailText(row) {
  if (!row || !row.request_type) return ''
  if (row.request_type === 'allocate_ip') {
    return `网段：${row.subnet || '自动推导'}，数量：${row.quantity}${row.ip_address ? `，IP：${row.ip_address}` : ''}`
  }
  if (row.request_type === 'bind_ip_mac') {
    return `${row.ip_address} ↔ ${row.mac_address}`
  }
  return `IP：${row.ip_address || '-'}，MAC：${row.mac_address || '-'}`
}
function pickPreferredIp(ip) {
  form.ip_address = ip
  ElMessage.success(`已填入期望 IP：${ip}`)
}
function goIpam(row) {
  const ip = String(row.ip_address || '').split(',')[0].trim()
  router.push({ path: '/ipam', query: { q: ip || undefined, network: row.network_name || undefined } })
}

async function loadNetworks() {
  try {
    const res = await get('/api/requests/networks')
    networkOptions.value = res.networks || []
    if (!form.network_name && networkOptions.value.length) {
      form.network_name = appState.currentNetwork && networkOptions.value.includes(appState.currentNetwork)
        ? appState.currentNetwork
        : networkOptions.value[0]
    }
  } catch (e) {
    loadError.value = e.message || '加载失败'
  }
}

async function queryFreeIps() {
  if (!form.network_name) {
    ElMessage.warning('请先选择目标网络')
    return
  }
  freeLoading.value = true
  freeResult.value = null
  try {
    freeResult.value = await get(`/api/requests/free-ips${qs({
      network: form.network_name, subnet: form.subnet, count: Math.max(form.quantity, 5),
    })}`)
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    freeLoading.value = false
  }
}

function resetForm() {
  form.purpose = ''
  form.ip_address = ''
  form.mac_address = ''
  freeResult.value = null
}

async function submitRequest() {
  if (!form.network_name) {
    ElMessage.warning('请选择目标网络')
    return
  }
  if (!form.purpose.trim()) {
    ElMessage.warning('请填写申请用途')
    return
  }
  submitting.value = true
  try {
    await post('/api/requests', { ...form })
    ElMessage.success('申请已提交，等待管理员审批')
    resetForm()
    tab.value = 'mine'
    await loadMine()
    if (isAdmin.value) await loadReviewList()
    refreshOverview().catch(() => {})
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    submitting.value = false
  }
}

async function loadMine() {
  mineLoading.value = true
  try {
    myRequests.value = await get('/api/requests/mine')
  } catch (e) {
    loadError.value = e.message || '加载失败'
  } finally {
    mineLoading.value = false
  }
}

async function loadReviewList() {
  if (!isAdmin.value) return
  reviewLoading.value = true
  try {
    allRequests.value = await get(`/api/requests${qs({ status: reviewFilter.value || undefined })}`)
  } catch (e) {
    loadError.value = e.message || '加载失败'
  } finally {
    reviewLoading.value = false
  }
}

async function loadAll() {
  loadError.value = ''
  await loadNetworks()
  await loadMine()
  if (isAdmin.value) await loadReviewList()
  refreshOverview().catch(() => {})
}

function openReview(row, action) {
  reviewDialog.row = row
  reviewDialog.action = action
  reviewDialog.note = ''
  reviewDialog.assigned_ip = row.ip_address || ''
  reviewDialog.freeIps = []
  reviewDialog.visible = true
}

async function queryApproveFreeIps() {
  const row = reviewDialog.row
  if (!row) return
  reviewDialog.freeLoading = true
  try {
    const res = await get(`/api/requests/free-ips${qs({
      network: row.network_name, subnet: row.subnet || '', count: Math.max(row.quantity || 1, 5),
    })}`)
    reviewDialog.freeIps = res.free_ips || []
    if (!reviewDialog.freeIps.length) ElMessage.info(res.message || '未找到空闲 IP')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    reviewDialog.freeLoading = false
  }
}

async function submitReview() {
  reviewDialog.saving = true
  try {
    const res = await api(`/api/requests/${reviewDialog.row.id}`, {
      method: 'PATCH',
      body: { action: reviewDialog.action, note: reviewDialog.note, assigned_ip: reviewDialog.assigned_ip },
    })
    ElMessage.success(reviewDialog.action === 'approve' ? '已通过' : '已驳回')
    if (res?.notify?.ok) {
      ElMessage.success(`审批结果已通知申请人（${res.notify.channel === 'wecom' ? '企业微信' : '短信'}）`)
    } else if (res?.notify?.message) {
      ElMessage({ type: 'info', message: `审批已完成；外部通知：${res.notify.message}`, duration: 4000 })
    }
    reviewDialog.visible = false
    await Promise.all([loadMine(), loadReviewList()])
    refreshOverview().catch(() => {})
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    reviewDialog.saving = false
  }
}

onMounted(() => {
  tab.value = isAdmin.value ? 'review' : 'submit'
  loadAll()
})
</script>

<style scoped>
.flow-strip {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding: 9px 14px;
  margin-bottom: 12px;
  background: #f8fafc;
}
.flow-step {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
  color: #374151;
}
.flow-step b {
  width: 17px;
  height: 17px;
  border-radius: 50%;
  background: #dbeafe;
  color: #2563eb;
  font-size: 11px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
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
}
.tab-count.warn {
  background: #fef3c7;
  color: #b45309;
}
.pair-row {
  display: flex;
  gap: 8px;
  width: 100%;
}
.pair-row > * {
  flex: 1;
  min-width: 0;
}
.free-box {
  width: 100%;
  background: #f8fafc;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  padding: 8px 10px;
}
.free-list {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 6px;
  align-items: center;
}
.clickable-tag {
  cursor: pointer;
}
.clickable-tag:hover {
  color: #2563eb;
  border-color: #93c5fd;
}
</style>
