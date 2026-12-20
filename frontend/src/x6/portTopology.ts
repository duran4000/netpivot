/** 端口级拓扑数据转换：把 LLDP 拓扑图 + 端口墙数据映射为 X6 设备节点 / 端口 / 链路。 */
import dagre from '@dagrejs/dagre'
import { shortPort } from '../api'

export interface TopoNode {
  id: string
  label: string
  ip: string
  vendor?: string
  model?: string
  role: string
  managed: boolean
  degree?: number
  color?: string
}

export interface TopoEdge {
  id: string
  source: string
  target: string
  sourcePort: string
  targetPort: string
  mutual?: boolean
  aggregated?: boolean
  parallelIndex?: number
  parallelCount?: number
  manual?: boolean
  kind?: string
  linkType?: string
  manualId?: number
  transportLabel?: string
  circuitNo?: string
  transportDesc?: string
  bandwidth?: string
  remark?: string
}

export interface TopoGraph {
  network?: string
  nodes: TopoNode[]
  edges: TopoEdge[]
  stats?: Record<string, unknown>
}

export interface WallPort {
  name: string
  canon?: string
  id?: string
  kind?: string
  logical?: boolean
  status?: string
  phy_status?: string
  proto_status?: string
  speed?: string
  description?: string
  in_util?: number
  out_util?: number
  in_errors?: number
  out_errors?: number
  stp_blocking?: boolean
  neighbor?: { device?: string; ip?: string; interface?: string; chassis?: string } | null
  terminal_count?: number
  terminals?: Array<Record<string, unknown>>
}

export interface WallDevice {
  network?: string
  device_ip: string
  hostname?: string
  vendor?: string
  model?: string
  ports?: WallPort[]
  logical_ports?: WallPort[]
  counts?: Record<string, number>
}

export interface WallData {
  network?: string
  devices?: WallDevice[]
  totals?: Record<string, number>
}

export type PortState = 'up' | 'down' | 'unknown' | 'blocking' | 'warn'

export interface DevicePortSpec {
  portId: string
  key: string
  name: string
  short: string
  state: PortState
  rawStatus: string
  speed: string
  description: string
  linked: boolean
  synthetic: boolean
  inUtil: number
  outUtil: number
  inErrors: number
  outErrors: number
  stpBlocking: boolean
  terminalCount: number
  neighbor: WallPort['neighbor']
  row: 'top' | 'bottom'
  /** 所在列（0 起），用于错开同排端口的引出长度 */
  col: number
  /** 端口锚点在节点内的坐标（X6 port absolute 布局），位于端口格靠外侧的边缘 */
  x: number
  y: number
  cellX: number
  cellY: number
}

export interface PortCounts {
  total: number
  shown: number
  hidden: number
  up: number
  down: number
  warn: number
  linked: number
}

export interface DeviceSpec {
  id: string
  label: string
  ip: string
  vendor: string
  model: string
  role: string
  managed: boolean
  degree: number
  width: number
  height: number
  ports: DevicePortSpec[]
  portMap: Record<string, string>
  portByKey: Record<string, DevicePortSpec>
  counts: PortCounts
  hasWall: boolean
}

export interface LinkSpec {
  id: string
  source: string
  target: string
  sourcePortId: string | null
  targetPortId: string | null
  sourcePortName: string
  targetPortName: string
  sourcePortKey: string
  targetPortKey: string
  /** 端口所在行：连线必须从该行的外侧边缘垂直引出 */
  sourceRow: 'top' | 'bottom' | ''
  targetRow: 'top' | 'bottom' | ''
  sourceCol: number
  targetCol: number
  /** 链路序号：用于给走线通道分配错开的子通道，避免不同链路重叠成一条线 */
  routeSeed: number
  mutual: boolean
  aggregated: boolean
  parallelCount: number
  manual?: boolean
  linkType?: string
  manualId?: number
  transportLabel?: string
  circuitNo?: string
  transportDesc?: string
  bandwidth?: string
  remark?: string
  raw: TopoEdge
}

export interface TopologyModel {
  devices: DeviceSpec[]
  deviceMap: Record<string, DeviceSpec>
  links: LinkSpec[]
}

