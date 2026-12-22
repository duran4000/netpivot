<template>
  <div v-if="isBarePage" class="bare-shell">
    <router-view />
  </div>
  <div v-else class="layout" :class="{ 'sidebar-collapsed': sidebarCollapsed }">
    <aside v-show="!sidebarCollapsed" class="sidebar">
      <div class="sidebar-head">
        <div class="brand" @click="$router.push(homePath)">
          <div class="brand-logo">N</div>
          <div>
            <div class="brand-name">NetPivot</div>
            <div class="brand-sub">网络拓扑与运维平台</div>
          </div>
        </div>
        <el-tooltip content="隐藏菜单栏" placement="right">
          <button type="button" class="sidebar-toggle" @click="toggleSidebar">
            <el-icon :size="16"><Fold /></el-icon>
          </button>
        </el-tooltip>
      </div>

      <template v-if="canQuickSearch">
        <div class="net-switcher">
          <el-select v-model="currentNetwork" size="small" placeholder="选择网络" class="net-select" @change="onNetworkSwitch">
            <el-option v-for="n in appState.networks" :key="n.network" :label="`${n.network}（${n.devices} 台）`" :value="n.network" />
          </el-select>
        </div>
        <div class="quick-search">
          <button type="button" class="quick-btn" @click="openCommandPalette">
            <el-icon><Search /></el-icon>
            <span>搜索 IP / MAC / 功能</span>
            <kbd>Ctrl K</kbd>
          </button>
        </div>
      </template>

      <nav class="nav">
        <template v-for="group in menuGroups" :key="group.name">
          <div v-if="showGroupTitles && group.name" class="nav-group-title">{{ group.name }}</div>
          <router-link
            v-for="item in group.items"
            :key="item.path"
            :to="item.path"
            class="nav-item"
            active-class="active"
          >
            <el-icon :size="17"><component :is="item.meta.icon" /></el-icon>
            <span class="nav-label">{{ item.meta.title }}</span>
            <el-badge v-if="badgeFor(item.path)" :value="badgeFor(item.path)" :max="99" class="nav-badge" />
          </router-link>
        </template>
      </nav>

      <div class="sidebar-footer">
        <div class="tool-row">
          <el-tooltip content="消息与告警" placement="top">
            <button type="button" class="tool-btn" @click="openNotifications">
              <el-badge :value="totalBadge" :hidden="!totalBadge" :max="99">
                <el-icon :size="17"><Bell /></el-icon>
              </el-badge>
            </button>
          </el-tooltip>
          <el-tooltip :content="appState.theme === 'dark' ? '切换亮色主题' : '切换暗色主题'" placement="top">
            <button type="button" class="tool-btn" @click="toggleTheme">
              <el-icon :size="17"><component :is="appState.theme === 'dark' ? Sunny : Moon" /></el-icon>
            </button>
          </el-tooltip>
          <el-tooltip v-if="canQuickSearch" content="大屏 / NOC 模式" placement="top">
            <button type="button" class="tool-btn" @click="$router.push('/noc')">
              <el-icon :size="17"><FullScreen /></el-icon>
            </button>
          </el-tooltip>
          <div class="tool-flex"></div>
          <span class="version">v1.0.0</span>
        </div>
        <el-dropdown trigger="click" placement="top-start" @command="onUserCommand">
          <div class="user-chip">
            <div class="user-avatar">{{ initial }}</div>
            <div class="user-info">
              <div class="user-name">{{ username }}</div>
              <div class="user-role">{{ roleLabel }}</div>
            </div>
            <el-icon class="user-arrow"><CaretTop /></el-icon>
          </div>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="password" :icon="Lock">修改密码</el-dropdown-item>
              <el-dropdown-item command="logout" :icon="SwitchButton" divided>退出登录</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </div>
    </aside>
    <button v-if="sidebarCollapsed" type="button" class="sidebar-reveal" title="显示菜单栏" @click="toggleSidebar">
      <el-icon :size="15"><Expand /></el-icon>
    </button>

    <main class="main">
      <router-view v-slot="{ Component }">
        <keep-alive include="DeviceExec">
          <component :is="Component" />
        </keep-alive>
      </router-view>
    </main>
    <TaskDrawer />
    <CommandPalette />

    <!-- 通知与告警抽屉 -->
    <el-drawer v-model="notifDrawer.visible" title="消息与告警" size="440px" destroy-on-close>
      <div class="notif-head">
        <el-radio-group v-if="canQuickSearch" v-model="notifDrawer.tab" size="small">
          <el-radio-button value="alerts">告警</el-radio-button>
          <el-radio-button value="messages">站内消息</el-radio-button>
        </el-radio-group>
        <el-button v-if="notifDrawer.tab === 'alerts' && canQuickSearch" link size="small" type="primary" @click="goPage('/alerts')">查看全部</el-button>
        <el-button v-else link size="small" type="primary" @click="readAllNotifications">全部标为已读</el-button>
      </div>
      <div v-loading="notifDrawer.loading" class="notif-body">
        <template v-if="notifDrawer.tab === 'alerts' && canQuickSearch">
          <div v-for="a in notifDrawer.alerts" :key="a.id" class="notif-card" :class="'sev-' + a.severity">
            <div class="notif-card-head">
              <el-tag size="small" :type="a.severity === 'critical' ? 'danger' : a.severity === 'warning' ? 'warning' : 'info'">
                {{ a.severity_label }}
              </el-tag>
              <span class="notif-title">{{ a.title }}</span>
            </div>
            <div class="notif-detail">{{ a.detail }}</div>
            <div class="notif-meta">
              <span>{{ a.network_name || '-' }} · {{ a.last_seen }}</span>
              <span class="notif-actions">
                <el-button v-if="isAdmin && a.status === 'open'" link size="small" @click="ackAlert(a)">确认</el-button>
                <el-button v-if="isAdmin" link size="small" type="danger" @click="closeAlert(a)">关闭</el-button>
              </span>
            </div>
          </div>
          <el-empty v-if="!notifDrawer.alerts.length && !notifDrawer.loading" description="暂无未关闭告警" :image-size="60" />
        </template>
        <template v-else>
          <div v-for="n in notifDrawer.messages" :key="n.id" class="notif-card" :class="{ unread: !n.read }">
            <div class="notif-card-head">
              <span class="notif-dot" v-if="!n.read"></span>
              <span class="notif-title">{{ n.title }}</span>
            </div>
            <div class="notif-detail pre">{{ n.content }}</div>
            <div class="notif-meta">
              <span>{{ n.created_at }}</span>
              <el-button v-if="!n.read" link size="small" @click="readOne(n)">标为已读</el-button>
            </div>
          </div>
          <el-empty v-if="!notifDrawer.messages.length && !notifDrawer.loading" description="暂无站内消息" :image-size="60" />
        </template>
      </div>
    </el-drawer>

    <div v-if="forcePwd && !isLoginPage" class="force-mask">
      <div class="force-card">
        <div class="force-icon">!</div>
        <div class="force-title">请先修改初始密码</div>
        <div class="force-desc">当前账号仍在使用管理员创建/重置时下发的初始密码。为保障账号安全，请先设置自己的新密码，修改成功后需重新登录。</div>
        <el-form label-width="86px" style="margin-top: 14px">
          <el-form-item label="原密码">
            <el-input v-model="pwdDialog.old" type="password" show-password />
          </el-form-item>
          <el-form-item label="新密码">
            <el-input v-model="pwdDialog.new1" type="password" show-password placeholder="至少 8 位，包含至少 3 类字符" />
          </el-form-item>
          <el-form-item label="确认密码">
            <el-input v-model="pwdDialog.new2" type="password" show-password @keyup.enter="submitPassword" />
          </el-form-item>
        </el-form>
        <div class="pwd-hint">
          密码需至少 8 位，包含大写字母、小写字母、数字、特殊符号中的至少 3 类，不能包含用户名，且不能使用常见弱口令。
        </div>
        <div class="force-actions">
          <el-button type="primary" :loading="pwdDialog.saving" @click="submitPassword">修改密码并重新登录</el-button>
          <el-button @click="logout">退出登录</el-button>
        </div>
      </div>
    </div>

    <el-dialog v-model="pwdDialog.visible" title="修改密码" width="440px">
      <el-form label-width="86px">
        <el-form-item label="原密码">
          <el-input v-model="pwdDialog.old" type="password" show-password />
        </el-form-item>
        <el-form-item label="新密码">
          <el-input v-model="pwdDialog.new1" type="password" show-password placeholder="至少 8 位" />
        </el-form-item>
        <el-form-item label="确认密码">
          <el-input v-model="pwdDialog.new2" type="password" show-password @keyup.enter="submitPassword" />
        </el-form-item>
        <div class="pwd-hint">
          密码需至少 8 位，包含大写字母、小写字母、数字、特殊符号中的至少 3 类，不能包含用户名，且不能使用常见弱口令。修改成功后需重新登录。
        </div>
      </el-form>
      <template #footer>
        <el-button @click="pwdDialog.visible = false">取消</el-button>
        <el-button type="primary" :loading="pwdDialog.saving" @click="submitPassword">确认修改</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Lock, SwitchButton, CaretTop, Search, Bell, Moon, Sunny, FullScreen, Fold, Expand } from '@element-plus/icons-vue'
