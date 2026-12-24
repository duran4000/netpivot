import { reactive } from 'vue'
import { get } from './api'

function readAuth() {
  try {
    const token = localStorage.getItem('netpivot.token') || ''
    const user = JSON.parse(localStorage.getItem('netpivot.user') || 'null')
    return { token, user }
  } catch {
    return { token: '', user: null }
  }
}

const initialAuth = readAuth()

export const appState = reactive({
  auth: initialAuth,
  overview: null,
  networks: [], // [{network, devices, lldp, arp, mac}]
  currentNetwork: localStorage.getItem('netpivot.network') || '',
  task: { visible: false, id: '', data: null },
  taskRefreshKey: 0,
  unreadNotifications: 0,
  openAlerts: 0,
  commandOpen: false,
  theme: localStorage.getItem('netpivot.theme') || 'light',
})

export function setAuth(token, user) {
  appState.auth.token = token
  appState.auth.user = user
  appState.overview = null
  appState.networks = []
  localStorage.setItem('netpivot.token', token)
  localStorage.setItem('netpivot.user', JSON.stringify(user))
}

export function clearAuth() {
  appState.auth.token = ''
  appState.auth.user = null
  appState.overview = null
  appState.networks = []
  appState.openAlerts = 0
  appState.unreadNotifications = 0
  localStorage.removeItem('netpivot.token')
  localStorage.removeItem('netpivot.user')
}

export function isAdmin() {
  return appState.auth.user?.role === 'admin'
}

window.addEventListener('netpivot:unauthorized', () => clearAuth())

let overviewInflight = null

export async function refreshOverview() {
  if (!appState.auth.token) return null
  if (appState.auth.user?.role === 'requester') return null
  if (overviewInflight) return overviewInflight
  overviewInflight = (async () => {
    const data = await get('/api/overview')
    appState.overview = data
    appState.networks = data.networks || []
    appState.openAlerts = data.alerts?.active || 0
    // 默认选中一个网络；没有任何网络时清空，避免残留已删除网络（如旧 OA）的选中状态
    if (!appState.networks.length) {
      if (appState.currentNetwork) setCurrentNetwork('')
    } else if (!appState.currentNetwork || !appState.networks.some((n) => n.network === appState.currentNetwork)) {
      const withData = [...appState.networks].filter((n) => n.devices > 0).sort((a, b) => b.devices - a.devices)[0]
        || appState.networks[0]
      setCurrentNetwork(withData ? withData.network : '')
    }
    return data
  })()
  try {
    return await overviewInflight
  } finally {
    overviewInflight = null
  }
}

export function setCurrentNetwork(name) {
  appState.currentNetwork = name || ''
  if (name) localStorage.setItem('netpivot.network', name)
  else localStorage.removeItem('netpivot.network')
}

export function openTask(taskId) {
  appState.task = { visible: true, id: taskId, data: null }
}

export function notifyTaskFinished() {
  appState.taskRefreshKey += 1
}

export function applyTheme(theme) {
  const t = theme === 'dark' ? 'dark' : 'light'
  appState.theme = t
  localStorage.setItem('netpivot.theme', t)
  document.documentElement.classList.toggle('dark', t === 'dark')
}

export function toggleTheme() {
  applyTheme(appState.theme === 'dark' ? 'light' : 'dark')
}

export function openCommandPalette() {
  appState.commandOpen = true
}
