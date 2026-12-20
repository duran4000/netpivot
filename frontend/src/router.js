import { createRouter, createWebHashHistory } from 'vue-router'

const MAINTAINER = ['admin', 'maintainer']
const ADMIN = ['admin']
const REQUESTER = ['admin', 'requester']

const routes = [
  { path: '/', redirect: '/dashboard' },
  { path: '/login', name: 'login', component: () => import('./views/Login.vue'), meta: { public: true } },
  { path: '/dashboard', name: 'dashboard', component: () => import('./views/Dashboard.vue'), meta: { title: '总览', icon: 'DataBoard', group: '监控与排障', roles: MAINTAINER } },
  { path: '/topology', name: 'topology', component: () => import('./views/Topology.vue'), meta: { title: '拓扑视图', icon: 'Share', group: '监控与排障', roles: MAINTAINER, usesNetwork: true } },
  { path: '/topology-ports', name: 'topology-ports', component: () => import('./views/TopologyPorts.vue'), meta: { title: '端口拓扑', icon: 'Connection', group: '监控与排障', roles: MAINTAINER, usesNetwork: true } },
  { path: '/topology-tools', name: 'topology-tools', component: () => import('./views/TopologyTools.vue'), meta: { title: '拓扑图层', icon: 'DataLine', group: '监控与排障', roles: MAINTAINER, usesNetwork: true } },
  { path: '/ports', name: 'ports', component: () => import('./views/Ports.vue'), meta: { title: '端口面板', icon: 'Grid', group: '监控与排障', roles: MAINTAINER, usesNetwork: true } },
  { path: '/terminal', name: 'terminal', component: () => import('./views/Terminal.vue'), meta: { title: '终端追踪', icon: 'Position', group: '监控与排障', roles: MAINTAINER } },
  { path: '/terminals', name: 'terminals', component: () => import('./views/Terminals.vue'), meta: { title: '终端画像', icon: 'UserFilled', group: '监控与排障', roles: MAINTAINER } },
  { path: '/observability', name: 'observability', component: () => import('./views/Observability.vue'), meta: { title: '可观测性', icon: 'Odometer', group: '监控与排障', roles: MAINTAINER, usesNetwork: true } },
  { path: '/diagnose', name: 'diagnose', component: () => import('./views/Diagnose.vue'), meta: { title: '排障向导', icon: 'FirstAidKit', group: '监控与排障', roles: MAINTAINER, usesNetwork: true } },
  { path: '/ipam', name: 'ipam', component: () => import('./views/Ipam.vue'), meta: { title: 'IP 地址管理', icon: 'MapLocation', group: '监控与排障', roles: MAINTAINER, usesNetwork: true } },
  { path: '/analysis', name: 'analysis', component: () => import('./views/Analysis.vue'), meta: { title: '网络分析', icon: 'DataAnalysis', group: '监控与排障', roles: MAINTAINER, usesNetwork: true } },
  { path: '/alerts', name: 'alerts', component: () => import('./views/Alerts.vue'), meta: { title: '告警中心', icon: 'Bell', group: '监控与排障', roles: MAINTAINER } },
  { path: '/changes', name: 'changes', component: () => import('./views/Changes.vue'), meta: { title: '变更中心', icon: 'RefreshRight', group: '监控与排障', roles: MAINTAINER, usesNetwork: true } },
  { path: '/inventory', name: 'inventory', component: () => import('./views/Inventory.vue'), meta: { title: '资产盘点', icon: 'Box', group: '监控与排障', roles: MAINTAINER } },
  { path: '/config', name: 'config', component: () => import('./views/ConfigGovernance.vue'), meta: { title: '配置治理', icon: 'DocumentChecked', group: '运维作业', roles: MAINTAINER, usesNetwork: true } },
  { path: '/snapshots', name: 'snapshots', component: () => import('./views/Snapshots.vue'), meta: { title: '快照管理', icon: 'FolderOpened', group: '运维作业', roles: MAINTAINER, usesNetwork: true } },
  { path: '/collect', name: 'collect', component: () => import('./views/Collect.vue'), meta: { title: '采集中心', icon: 'Download', group: '运维作业', roles: ADMIN } },
  { path: '/devices', name: 'devices', component: () => import('./views/Devices.vue'), meta: { title: '网络与设备', icon: 'Setting', group: '运维作业', roles: ADMIN } },
  { path: '/exec', name: 'exec', component: () => import('./views/DeviceExec.vue'), meta: { title: '命令终端', icon: 'Cpu', group: '运维作业', roles: MAINTAINER } },
  { path: '/requests', name: 'requests', component: () => import('./views/Requests.vue'), meta: { title: '网络申请', icon: 'DocumentAdd', group: '服务与管理', roles: REQUESTER } },
  { path: '/tickets', name: 'tickets', component: () => import('./views/Tickets.vue'), meta: { title: '工单中心', icon: 'Tickets', group: '服务与管理', roles: MAINTAINER } },
  { path: '/users', name: 'users', component: () => import('./views/Users.vue'), meta: { title: '用户管理', icon: 'UserFilled', group: '服务与管理', roles: ADMIN } },
  { path: '/onboarding', name: 'onboarding', component: () => import('./views/Onboarding.vue'), meta: { title: '新手引导', icon: 'Compass', group: '服务与管理', roles: ADMIN } },
  { path: '/audit', name: 'audit', component: () => import('./views/Audit.vue'), meta: { title: '操作审计', icon: 'DocumentChecked', group: '服务与管理', roles: ADMIN } },
  { path: '/system', name: 'system', component: () => import('./views/System.vue'), meta: { title: '系统维护', icon: 'Monitor', group: '服务与管理', roles: ADMIN } },
  { path: '/settings', name: 'settings', component: () => import('./views/Settings.vue'), meta: { title: '系统设置', icon: 'Tools', group: '服务与管理', roles: ADMIN } },
  { path: '/noc', name: 'noc', component: () => import('./views/Noc.vue'), meta: { title: '大屏模式', icon: 'FullScreen', roles: MAINTAINER, fullscreen: true } },
]

const router = createRouter({
  history: createWebHashHistory(),
  routes,
})

function currentUser() {
  try {
    return JSON.parse(localStorage.getItem('netpivot.user') || 'null')
  } catch {
    return null
  }
}

function homeFor(user) {
  return user && user.role === 'requester' ? '/requests' : '/dashboard'
}

router.beforeEach((to) => {
  const token = localStorage.getItem('netpivot.token') || ''
  const user = currentUser()
  if (to.path === '/login') {
    return token && user ? homeFor(user) : true
  }
  if (!token || !user) {
    return { path: '/login', query: to.fullPath && to.fullPath !== '/' && to.fullPath !== '/dashboard' ? { redirect: to.fullPath } : {} }
  }
  const roles = to.meta && to.meta.roles
  if (roles && !roles.includes(user.role)) {
    return homeFor(user)
  }
  return true
})

export default router