import { get, post } from './api'
import { applyTheme, appState, clearAuth, openCommandPalette, refreshOverview, setCurrentNetwork, toggleTheme } from './store'
import TaskDrawer from './components/TaskDrawer.vue'
import CommandPalette from './components/CommandPalette.vue'

const ROLE_NAMES = { admin: '管理员', maintainer: '维护人员', requester: '网络申请人员' }
// 导航顺序 & 分组：按业务流程从“看”到“做”再到“管”
const MENU_ORDER = [
  '/dashboard', '/topology', '/ports', '/terminal', '/terminals', '/diagnose', '/ipam', '/analysis', '/observability', '/alerts', '/changes', '/inventory',
  '/config', '/snapshots', '/collect', '/devices', '/exec',
  '/requests', '/tickets', '/users', '/onboarding', '/audit', '/system', '/settings',
]

const route = useRoute()
const router = useRouter()

const isLoginPage = computed(() => route.path === '/login')
const isBarePage = computed(() => isLoginPage.value || Boolean(route.meta?.fullscreen))
const role = computed(() => appState.auth.user?.role || '')
const isAdmin = computed(() => role.value === 'admin')
const username = computed(() => appState.auth.user?.username || '未登录')
const roleLabel = computed(() => ROLE_NAMES[role.value] || '用户')
const initial = computed(() => (username.value || 'U').slice(0, 1).toUpperCase())
const homePath = computed(() => (role.value === 'requester' ? '/requests' : '/dashboard'))
const canQuickSearch = computed(() => role.value === 'admin' || role.value === 'maintainer')
const currentNetwork = computed({
  get: () => appState.currentNetwork,
  set: (v) => setCurrentNetwork(v),
})