/** 与后端 core/normalizer.py 保持一致的接口名归一化规则 */
const IFACE_PREFIX_RULES: Array<[string, string]> = [
  ['hundredgigabitethernet', 'hge'],
  ['hundredgige', 'hge'],
  ['hundredgig', 'hge'],
  ['tengigabitethernet', 'xge'],
  ['ten-gigabitethernet', 'xge'],
  ['tengige', 'xge'],
  ['xgigabitethernet', 'xge'],
  ['fortygigabitethernet', 'fge'],
  ['fortygige', 'fge'],
  ['twentyfivegigabitethernet', '25ge'],
  ['twentyfivegige', '25ge'],
  ['gigabitethernet', 'ge'],
  ['fastethernet', 'fe'],
  ['ethernet', 'eth'],
  ['bridge-aggregation', 'bagg'],
  ['eth-trunk', 'eth-trunk'],
  ['port-channel', 'po'],
  ['vlan-interface', 'vlan'],
  ['vlanif', 'vlan'],
  ['tunnel', 'tunnel'],
  ['tun', 'tunnel'],
  ['dialer', 'dialer'],
  ['dia', 'dialer'],
  ['cellular', 'cellular'],
  ['cell', 'cellular'],
  ['loopback', 'lo'],
  ['inloopback', 'inlo'],
  ['null', 'null'],
  ['twe', '25ge'],
  ['hu', 'hge'],
  ['fo', 'fge'],
  ['fa', 'fe'],
  ['vl', 'vlan'],
  ['xgei_', 'xge'],
  ['gei_', 'ge'],
  ['fei_', 'fe'],
  ['gi', 'ge'],
  ['te', 'xge'],
]

const IFACE_NUM_RULES: Array<[string, string]> = [
  ['100ge', 'hge'],
  ['40ge', 'fge'],
  ['25ge', '25ge'],
  ['10ge', 'xge'],
]

export function normalizeIfName(name: string): string {
  if (!name) return ''
  const s = String(name).trim().replace(/\s+/g, '').toLowerCase()
  for (const [prefix, repl] of IFACE_PREFIX_RULES) {
    if (s.startsWith(prefix)) return repl + s.slice(prefix.length)
  }
  for (const [prefix, repl] of IFACE_NUM_RULES) {
    if (s.startsWith(prefix)) return repl + s.slice(prefix.length)
  }
  return s
}

