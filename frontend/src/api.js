const BASE = ''

function authToken() {
  return localStorage.getItem('netpivot.token') || ''
}

export async function api(path, options = {}) {
  const opts = { ...options }
  opts.headers = { ...(options.headers || {}) }
  const token = authToken()
  if (token && !opts.headers.Authorization) {
    opts.headers.Authorization = `Bearer ${token}`
  }
  if (opts.body !== undefined && typeof opts.body !== 'string') {
    opts.headers['Content-Type'] = 'application/json'
    opts.body = JSON.stringify(opts.body)
  }
  const res = await fetch(BASE + path, opts)
  if (!res.ok) {
    let msg = `请求失败 (${res.status})`
    try {
      const j = await res.json()
      msg = j.detail || j.message || msg
    } catch {
      /* ignore */
    }
    // 来源 IP 被白名单/封禁拦截：先退出登录（清理本地会话与页面状态）再回到登录页提示，避免原页面继续可见可操作
    if (res.status === 403 && /来源 IP 不在允许访问的网段内|来源 IP 已被临时封禁/.test(msg)) {
      localStorage.removeItem('netpivot.token')
      localStorage.removeItem('netpivot.user')
      window.dispatchEvent(new CustomEvent('netpivot:unauthorized'))
      window.dispatchEvent(new CustomEvent('netpivot:blocked', { detail: { message: msg, status: res.status } }))
      if (!window.location.hash.startsWith('#/login')) {
        window.location.hash = '#/login'
      }
      const blockedErr = new Error(msg)
      blockedErr.status = res.status
      blockedErr.blocked = true
      throw blockedErr
    }
    if (res.status === 401 && !path.startsWith('/api/auth/login') && !path.startsWith('/api/auth/register')) {
      localStorage.removeItem('netpivot.token')
      localStorage.removeItem('netpivot.user')
      window.dispatchEvent(new CustomEvent('netpivot:unauthorized'))
      if (!window.location.hash.startsWith('#/login')) {
        window.location.hash = '#/login'
      }
    }
    const err = new Error(msg)
    err.status = res.status
    throw err
  }
  const ct = res.headers.get('content-type') || ''
  if (ct.includes('application/json')) return res.json()
  return res.text()
}

export const get = (path) => api(path)
export const post = (path, body = {}) => api(path, { method: 'POST', body })
export const put = (path, body = {}) => api(path, { method: 'PUT', body })
export const del = (path) => api(path, { method: 'DELETE' })

export function qs(params) {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(params || {})) {
    if (v !== undefined && v !== null && v !== '') p.append(k, v)
  }
  const s = p.toString()
  return s ? `?${s}` : ''
}

// 读取文本文件并自动识别编码：Windows 下 Excel 导出的 CSV 常为 GBK/ANSI，直接按 UTF-8 读取会乱码
export async function readTextFileAuto(file) {
  const buf = await file.arrayBuffer()
  const bytes = new Uint8Array(buf)
  if (bytes.length >= 2 && bytes[0] === 0xff && bytes[1] === 0xfe) {
    return new TextDecoder('utf-16le').decode(buf).replace(/^\ufeff/, '')
  }
  if (bytes.length >= 2 && bytes[0] === 0xfe && bytes[1] === 0xff) {
    try {
      return new TextDecoder('utf-16be').decode(buf).replace(/^\ufeff/, '')
    } catch {
      /* 浏览器不支持 utf-16be 时回退正常流程 */
    }
  }
  try {
    return new TextDecoder('utf-8', { fatal: true }).decode(buf).replace(/^\ufeff/, '')
  } catch {
    for (const enc of ['gb18030', 'gbk', 'big5']) {
      try {
        const text = new TextDecoder(enc, { fatal: true }).decode(buf).replace(/^\ufeff/, '')
        if (!text.includes('\ufffd')) return text
      } catch {
        /* 尝试下一种编码 */
      }
    }
    return new TextDecoder('utf-8').decode(buf).replace(/^\ufeff/, '')
  }
}

// 端口名展示缩写（与后端 display_port 保持一致的常用前缀）
const PORT_ABBREV = [
  ['HundredGigabitEthernet', 'HGE'],
  ['HundredGigE', 'HGE'],
  ['Ten-GigabitEthernet', 'XGE'],
  ['XGigabitEthernet', 'XGE'],
  ['TenGigabitEthernet', 'XGE'],
  ['FortyGigabitEthernet', 'FGE'],
  ['FortyGigE', 'FGE'],
  ['TwentyFiveGigE', '25GE'],
  ['GigabitEthernet', 'GE'],
  ['FastEthernet', 'FE'],
  ['Ethernet', 'Eth'],
  ['Bridge-Aggregation', 'BAGG'],
  ['Eth-Trunk', 'Eth-Trunk'],
  ['Port-Channel', 'Po'],
  ['Vlan-interface', 'Vlan'],
  ['Vlanif', 'Vlan'],
  ['LoopBack', 'Lo'],
  ['InLoopBack', 'InLo'],
  ['100GE', 'HGE'],
  ['40GE', 'FGE'],
  ['10GE', 'XGE'],
  // 厂商简写统一为标准缩写展示（长名前缀已排在前面优先匹配）
  ['Twe', '25GE'],
  ['Hu', 'HGE'],
  ['Fo', 'FGE'],
  ['Fa', 'FE'],
  ['Vl', 'Vlan'],
  ['xgei_', 'XGE'],
  ['gei_', 'GE'],
  ['fei_', 'FE'],
  ['Gi', 'GE'],
  ['Te', 'XGE'],
]

export function shortPort(name) {
  if (!name) return ''
  const s = String(name).trim()
  const low = s.toLowerCase()
  for (const [full, abbr] of PORT_ABBREV) {
    if (low.startsWith(full.toLowerCase())) {
      return abbr + s.slice(full.length)
    }
  }
  return s
}

export const ROLE_COLORS = {
  core: '#ff6b6b',
  router: '#ffd43b',
  firewall: '#ff8787',
  aggregation: '#4dabf7',
  server: '#69db7c',
  access: '#adb5bd',
  unknown: '#dee2e6',
  terminal: '#0ea5e9',
}

export const ROLE_LABELS = {
  core: '核心',
  router: '路由',
  firewall: '防火墙',
  aggregation: '汇聚',
  access: '接入',
  server: '服务器',
  unknown: '未知',
  terminal: '终端',
}