const menuGroups = computed(() => {
  const groups = new Map()
  const routes = router.getRoutes()
  for (const path of MENU_ORDER) {
    const r = routes.find((x) => x.path === path)
    if (!r || !r.meta || !r.meta.title) continue
    if (r.meta.roles && !r.meta.roles.includes(role.value)) continue
    const g = r.meta.group || '导航'
    if (!groups.has(g)) groups.set(g, { name: g, items: [] })
    groups.get(g).items.push(r)
  }
  return [...groups.values()]
})
const showGroupTitles = computed(() => menuGroups.value.length > 1)

const pendingCounts = computed(() => appState.overview?.pending || {})
const openAlerts = computed(() => appState.openAlerts || 0)
const totalBadge = computed(() => {
  const a = canQuickSearch.value ? (openAlerts.value || 0) : 0
  const n = appState.unreadNotifications || 0
  if (role.value === 'requester') return n
  return a + n
})

function badgeFor(path) {
  if (path === '/alerts') return canQuickSearch.value ? openAlerts.value : 0
  if (role.value !== 'admin') return 0
  if (path === '/users') return pendingCounts.value.registrations || 0
  if (path === '/requests') return pendingCounts.value.requests || 0
  return 0
}

function onNetworkSwitch(val) {
  setCurrentNetwork(val)
  if (route.meta?.usesNetwork) {
    router.replace({ path: route.path, query: { ...route.query, network: val } })
  }
}