function normalizeDeviceName(name: string): string {
  if (!name) return ''
  let s = String(name).trim().replace(/^["']|["']$/g, '').replace(/\s+/g, '').replace(/\.+$/, '')
  const low = s.toLowerCase()
  if (low.includes('.') && !/^\d+\.\d+\.\d+\.\d+$/.test(low)) s = low.split('.')[0]
  return s.toLowerCase()
}

function naturalCompare(a: string, b: string): number {
  const ka = (a || '').match(/\d+|\D+/g) || []
  const kb = (b || '').match(/\d+|\D+/g) || []
  const len = Math.max(ka.length, kb.length)
  for (let i = 0; i < len; i += 1) {
    const x = ka[i]
    const y = kb[i]
    if (x === undefined) return -1
    if (y === undefined) return 1
    const nx = /^\d+$/.test(x)
    const ny = /^\d+$/.test(y)
    if (nx && ny) {
      const d = Number(x) - Number(y)
      if (d !== 0) return d
    } else if (x !== y) {
      return x < y ? -1 : 1
    }
  }
  return 0
}

/** 设备节点几何：端口固定为最多两行（上行 / 下行），端口锚点落在端口格外侧边缘 */
export const DEV_NODE_COMPACT_W = 236
export const DEV_NODE_COMPACT_H = 56
export const PORT_CELL_W = 48
export const PORT_CELL_H = 30
export const PORT_GAP_X = 4
export const PORT_PAD_X = 8
export const PORT_TOP_Y = 4
export const DEV_HEADER_Y = PORT_TOP_Y + PORT_CELL_H + 2
export const DEV_HEADER_H = 34
export const PORT_BOTTOM_Y = DEV_HEADER_Y + DEV_HEADER_H + 2
export const DEV_NODE_2ROW_H = PORT_BOTTOM_Y + PORT_CELL_H + 4
export const DEV_NODE_1ROW_H = DEV_HEADER_Y + DEV_HEADER_H + 4
/** 每行最少 / 最多端口列数：保证卡片不至于过窄或过宽（链路端口过多时会突破上限以全部展示） */
const PORT_COLS_MIN = 4
const PORT_COLS_MAX = 10

function portState(p: {
  status?: string
  stp_blocking?: boolean
  in_util?: number
  out_util?: number
  in_errors?: number
  out_errors?: number
}): PortState {
  const maxUtil = Math.max(Number(p.in_util) || 0, Number(p.out_util) || 0)
  const errs = (Number(p.in_errors) || 0) + (Number(p.out_errors) || 0)
  if (p.stp_blocking) return 'blocking'
  if (p.status === 'up') return maxUtil >= 80 || errs > 0 ? 'warn' : 'up'
  if (p.status === 'down') return 'down'
  return 'unknown'
}

interface PortDraft {
  key: string
  name: string
  status: string
  speed: string
  description: string
  inUtil: number
  outUtil: number
  inErrors: number
  outErrors: number
  stpBlocking: boolean
  terminalCount: number
  neighbor: WallPort['neighbor']
  synthetic: boolean
  linked: boolean
}

export function buildTopologyModel(
  graph: TopoGraph | null | undefined,
  wall: WallData | null | undefined,
): TopologyModel {
  const nodes = graph?.nodes || []
  const edges = graph?.edges || []

  const wallByIp = new Map<string, WallDevice>()
  const wallByHost = new Map<string, WallDevice>()
  for (const d of wall?.devices || []) {
    if (d.device_ip) wallByIp.set(String(d.device_ip).trim(), d)
    if (d.hostname) wallByHost.set(normalizeDeviceName(d.hostname), d)
  }

  // 每条链路引用的端口：nodeId -> (归一化端口名 -> 原始完整端口名)
  const linkedRefs = new Map<string, Map<string, string>>()
  const addLinked = (nodeId: string, portName: string) => {
    const key = normalizeIfName(portName)
    if (!key) return
    if (!linkedRefs.has(nodeId)) linkedRefs.set(nodeId, new Map())
    const map = linkedRefs.get(nodeId)!
    const prev = map.get(key) || ''
    if (!prev || (portName || '').length > prev.length) map.set(key, String(portName || '').trim())
  }
  for (const e of edges) {
    addLinked(e.source, e.sourcePort || '')
    addLinked(e.target, e.targetPort || '')
  }

  const deviceMap: Record<string, DeviceSpec> = {}
  const devices: DeviceSpec[] = []

  for (const n of nodes) {
    const wallDev = wallByIp.get(String(n.ip || '').trim())
      || wallByHost.get(normalizeDeviceName(n.label || ''))
    const linked = linkedRefs.get(n.id) || new Map<string, string>()
    const keyed = new Map<string, PortDraft>()

    for (const p of wallDev?.ports || []) {
      if (p.logical || p.kind === 'logical') continue
      const key = normalizeIfName(p.name || p.canon || '')
      if (!key || keyed.has(key)) continue
      keyed.set(key, {
        key,
        name: String(p.name || p.canon || '').trim(),
        status: p.status || 'unknown',
        speed: p.speed || '',
        description: p.description || '',
        inUtil: Number(p.in_util) || 0,
        outUtil: Number(p.out_util) || 0,
        inErrors: Number(p.in_errors) || 0,
        outErrors: Number(p.out_errors) || 0,
        stpBlocking: Boolean(p.stp_blocking),
        terminalCount: Number(p.terminal_count) || 0,
        neighbor: p.neighbor || null,
        synthetic: false,
        linked: false,
      })
    }

    for (const [key, name] of linked.entries()) {
      const hit = keyed.get(key)
      if (hit) {
        hit.linked = true
        if (name.length > hit.name.length) hit.name = name
      } else {
        // 端口快照里没有该接口（如未采集接口表），仍然为链路生成端口锚点
        keyed.set(key, {
          key,
          name: name || key,
          status: 'unknown',
          speed: '',
          description: '',
          inUtil: 0,
          outUtil: 0,
          inErrors: 0,
          outErrors: 0,
          stpBlocking: false,
          terminalCount: 0,
          neighbor: null,
          synthetic: true,
          linked: true,
        })
      }
    }

    const all = Array.from(keyed.values()).sort((a, b) => naturalCompare(a.key, b.key))
    const totalKnown = all.length

    // 端口最多两行：优先展示所有有链路的端口，剩余名额按自然顺序补其他物理端口
    const linkedList = all.filter((p) => p.linked)
    const linkedCount = linkedList.length
    let cols = Math.max(PORT_COLS_MIN, Math.min(PORT_COLS_MAX, Math.ceil(Math.max(linkedCount, 8) / 2)))
    let capacity = cols * 2
    if (linkedCount > capacity) {
      cols = Math.ceil(linkedCount / 2)
      capacity = cols * 2
    }
    const keepKeys = new Set<string>(linkedList.map((p) => p.key))
    let extraSlots = Math.max(0, capacity - linkedCount)
    for (const p of all) {
      if (extraSlots <= 0) break
      if (keepKeys.has(p.key)) continue
      keepKeys.add(p.key)
      extraSlots -= 1
    }
    const shown = all.filter((p) => keepKeys.has(p.key))
    const hasPorts = shown.length > 0
    const topCount = Math.ceil(shown.length / 2)
    const hasBottom = shown.length > topCount
    const width = hasPorts
      ? PORT_PAD_X * 2 + cols * PORT_CELL_W + (cols - 1) * PORT_GAP_X
      : DEV_NODE_COMPACT_W
    const height = hasPorts
      ? (hasBottom ? DEV_NODE_2ROW_H : DEV_NODE_1ROW_H)
      : DEV_NODE_COMPACT_H

    const ports: DevicePortSpec[] = []
    const portMap: Record<string, string> = {}
    const portByKey: Record<string, DevicePortSpec> = {}
    let up = 0
    let down = 0
    let warn = 0
    let linkedShown = 0

    shown.forEach((p, i) => {
      const isTop = i < topCount
      const col = isTop ? i : i - topCount
      const cellX = PORT_PAD_X + col * (PORT_CELL_W + PORT_GAP_X)
      const cellY = isTop ? PORT_TOP_Y : PORT_BOTTOM_Y
      const centerX = cellX + PORT_CELL_W / 2
      // 端口锚点落在设备卡片上下边界线上，便于外部正交路由器把引脚当作边界点处理
      const anchorY = isTop ? 0 : height
      const state = portState({
        status: p.status,
        stp_blocking: p.stpBlocking,
        in_util: p.inUtil,
        out_util: p.outUtil,
        in_errors: p.inErrors,
        out_errors: p.outErrors,
      })
      if (state === 'up') up += 1
      else if (state === 'down') down += 1
      else if (state === 'warn' || state === 'blocking') warn += 1
      if (p.linked) linkedShown += 1
      const portId = `p${i}`
      const short = shortPort(p.name || p.key)
      const spec: DevicePortSpec = {
        portId,
        key: p.key,
        name: p.name || p.key,
        short,
        state,
        rawStatus: p.status,
        speed: p.speed,
        description: p.description,
        linked: p.linked,
        synthetic: p.synthetic,
        inUtil: p.inUtil,
        outUtil: p.outUtil,
        inErrors: p.inErrors,
        outErrors: p.outErrors,
        stpBlocking: p.stpBlocking,
        terminalCount: p.terminalCount,
        neighbor: p.neighbor || null,
        row: isTop ? 'top' : 'bottom',
        col,
        x: centerX,
        y: anchorY,
        cellX,
        cellY,
      }
      ports.push(spec)
      portMap[spec.key] = portId
      portByKey[spec.key] = spec
    })

    const spec: DeviceSpec = {
      id: n.id,
      label: n.label || n.ip || n.id,
      ip: n.ip || '',
      vendor: n.vendor || '',
      model: n.model || '',
      role: n.role || 'unknown',
      managed: Boolean(n.managed),
      degree: Number(n.degree) || 0,
      width,
      height,
      ports,
      portMap,
      portByKey,
      counts: {
        total: totalKnown,
        shown: ports.length,
        hidden: Math.max(0, totalKnown - ports.length),
        up,
        down,
        warn,
        linked: linkedShown,
      },
      hasWall: Boolean(wallDev),
    }
    deviceMap[spec.id] = spec
    devices.push(spec)
  }

  const links: LinkSpec[] = []
  for (const e of edges) {
    const src = deviceMap[e.source]
    const dst = deviceMap[e.target]
    if (!src || !dst) continue
    const srcKey = normalizeIfName(e.sourcePort || '')
    const dstKey = normalizeIfName(e.targetPort || '')
    links.push({
      id: e.id,
      source: e.source,
      target: e.target,
      sourcePortId: srcKey ? src.portMap[srcKey] ?? null : null,
      targetPortId: dstKey ? dst.portMap[dstKey] ?? null : null,
      sourcePortName: e.sourcePort || '',
      targetPortName: e.targetPort || '',
      sourcePortKey: srcKey,
      targetPortKey: dstKey,
      sourceRow: srcKey ? (src.portByKey[srcKey]?.row || '') : '',
      targetRow: dstKey ? (dst.portByKey[dstKey]?.row || '') : '',
      sourceCol: srcKey ? (src.portByKey[srcKey]?.col ?? 0) : 0,
      targetCol: dstKey ? (dst.portByKey[dstKey]?.col ?? 0) : 0,
      routeSeed: links.length,
      mutual: Boolean(e.mutual),
      aggregated: Boolean(e.aggregated),
      parallelCount: Number(e.parallelCount) || 1,
      manual: Boolean(e.manual),
      linkType: e.linkType || (e.manual ? 'transit' : ''),
      manualId: e.manualId,
      transportLabel: e.transportLabel || '',
      circuitNo: e.circuitNo || '',
      transportDesc: e.transportDesc || '',
      bandwidth: e.bandwidth || '',
      remark: e.remark || '',
      raw: e,
    })
  }

  return { devices, deviceMap, links }
}

export interface PositionMap {
  [id: string]: { x: number; y: number }
}

interface TreeNeighbor {
  other: string
  row: 'top' | 'bottom' | ''
  col: number
}

/**
 * 端口驱动的树形布局（适用于核心-汇聚-接入这类树/森林拓扑）：
 * 邻居放在父节点的上方还是下方，由父节点该链路所用端口所在的行决定；
 * 同一侧的邻居按端口列号从左到右排列，使连线扇出顺序与端口顺序一致，避免交叉。
 * 若组件存在环、层级交叉或布局后节点重叠，则返回 null 交回 dagre 处理。
 */
function portTreeLayout(devices: DeviceSpec[], links: LinkSpec[]): PositionMap | null {
  if (!devices.length) return null
  const byId = new Map(devices.map((d) => [d.id, d]))
  const GAP_X = 36
  const GAP_Y = 92
  const MAX_ROW_W = 2200

  const roleWeight = (role: string) => {
    if (role === 'core') return 4
    if (role === 'aggregation') return 3
    if (role === 'router' || role === 'firewall') return 2
    return 1
  }
  const labelOf = (id: string) => String(byId.get(id)?.label || id)
  const pairKey = (a: string, b: string) => (a < b ? `${a}|${b}` : `${b}|${a}`)

  // 同一对设备合并为一条布局边，记录原始链路用于后续端口朝向与列序计算
  const pairLinks = new Map<string, LinkSpec[]>()
  for (const l of links) {
    if (!byId.has(l.source) || !byId.has(l.target) || l.source === l.target) continue
    const key = pairKey(l.source, l.target)
    if (!pairLinks.has(key)) pairLinks.set(key, [])
    pairLinks.get(key)!.push(l)
  }
  const nbrs = new Map<string, string[]>()
  for (const d of devices) nbrs.set(d.id, [])
  for (const key of pairLinks.keys()) {
    const [a, b] = key.split('|')
    if (!nbrs.get(a)!.includes(b)) nbrs.get(a)!.push(b)
    if (!nbrs.get(b)!.includes(a)) nbrs.get(b)!.push(a)
  }

  // 连通分量、根节点与 BFS 层级（用于决定链路两端端口所在行）
  const visited = new Set<string>()
  const components: string[][] = []
  for (const d of devices) {
    if (visited.has(d.id)) continue
    const stack = [d.id]
    visited.add(d.id)
    const comp: string[] = []
    while (stack.length) {
      const id = stack.pop()!
      comp.push(id)
      for (const nb of nbrs.get(id) || []) {
        if (!visited.has(nb)) {
          visited.add(nb)
          stack.push(nb)
        }
      }
    }
    components.push(comp)
  }

  const depth = new Map<string, number>()
  const parent = new Map<string, string | null>()
  const children = new Map<string, string[]>()
  const roots: string[] = []
  for (const comp of components) {
    const root = comp
      .slice()
      .sort((a, b) => {
        const da = byId.get(a)!
        const db = byId.get(b)!
        const ma = (da.managed ? 1 : 0) - (db.managed ? 1 : 0)
        if (ma !== 0) return -ma
        const ra = roleWeight(da.role) - roleWeight(db.role)
        if (ra !== 0) return -ra
        const dega = (nbrs.get(a) || []).length
        const degb = (nbrs.get(b) || []).length
        if (degb !== dega) return degb - dega
        return naturalCompare(labelOf(a), labelOf(b))
      })[0]
    roots.push(root)
    parent.set(root, null)
    depth.set(root, 0)
    children.set(root, [])
    const queue = [root]
    while (queue.length) {
      const cur = queue.shift()!
      for (const nb of nbrs.get(cur) || []) {
        if (parent.has(nb)) continue
        parent.set(nb, cur)
        depth.set(nb, (depth.get(cur) || 0) + 1)
        children.set(nb, [])
        children.get(cur)!.push(nb)
        queue.push(nb)
      }
    }
  }

  // 两遍法第一步：按层级重新分配端口行，父节点链路端口放底排、子节点端口放顶排，
  // 这样所有父子链路都从父卡片下沿引出、进入子卡片上沿，避免绕卡片大回环。
  const forced = new Map<string, Map<string, 'top' | 'bottom'>>()
  const forceRow = (id: string, portKey: string, row: 'top' | 'bottom') => {
    if (!id || !portKey) return
    if (!forced.has(id)) forced.set(id, new Map())
    forced.get(id)!.set(portKey, row)
  }
  for (const l of links) {
    const dS = depth.get(l.source)
    const dT = depth.get(l.target)
    if (dS === undefined || dT === undefined || l.source === l.target) continue
    if (dS < dT) {
      forceRow(l.source, l.sourcePortKey, 'bottom')
      forceRow(l.target, l.targetPortKey, 'top')
    } else if (dT < dS) {
      forceRow(l.source, l.sourcePortKey, 'top')
      forceRow(l.target, l.targetPortKey, 'bottom')
    }
  }
  for (const d of devices) {
    if (!d.ports.length) continue
    const fm = forced.get(d.id) || new Map<string, 'top' | 'bottom'>()
    const top: DevicePortSpec[] = []
    const bottom: DevicePortSpec[] = []
    const rest: DevicePortSpec[] = []
    for (const p of d.ports) {
      const f = fm.get(p.key)
      if (f === 'top') top.push(p)
      else if (f === 'bottom') bottom.push(p)
      else rest.push(p)
    }
    for (const p of rest) {
      if (top.length <= bottom.length) top.push(p)
      else bottom.push(p)
    }
    top.sort((a, b) => naturalCompare(a.key, b.key))
    bottom.sort((a, b) => naturalCompare(a.key, b.key))
    const cols = Math.max(top.length, bottom.length, 1)
    const hasBottom = bottom.length > 0
    const width = PORT_PAD_X * 2 + cols * PORT_CELL_W + (cols - 1) * PORT_GAP_X
    const height = hasBottom ? DEV_NODE_2ROW_H : DEV_NODE_1ROW_H
    d.width = width
    d.height = height
    const assign = (arr: DevicePortSpec[], row: 'top' | 'bottom') => {
      arr.forEach((p, col) => {
        const cellX = PORT_PAD_X + col * (PORT_CELL_W + PORT_GAP_X)
        const cellY = row === 'top' ? PORT_TOP_Y : PORT_BOTTOM_Y
        p.row = row
        p.col = col
        p.cellX = cellX
        p.cellY = cellY
        p.x = cellX + PORT_CELL_W / 2
        p.y = row === 'top' ? 0 : height
      })
    }
    assign(top, 'top')
    assign(bottom, 'bottom')
    d.ports = [...top, ...bottom]
  }
  for (const l of links) {
    const s = byId.get(l.source)
    const t = byId.get(l.target)
    if (!s || !t) continue
    const sp = l.sourcePortKey ? s.portByKey[l.sourcePortKey] : null
    const tp = l.targetPortKey ? t.portByKey[l.targetPortKey] : null
    l.sourceRow = sp ? sp.row : ''
    l.targetRow = tp ? tp.row : ''
    l.sourceCol = sp ? sp.col : 0
    l.targetCol = tp ? tp.col : 0
  }

  // 子节点按父节点上的端口列号从左到右排序，使扇出连线顺序与端口顺序一致、互不交叉
  const pairCol = new Map<string, number>()
  for (const [key, ls] of pairLinks.entries()) {
    const [a, b] = key.split('|')
    for (const [id, other] of [[a, b], [b, a]] as Array<[string, string]>) {
      const cols = ls.map((l) => (l.source === id ? l.sourceCol : l.targetCol))
      pairCol.set(`${id}>${other}`, cols.reduce((s, x) => s + x, 0) / Math.max(1, cols.length))
    }
  }
  for (const id of children.keys()) {
    children.get(id)!.sort((a, b) => {
      const ca = pairCol.get(`${id}>${a}`) ?? 0
      const cb = pairCol.get(`${id}>${b}`) ?? 0
      if (Math.abs(ca - cb) > 0.01) return ca - cb
      return naturalCompare(labelOf(a), labelOf(b))
    })
  }

  interface Block {
    id: string
    w: number
    h: number
    kids: Array<{ id: string; block: Block }>
    grid: boolean
    cols: number
    rowW: number
    rowH: number
    cellW: number
    cellH: number
  }
  const placed = new Map<string, { x: number; y: number }>()
  const compLayouts: Array<{ positions: Map<string, { x: number; y: number }>; w: number; h: number }> = []
  const measureCache = new Map<string, Block>()
  const measure = (id: string): Block => {
    const cached = measureCache.get(id)
    if (cached) return cached
    const d = byId.get(id)!
    const kidIds = children.get(id) || []
    if (!kidIds.length) {
      const b: Block = { id, w: d.width, h: d.height, kids: [], grid: false, cols: 1, rowW: d.width, rowH: 0, cellW: 0, cellH: 0 }
      measureCache.set(id, b)
      return b
    }
    const kids = kidIds.map((k) => ({ id: k, block: measure(k) }))
    const allLeaf = kidIds.every((k) => (children.get(k) || []).length === 0)
    const allUnmanaged = kidIds.every((k) => !byId.get(k)!.managed)
    const grid = allLeaf && kids.length > 3 && (allUnmanaged || kids.length > 8)
    let rowW = 0
    let rowH = 0
    let cols = kids.length
    let cellW = 0
    let cellH = 0
    if (grid) {
      cols = allUnmanaged ? (kids.length <= 8 ? 2 : 3) : Math.max(2, Math.ceil(Math.sqrt(kids.length)))
      cellW = Math.max(...kids.map((k) => k.block.w)) + GAP_X
      cellH = Math.max(...kids.map((k) => k.block.h)) + GAP_Y
      const rows = Math.ceil(kids.length / cols)
      rowW = cols * cellW - GAP_X
      rowH = rows * cellH - GAP_Y
    } else {
      rowW = kids.reduce((s, k) => s + k.block.w, 0) + GAP_X * Math.max(0, kids.length - 1)
      rowH = Math.max(...kids.map((k) => k.block.h))
    }
    const b: Block = { id, w: Math.max(d.width, rowW), h: d.height + GAP_Y + rowH, kids, grid, cols, rowW, rowH, cellW, cellH }
    measureCache.set(id, b)
    return b
  }
  const place = (id: string, left: number, top: number, out: Map<string, { x: number; y: number }>) => {
    const d = byId.get(id)!
    const m = measure(id)
    out.set(id, { x: Math.round(left + (m.w - d.width) / 2), y: Math.round(top) })
    if (!m.kids.length) return
    const blockTop = top + d.height + GAP_Y
    if (m.grid) {
      const gridLeft = left + (m.w - m.rowW) / 2
      m.kids.forEach((k, i) => {
        const r = Math.floor(i / m.cols)
        const c = i % m.cols
        const cx = gridLeft + c * m.cellW + (m.cellW - GAP_X - k.block.w) / 2
        const cy = blockTop + r * m.cellH + (m.cellH - GAP_Y - k.block.h) / 2
        place(k.id, cx, cy, out)
      })
    } else {
      let x = left + (m.w - m.rowW) / 2
      for (const k of m.kids) {
        place(k.id, x, blockTop + (m.rowH - k.block.h) / 2, out)
        x += k.block.w + GAP_X
      }
    }
  }
  for (const comp of components) {
    const root = roots[components.indexOf(comp)]
    const positions = new Map<string, { x: number; y: number }>()
    measure(root)
    place(root, 0, 0, positions)
    let minX = Infinity
    let minY = Infinity
    let maxX = -Infinity
    let maxY = -Infinity
    for (const [id, p] of positions.entries()) {
      const d = byId.get(id)!
      minX = Math.min(minX, p.x)
      minY = Math.min(minY, p.y)
      maxX = Math.max(maxX, p.x + d.width)
      maxY = Math.max(maxY, p.y + d.height)
    }
    compLayouts.push({
      positions: new Map([...positions.entries()].map(([id, p]) => [id, { x: p.x - minX, y: p.y - minY }])),
      w: maxX - minX,
      h: maxY - minY,
    })
  }

  // 组件按行紧凑打包，避免整图被拉成一条过长的横线
  compLayouts.sort((a, b) => b.w * b.h - a.w * a.h)
  const rows: Array<{ items: typeof compLayouts; w: number; h: number }> = []
  for (const cl of compLayouts) {
    let row = rows[rows.length - 1]
    if (!row || (row.items.length && row.w + 90 + cl.w > MAX_ROW_W)) {
      row = { items: [], w: 0, h: 0 }
      rows.push(row)
    }
    row.w += (row.items.length ? 90 : 0) + cl.w
    row.h = Math.max(row.h, cl.h)
    row.items.push(cl)
  }
  const totalW = Math.max(...rows.map((r) => r.w))
  let y = 0
  for (const row of rows) {
    let x = (totalW - row.w) / 2
    for (const cl of row.items) {
      for (const [id, p] of cl.positions.entries()) {
        placed.set(id, { x: Math.round(x + p.x + 32), y: Math.round(y + p.y + 32) })
      }
      x += cl.w + 90
    }
    y += row.h + 80
  }
  const out: PositionMap = {}
  for (const [id, p] of placed) out[id] = p
  return out
}

/** 自动布局入口：树/森林拓扑优先用端口驱动布局，其余回退 dagre */
export function layoutPositions(
  devices: DeviceSpec[],
  links: LinkSpec[],
  direction: 'TB' | 'LR' = 'TB',
): PositionMap {
  if (direction === 'TB' && devices.length <= 60) {
    const tree = portTreeLayout(devices, links)
    if (tree) return tree
  }
  return dagreLayout(devices, links, direction)
}

/** 基于 dagre 的设备级自动布局；每对设备只取一条边参与布局，避免并行链路放大权重 */
export function dagreLayout(
  devices: DeviceSpec[],
  links: LinkSpec[],
  direction: 'TB' | 'LR' = 'TB',
): PositionMap {
  const g = new dagre.graphlib.Graph({ multigraph: true })
  g.setGraph({
    rankdir: direction,
    // 留出更宽的走线通道，方便同一组链路在通道内错开成多条可区分的线
    nodesep: direction === 'TB' ? 84 : 64,
    ranksep: direction === 'TB' ? 108 : 136,
    marginx: 32,
    marginy: 32,
  })
  g.setDefaultEdgeLabel(() => ({}))
  const ids = new Set<string>()
  for (const d of devices) {
    g.setNode(d.id, { width: d.width, height: d.height })
    ids.add(d.id)
  }
  const seenPairs = new Set<string>()
  let idx = 0
  for (const l of links) {
    if (!ids.has(l.source) || !ids.has(l.target) || l.source === l.target) continue
    const pair = l.source < l.target ? `${l.source}|${l.target}` : `${l.target}|${l.source}`
    if (seenPairs.has(pair)) continue
    seenPairs.add(pair)
    g.setEdge(l.source, l.target, { minlen: 1, weight: 1 }, `e${idx}`)
    idx += 1
  }
  dagre.layout(g)
  const pos: PositionMap = {}
  for (const d of devices) {
    const n = g.node(d.id)
    if (!n) continue
    pos[d.id] = { x: Math.round(n.x - d.width / 2), y: Math.round(n.y - d.height / 2) }
  }
  return pos
}
