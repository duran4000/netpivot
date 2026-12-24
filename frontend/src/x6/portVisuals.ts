import { shortPort } from '../api'
import {
  DEV_HEADER_H,
  DEV_HEADER_Y,
  type DevicePortSpec,
  type DeviceSpec,
  type LinkSpec,
  type PortState,
} from './portTopology'

export const ROLE_TEXT: Record<string, string> = {
  core: '核心',
  router: '路由',
  firewall: '防火墙',
  aggregation: '汇聚',
  server: '服务器',
  access: '接入',
  terminal: '终端',
  unknown: '未知',
}

export const STATE_TEXT: Record<PortState, string> = {
  up: 'UP',
  down: 'DOWN',
  unknown: '未知',
  blocking: 'STP 阻塞',
  warn: '高负载/错包',
}

export const PORT_STATE_COLOR: Record<PortState, string> = {
  up: '#22c55e',
  down: '#94a3b8',
  unknown: '#f59e0b',
  blocking: '#f97316',
  warn: '#ef4444',
}

export const PORT_GROUP = {
  position: { name: 'absolute', args: {} },
  markup: [{ tagName: 'circle', selector: 'portBody' }],
  attrs: {
    portBody: {
      r: 4.5,
      magnet: false,
      stroke: '#ffffff',
      strokeWidth: 1.4,
    },
  },
  zIndex: 30,
}

export function portTooltip(spec: DeviceSpec, p: DevicePortSpec): string {
  const parts: string[] = [`${spec.label} ${p.name} · ${STATE_TEXT[p.state]}`]
  if (p.speed) parts.push(p.speed)
  if (p.description) parts.push(p.description)
  if (p.neighbor?.device) {
    const remote = p.neighbor.interface ? ` ${shortPort(p.neighbor.interface)}` : ''
    parts.push(`对端 ${p.neighbor.device}${remote}`)
  } else if (p.synthetic) {
    parts.push('端口快照未采集')
  }
  if (p.terminalCount > 0) parts.push(`终端 ${p.terminalCount}`)
  if (p.inErrors || p.outErrors) parts.push(`错包 ${p.inErrors}/${p.outErrors}`)
  if (Math.max(p.inUtil, p.outUtil) >= 80) parts.push(`利用率 ${Math.max(p.inUtil, p.outUtil).toFixed(0)}%`)
  return parts.join(' · ')
}

export function splitPortLabel(shortName: string): { prefix: string; num: string } {
  const s = (shortName || '').trim()
  const m = s.match(/^([A-Za-z][A-Za-z\-]*)\s*(.*)$/)
  if (m && m[2]) return { prefix: m[1], num: m[2] }
  return { prefix: '', num: s }
}

export function buildDeviceDom(spec: DeviceSpec): HTMLElement {
  const hasPorts = spec.ports.length > 0
  const root = document.createElement('div')
  root.className = [
    'np-device',
    `role-${spec.role || 'unknown'}`,
    spec.managed ? 'is-managed' : 'is-unmanaged',
    hasPorts ? '' : 'is-compact',
  ].filter(Boolean).join(' ')
  root.dataset.nodeId = spec.id

  const head = document.createElement('div')
  head.className = 'np-dev-head'
  if (hasPorts) {
    head.style.top = `${DEV_HEADER_Y}px`
    head.style.height = `${DEV_HEADER_H}px`
  }

  const row1 = document.createElement('div')
  row1.className = 'np-dev-title-row'
  const dot = document.createElement('span')
  dot.className = 'np-dev-dot'
  const name = document.createElement('span')
  name.className = 'np-dev-name'
  name.textContent = spec.label
  name.title = [spec.label, spec.ip].filter(Boolean).join(' · ')
  row1.append(dot, name)

  const row2 = document.createElement('div')
  row2.className = 'np-dev-sub'
  const ip = document.createElement('span')
  ip.className = 'np-dev-ip'
  ip.textContent = spec.ip || '-'
  const role = document.createElement('span')
  role.className = 'np-dev-role'
  role.textContent = ROLE_TEXT[spec.role] || spec.role || '未知'
  row2.append(ip, role)
  if (!spec.managed) {
    const tag = document.createElement('span')
    tag.className = 'np-dev-tag'
    tag.textContent = '未纳管'
    row2.append(tag)
  }
  if (hasPorts && spec.counts.hidden > 0) {
    const hidden = document.createElement('span')
    hidden.className = 'np-dev-hidden'
    hidden.textContent = `+${spec.counts.hidden}口`
    hidden.title = `另有 ${spec.counts.hidden} 个端口未显示，可在右侧详情查看`
    row2.append(hidden)
  }
  head.append(row1, row2)
  root.append(head)

  for (const p of spec.ports) {
    const { prefix, num } = splitPortLabel(p.short)
    const slot = document.createElement('div')
    slot.className = [
      'np-port-slot',
      `state-${p.state}`,
      p.linked ? 'is-linked' : '',
      prefix ? '' : 'no-prefix',
      `row-${p.row}`,
    ].filter(Boolean).join(' ')
    slot.style.left = `${p.cellX}px`
    slot.style.top = `${p.cellY}px`
    slot.dataset.key = p.key
    slot.title = portTooltip(spec, p)
    if (prefix) {
      const pre = document.createElement('span')
      pre.className = 'np-port-prefix'
      pre.textContent = prefix
      slot.append(pre)
    }
    const numEl = document.createElement('span')
    numEl.className = 'np-port-num'
    numEl.textContent = num
    slot.append(numEl)
    root.append(slot)
  }
  return root
}

export function buildPorts(spec: DeviceSpec) {
  return {
    groups: { port: PORT_GROUP },
    items: spec.ports.map((p) => ({
      id: p.portId,
      group: 'port',
      args: { x: p.x, y: p.y },
      attrs: {
        portBody: {
          fill: PORT_STATE_COLOR[p.state],
          r: p.linked ? 5.2 : 4.2,
          stroke: p.linked ? '#2563eb' : '#ffffff',
          strokeWidth: p.linked ? 1.8 : 1.3,
          magnet: false,
        },
      },
    })),
  }
}

export function buildEdgeAttrs(link: LinkSpec) {
  const stroke = link.manual
    ? (link.linkType === 'manual' ? '#0ea5e9' : '#8b5cf6')
    : (link.mutual ? '#64748b' : '#d97706')
  const line: Record<string, unknown> = {
    fill: 'none',
    stroke,
    strokeWidth: 1.4,
    strokeLinejoin: 'round',
    strokeLinecap: 'round',
    targetMarker: null,
    sourceMarker: null,
  }
  if (!link.mutual || link.manual) line.strokeDasharray = '5 4'
  return {
    // X6 默认边形状通过 groupSelector=lines 的 connection 属性计算 SVG path 的 d
    lines: { connection: true, strokeLinejoin: 'round' },
    wrap: { stroke: 'transparent', strokeWidth: 12, fill: 'none' },
    line,
  }
}