// ===== 路由网络深链同步 =====
function syncNetworkFromRoute() {
  const q = route.query.network
  if (typeof q === 'string' && q) {
    if (appState.networks.length && !appState.networks.some((n) => n.network === q)) return
    if (q !== appState.currentNetwork) setCurrentNetwork(q)
  } else if (route.meta?.usesNetwork && appState.currentNetwork) {
    router.replace({ path: route.path, query: { ...route.query, network: appState.currentNetwork } })
  }
}

function initialRouteNetwork() {
  const q = route.query.network
  if (typeof q === 'string' && q) {
    if (!appState.networks.length || appState.networks.some((n) => n.network === q)) setCurrentNetwork(q)
  }
}

watch(
  () => route.fullPath,
  () => {
    if (route.meta?.usesNetwork || typeof route.query.network === 'string') syncNetworkFromRoute()
  },
)
watch(
  () => appState.currentNetwork,
  (val) => {
    if (!val) return
    if (route.meta?.usesNetwork && route.query.network !== val) {
      router.replace({ path: route.path, query: { ...route.query, network: val } })
    }
  },
)
watch(
  () => appState.networks,
  () => {
    if (route.meta?.usesNetwork) syncNetworkFromRoute()
  },
)

// ===== 命令面板快捷键 =====
function onKeydown(e) {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
    if (isLoginPage.value) return
    e.preventDefault()
    appState.commandOpen = !appState.commandOpen
  } else if (e.key === 'Escape' && appState.commandOpen) {
    appState.commandOpen = false
  }
}

// ===== 通知与告警 =====
const notifDrawer = reactive({ visible: false, tab: 'alerts', loading: false, alerts: [], messages: [] })

async function refreshIndicators() {
  if (!appState.auth.token || role.value === 'requester') return
  try {
    const res = await get('/api/notifications?limit=1')
    appState.unreadNotifications = res.unread || 0
  } catch {
    /* ignore */
  }
}

async function openNotifications() {
  notifDrawer.visible = true
  notifDrawer.tab = canQuickSearch.value ? 'alerts' : 'messages'
  await loadDrawerData()
}

async function loadDrawerData() {
  notifDrawer.loading = true
  try {
    const tasks = [get('/api/notifications?limit=30')]
    if (canQuickSearch.value) tasks.push(get('/api/alerts?status=active&page_size=20'))
    const [msgRes, alertRes] = await Promise.all(tasks)
    notifDrawer.messages = msgRes.items || []
    appState.unreadNotifications = msgRes.unread || 0
    if (alertRes) notifDrawer.alerts = alertRes.items || []
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    notifDrawer.loading = false
  }
}

async function ackAlert(a) {
  try {
    await post(`/api/alerts/${a.id}/ack`, {})
    await loadDrawerData()
    refreshOverview().catch(() => {})
  } catch (e) {
    ElMessage.error(e.message)
  }
}
async function closeAlert(a) {
  try {
    await post(`/api/alerts/${a.id}/close`, {})
    await loadDrawerData()
    refreshOverview().catch(() => {})
  } catch (e) {
    ElMessage.error(e.message)
  }
}
async function readOne(n) {
  try {
    await post('/api/notifications/read', { id: n.id })
    await loadDrawerData()
  } catch (e) {
    ElMessage.error(e.message)
  }
}
async function readAllNotifications() {
  try {
    await post('/api/notifications/read-all', {})
    await loadDrawerData()
  } catch (e) {
    ElMessage.error(e.message)
  }
}
function goPage(path) {
  notifDrawer.visible = false
  router.push(path)
}

const pwdDialog = reactive({ visible: false, saving: false, old: '', new1: '', new2: '' })
const forcePwd = ref(false)
const sidebarCollapsed = ref(localStorage.getItem('netpivot.sidebar.collapsed') === '1')

function toggleSidebar() {
  sidebarCollapsed.value = !sidebarCollapsed.value
  try {
    localStorage.setItem('netpivot.sidebar.collapsed', sidebarCollapsed.value ? '1' : '0')
  } catch {
    /* ignore */
  }
}

watch(
  () => appState.auth.user,
  (u) => {
    if (u?.must_change_password) {
      pwdDialog.old = ''
      pwdDialog.new1 = ''
      pwdDialog.new2 = ''
      forcePwd.value = true
      if (!isLoginPage.value && route.path !== '/dashboard') router.replace('/dashboard').catch(() => {})
    } else if (!u) {
      forcePwd.value = false
    }
  },
  { immediate: true },
)

function onUserCommand(cmd) {
  if (cmd === 'password') {
    pwdDialog.old = ''
    pwdDialog.new1 = ''
    pwdDialog.new2 = ''
    pwdDialog.visible = true
  } else if (cmd === 'logout') {
    logout()
  }
}

async function logout() {
  try {
    await post('/api/auth/logout', {})
  } catch {
    /* ignore */
  }
  clearAuth()
  router.replace('/login')
}

async function submitPassword() {
  if (!pwdDialog.old || !pwdDialog.new1) {
    ElMessage.warning('请填写原密码与新密码')
    return
  }
  if (pwdDialog.new1.length < 8) {
    ElMessage.warning('新密码长度至少 8 位')
    return
  }
  if (pwdDialog.new1 !== pwdDialog.new2) {
    ElMessage.warning('两次输入的新密码不一致')
    return
  }
  pwdDialog.saving = true
  try {
    await post('/api/auth/change-password', { old_password: pwdDialog.old, new_password: pwdDialog.new1 })
    ElMessage.success('密码已修改，请重新登录')
    pwdDialog.visible = false
    forcePwd.value = false
    clearAuth()
    router.replace('/login')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    pwdDialog.saving = false
  }
}

let pollTimer = null

onMounted(() => {
  applyTheme(appState.theme)
  window.addEventListener('keydown', onKeydown)
  if (!isLoginPage.value && appState.auth.token) {
    initialRouteNetwork()
    // 先同步当前用户信息（包含是否必须修改初始/默认密码），再加载业务数据
    get('/api/auth/me')
      .then((me) => {
        if (me?.username) appState.auth.user = me
        if (me?.must_change_password || appState.auth.user?.must_change_password) return
        if (role.value !== 'requester') {
          refreshOverview().then(() => {
            refreshIndicators()
            if (route.meta?.usesNetwork) syncNetworkFromRoute()
          }).catch(() => {})
        } else {
          refreshIndicators()
        }
      })
      .catch(() => {})
    pollTimer = setInterval(() => {
      if (!appState.auth.token || appState.auth.user?.must_change_password) return
      if (role.value !== 'requester') refreshOverview().catch(() => {})
      refreshIndicators()
      if (notifDrawer.visible) loadDrawerData()
    }, 60000)
  }
})

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
  if (pollTimer) clearInterval(pollTimer)
})
</script>

<style scoped>
.bare-shell {
  height: 100%;
  overflow: auto;
}
.layout {
  position: relative;
  display: flex;
  height: 100%;
  overflow: hidden;
}
.sidebar {
  width: 216px;
  flex-shrink: 0;
  background: var(--np-sidebar-bg);
  color: #cbd5e1;
  display: flex;
  flex-direction: column;
  padding: 14px 10px 12px;
}
.sidebar-head {
  display: flex;
  align-items: flex-start;
  gap: 2px;
}
.brand {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 4px 2px 12px 8px;
  cursor: pointer;
}
.sidebar-toggle {
  margin-top: 5px;
  background: transparent;
  border: none;
  color: #94a3b8;
  cursor: pointer;
  padding: 5px;
  border-radius: 6px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  transition: background 0.15s, color 0.15s;
}
.sidebar-toggle:hover {
  background: rgba(148, 163, 184, 0.16);
  color: #fff;
}
.sidebar-reveal {
  position: absolute;
  left: 0;
  top: 14px;
  z-index: 200;
  width: 22px;
  height: 44px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--np-sidebar-bg);
  color: #cbd5e1;
  border: none;
  border-radius: 0 8px 8px 0;
  cursor: pointer;
  box-shadow: 2px 0 8px rgba(15, 23, 42, 0.18);
  transition: background 0.15s, color 0.15s;
}
.sidebar-reveal:hover {
  background: #1e293b;
  color: #fff;
}
.layout.sidebar-collapsed .main :deep(.page) {
  padding-left: 30px;
}
.brand-logo {
  width: 36px;
  height: 36px;
  border-radius: 9px;
  background: linear-gradient(135deg, #38bdf8, #2563eb);
  color: #fff;
  font-weight: 800;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 18px;
  letter-spacing: 0.5px;
  flex-shrink: 0;
}
.brand-name {
  color: #fff;
  font-size: 17px;
  font-weight: 700;
  letter-spacing: 0.3px;
}
.brand-sub {
  font-size: 11px;
  color: #94a3b8;
  margin-top: 1px;
}
.net-switcher {
  padding: 0 2px 8px;
}
.net-select {
  width: 100%;
}
.net-select :deep(.el-select__wrapper) {
  background: rgba(148, 163, 184, 0.14);
  box-shadow: none;
  border-radius: 7px;
  min-height: 30px;
  padding: 3px 8px;
}
.net-select :deep(.el-select__selected-item) {
  color: #e2e8f0;
  font-size: 12.5px;
}
.net-select :deep(.el-select__caret) {
  color: #94a3b8;
}
.quick-search {
  padding: 0 2px 8px;
}
.quick-btn {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 7px;
  background: rgba(148, 163, 184, 0.14);
  border: none;
  border-radius: 7px;
  color: #94a3b8;
  font-size: 12px;
  padding: 6px 8px;
  cursor: pointer;
  text-align: left;
  transition: background 0.15s;
}
.quick-btn:hover {
  background: rgba(148, 163, 184, 0.22);
  color: #e2e8f0;
}
.quick-btn span {
  flex: 1;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.quick-btn kbd {
  font-family: Consolas, monospace;
  font-size: 10px;
  color: #94a3b8;
  background: rgba(148, 163, 184, 0.16);
  border-radius: 4px;
  padding: 1px 4px;
  flex-shrink: 0;
}
.nav {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 2px;
  overflow: auto;
  padding-right: 2px;
}
.nav-group-title {
  font-size: 11px;
  color: #64748b;
  letter-spacing: 0.5px;
  padding: 10px 12px 4px;
  user-select: none;
}
.nav-group-title:first-child {
  padding-top: 4px;
}
.nav-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 7px 12px;
  border-radius: 8px;
  color: #cbd5e1;
  text-decoration: none;
  font-size: 13.5px;
  transition: all 0.15s;
}
.nav-item:hover {
  background: rgba(148, 163, 184, 0.14);
  color: #fff;
}
.nav-item.active {
  background: var(--np-sidebar-active);
  color: #fff;
  font-weight: 500;
}
.nav-label {
  flex: 1;
  min-width: 0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.nav-badge {
  flex-shrink: 0;
}
.nav-badge :deep(.el-badge__content) {
  border: none;
  transform: translateY(-1px);
}
.sidebar-footer {
  padding: 8px 4px 2px;
  font-size: 12px;
  color: #94a3b8;
  border-top: 1px solid rgba(148, 163, 184, 0.18);
}
.tool-row {
  display: flex;
  align-items: center;
  gap: 2px;
  margin-bottom: 4px;
}
.tool-btn {
  background: transparent;
  border: none;
  color: #cbd5e1;
  padding: 5px 7px;
  border-radius: 6px;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  transition: background 0.15s;
}
.tool-btn:hover {
  background: rgba(148, 163, 184, 0.16);
  color: #fff;
}
.tool-btn :deep(.el-badge__content) {
  border: none;
  transform: translate(40%, -40%) scale(0.85);
}
.tool-flex {
  flex: 1;
}
.user-chip {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 6px;
  border-radius: 8px;
  cursor: pointer;
  color: #e2e8f0;
  transition: background 0.15s;
  outline: none;
}
.user-chip:hover {
  background: rgba(148, 163, 184, 0.14);
}
.user-avatar {
  width: 28px;
  height: 28px;
  border-radius: 50%;
  background: linear-gradient(135deg, #38bdf8, #2563eb);
  color: #fff;
  font-weight: 700;
  font-size: 12px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.user-info {
  flex: 1;
  min-width: 0;
}
.user-name {
  color: #f1f5f9;
  font-size: 13px;
  font-weight: 600;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.user-role {
  color: #94a3b8;
  font-size: 11px;
}
.user-arrow {
  color: #94a3b8;
}
.pwd-hint {
  font-size: 12px;
  color: #6b7280;
  line-height: 1.6;
  background: #f8fafc;
  border-radius: 6px;
  padding: 8px 10px;
}
.version {
  color: #64748b;
  padding-left: 4px;
  font-size: 11px;
}
.main {
  flex: 1;
  min-width: 0;
  height: 100%;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}
.main > * {
  flex: 1;
  min-height: 0;
}
.notif-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 10px;
}
.notif-body {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-height: 120px;
}
.notif-card {
  border: 1px solid #e5e7eb;
  border-left: 3px solid #94a3b8;
  border-radius: 8px;
  padding: 9px 10px;
  background: #fff;
}
.notif-card.unread {
  background: #f8fafc;
}
.notif-card.sev-critical { border-left-color: #dc2626; }
.notif-card.sev-warning { border-left-color: #f59e0b; }
.notif-card.sev-info { border-left-color: #3b82f6; }
.notif-card-head {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 4px;
}
.notif-title {
  font-size: 13px;
  font-weight: 600;
  color: #111827;
  word-break: break-all;
}
.notif-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #ef4444;
  flex-shrink: 0;
}
.notif-detail {
  font-size: 12px;
  color: #6b7280;
  line-height: 1.55;
  word-break: break-all;
  white-space: pre-wrap;
}
.notif-detail.pre {
  white-space: pre-wrap;
}
.notif-meta {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-top: 6px;
  font-size: 11px;
  color: #9ca3af;
}
.notif-actions {
  display: flex;
  gap: 4px;
}
.force-mask {
  position: fixed;
  inset: 0;
  z-index: 4000;
  background: rgba(15, 23, 42, 0.72);
  backdrop-filter: blur(3px);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
}
.force-card {
  width: min(480px, 94vw);
  background: #fff;
  border-radius: 14px;
  padding: 22px 24px;
  box-shadow: 0 24px 60px rgba(15, 23, 42, 0.35);
}
.force-icon {
  width: 42px;
  height: 42px;
  border-radius: 12px;
  background: #fef3c7;
  color: #b45309;
  font-size: 22px;
  font-weight: 800;
  display: flex;
  align-items: center;
  justify-content: center;
  margin-bottom: 10px;
}
.force-title {
  font-size: 18px;
  font-weight: 700;
  color: #111827;
}
.force-desc {
  font-size: 13px;
  color: #6b7280;
  line-height: 1.65;
  margin-top: 6px;
}
.force-actions {
  display: flex;
  gap: 8px;
  margin-top: 14px;
  justify-content: flex-end;
}
html.dark .force-card { background: #111827; }
html.dark .force-title { color: #f1f5f9; }
</style>
