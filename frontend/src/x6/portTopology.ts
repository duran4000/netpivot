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
        // 与链路端口名保持同一归一化口径，避免端口排序/行分配匹配失败
        key: normalizeIfName(p.key),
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
    // 非网格子树按后代数量做左右均衡；根设备保持端口顺序，避免直连叶子被推到远端
    if (!grid && kids.length > 1 && (depth.get(id) ?? 0) > 0) {
      const sorted = [...kids].sort((a, b) => b.block.w - a.block.w)
      const left: typeof kids = []
      const right: typeof kids = []
      sorted.forEach((k, i) => { if (i % 2 === 0) right.push(k); else left.push(k) })
      kids.splice(0, kids.length, ...left.reverse(), ...right)
    }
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
  // 与设备拓扑一致：统一使用 dagre 分层布局，自动平衡宽高并让每层居中，减少线缆交叉
  return dagreLayout(devices, links, direction)
}

export interface TopoLayoutResult {
  positions: PositionMap
  routes: Record<string, Array<{ x: number; y: number }>>
}

/**
 * 端口拓扑布局：纵向使用按子树规模均衡的端口树布局，横向回退 dagre。
 * 返回节点位置；走线由组件按新位置统一规划。
 */
export async function layoutTopology(
  devices: DeviceSpec[],
  links: LinkSpec[],
  direction: 'TB' | 'LR' = 'TB',
): Promise<TopoLayoutResult> {
  if (!devices.length) return { positions: {}, routes: {} }
  if (direction !== 'TB') return { positions: dagreLayout(devices, links, direction), routes: {} }
  // 纵向优先使用“按子树规模均衡”的端口树布局，保证根与各子树左右对称
  const tree = portTreeLayout(devices, links)
  if (tree) {
    const peerX = new Map<string, number>()
    const byId = new Map(devices.map((d) => [d.id, d]))
    for (const l of links) {
      const s = byId.get(l.source)
      const t = byId.get(l.target)
      const sp = tree[l.source]
      const tp = tree[l.target]
      if (!s || !t || !sp || !tp) continue
      peerX.set(`${l.source}|${l.sourcePortKey}`, tp.x + t.width / 2)
      peerX.set(`${l.target}|${l.targetPortKey}`, sp.x + s.width / 2)
    }
    for (const d of devices) {
      const p = tree[d.id]
      if (!p || !d.ports.length) continue
      const mid = p.x + d.width / 2
      const sortByPeer = (arr: DevicePortSpec[]) => arr.slice().sort((a, b) =>
        (peerX.get(`${d.id}|${a.key}`) ?? mid) - (peerX.get(`${d.id}|${b.key}`) ?? mid))
      const top = sortByPeer(d.ports.filter((x) => x.row === 'top'))
      const bottom = sortByPeer(d.ports.filter((x) => x.row !== 'top'))
      if (top.length + bottom.length !== d.ports.length) continue
      const assign = (arr: DevicePortSpec[], row: 'top' | 'bottom') => {
        arr.forEach((x, col) => {
          x.col = col
          x.cellX = PORT_PAD_X + col * (PORT_CELL_W + PORT_GAP_X)
          x.cellY = row === 'top' ? PORT_TOP_Y : PORT_BOTTOM_Y
          x.x = x.cellX + PORT_CELL_W / 2
          x.y = row === 'top' ? 0 : d.height
        })
      }
      assign(top, 'top')
      assign(bottom, 'bottom')
      // 只有单个端口时按对端方向贴到设备左/右侧，避免右侧上联从左边引出
      const alignSingle = (arr: DevicePortSpec[]) => {
        if (arr.length !== 1) return
        const px = peerX.get(`${d.id}|${arr[0].key}`)
        if (px == null) return
        const center = p.x + d.width / 2
        if (px > center + 1) {
          arr[0].cellX = Math.max(0, d.width - PORT_CELL_W)
          arr[0].x = arr[0].cellX + PORT_CELL_W / 2
        } else if (px < center - 1) {
          arr[0].cellX = 0
          arr[0].x = PORT_CELL_W / 2
        }
      }
      alignSingle(top)
      alignSingle(bottom)
      d.ports = [...top, ...bottom]
    }
    for (const l of links) {
      const sp = byId.get(l.source)?.ports.find((x) => x.key === l.sourcePortKey)
      const tp = byId.get(l.target)?.ports.find((x) => x.key === l.targetPortKey)
      if (sp) l.sourceCol = sp.col
      if (tp) l.targetCol = tp.col
    }
    // 树布局偏宽时纵向拉开层间距；走线随后会按新位置重新规划
    return { positions: balanceAspect(devices, tree, 2.6), routes: {} }
  }
}

/**
 * 自适应拉开较短方向：端口设备节点较宽，树形布局容易变成很扁的一条，
 * 这里把行/列中心间距按比例放大，使整体接近正方形。
 */
export function balanceAspect(devices: DeviceSpec[], positions: PositionMap, maxStretch = 4): PositionMap {
  const recs = devices
    .map((d) => {
      const p = positions[d.id]
      return p ? { id: d.id, w: d.width, h: d.height, x: p.x, y: p.y } : null
    })
    .filter(Boolean) as Array<{ id: string; w: number; h: number; x: number; y: number }>
  if (recs.length < 2) return positions
  const minX = Math.min(...recs.map((r) => r.x))
  const minY = Math.min(...recs.map((r) => r.y))
  const maxX = Math.max(...recs.map((r) => r.x + r.w))
  const maxY = Math.max(...recs.map((r) => r.y + r.h))
  const W = Math.max(1, maxX - minX)
  const H = Math.max(1, maxY - minY)
  const ratio = W / H
  if (ratio >= 0.82 && ratio <= 1.22) return positions
  const out: PositionMap = { ...positions }
  if (W > H) {
    const centers = recs.map((r) => r.y + r.h / 2)
    const span = Math.max(...centers) - Math.min(...centers)
    const extra = H - span
    if (span <= 1) return positions
    const k = Math.min(maxStretch, Math.max(1, (W - extra) / span))
    if (k <= 1.01) return positions
    const center = (minY + maxY) / 2
    for (const r of recs) {
      const cy = r.y + r.h / 2
      out[r.id] = { x: r.x, y: Math.round(center + (cy - center) * k - r.h / 2) }
    }
    return out
  }
  const centers = recs.map((r) => r.x + r.w / 2)
  const span = Math.max(...centers) - Math.min(...centers)
  const extra = W - span
  if (span <= 1) return positions
  const k = Math.min(maxStretch, Math.max(1, (H - extra) / span))
  if (k <= 1.01) return positions
  const center = (minX + maxX) / 2
  for (const r of recs) {
    const cx = r.x + r.w / 2
    out[r.id] = { x: Math.round(center + (cx - center) * k - r.w / 2), y: r.y }
  }
  return out
}

/** 基于 dagre 的设备级自动布局：以根设备为起点分层，并自适应间距使整体接近正方形 */
/** 统一准备层次方向与端口行：以根设备分层，父设备链路端口放底排、子设备端口放顶排 */
function preparePortLayout(devices: DeviceSpec[], links: LinkSpec[]) {
  const byId = new Map(devices.map((d) => [d.id, d]))
  const adj = new Map<string, Set<string>>()
  const pairs = new Set<string>()
  const baseEdges: Array<[string, string]> = []
  for (const l of links) {
    if (!byId.has(l.source) || !byId.has(l.target) || l.source === l.target) continue
    const pair = l.source < l.target ? `${l.source}|${l.target}` : `${l.target}|${l.source}`
    if (pairs.has(pair)) continue
    pairs.add(pair)
    baseEdges.push([l.source, l.target])
    if (!adj.has(l.source)) adj.set(l.source, new Set())
    if (!adj.has(l.target)) adj.set(l.target, new Set())
    adj.get(l.source)!.add(l.target)
    adj.get(l.target)!.add(l.source)
  }
  const roleRank: Record<string, number> = { core: 4, router: 3, firewall: 3, aggregation: 2, server: 1, access: 1 }
  const root = [...devices].sort((a, b) => {
    const da = adj.get(a.id)?.size || 0
    const db = adj.get(b.id)?.size || 0
    if (da !== db) return db - da
    const ra = roleRank[a.role] || 0
    const rb = roleRank[b.role] || 0
    if (ra !== rb) return rb - ra
    return String(a.id).localeCompare(String(b.id))
  })[0]
  const depth = new Map<string, number>()
  if (root) {
    depth.set(root.id, 0)
    const queue = [root.id]
    while (queue.length) {
      const cur = queue.shift()!
      for (const nb of adj.get(cur) || []) {
        if (!depth.has(nb)) {
          depth.set(nb, (depth.get(cur) || 0) + 1)
          queue.push(nb)
        }
      }
    }
  }
  const orientedEdges = baseEdges.map(([a, b]) => {
    const da = depth.get(a)
    const db = depth.get(b)
    return da != null && db != null && da > db ? [b, a] as [string, string] : [a, b] as [string, string]
  })
  const forcedRows = new Map<string, Map<string, 'top' | 'bottom'>>()
  const forceRow = (id: string, portKey: string, row: 'top' | 'bottom') => {
    if (!id || !portKey) return
    if (!forcedRows.has(id)) forcedRows.set(id, new Map())
    forcedRows.get(id)!.set(portKey, row)
  }
  for (const l of links) {
    const ds = depth.get(l.source)
    const dt = depth.get(l.target)
    if (ds == null || dt == null || l.source === l.target) continue
    if (ds < dt) {
      forceRow(l.source, l.sourcePortKey, 'bottom')
      forceRow(l.target, l.targetPortKey, 'top')
    } else if (dt < ds) {
      forceRow(l.source, l.sourcePortKey, 'top')
      forceRow(l.target, l.targetPortKey, 'bottom')
    }
  }
  for (const d of devices) {
    if (!d.ports.length) continue
    const fm = forcedRows.get(d.id) || new Map()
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
    const cols = Math.max(top.length, bottom.length, 1)
    const hasBottom = bottom.length > 0
    const width = PORT_PAD_X * 2 + cols * PORT_CELL_W + (cols - 1) * PORT_GAP_X
    const height = hasBottom ? DEV_NODE_2ROW_H : DEV_NODE_1ROW_H
    d.width = width
    d.height = height
    const assign = (arr: DevicePortSpec[], row: 'top' | 'bottom') => {
      arr.forEach((p, col) => {
        const cellX = PORT_PAD_X + col * (PORT_CELL_W + PORT_GAP_X)
        p.row = row
        p.col = col
        p.cellX = cellX
        p.cellY = row === 'top' ? PORT_TOP_Y : PORT_BOTTOM_Y
        p.x = cellX + PORT_CELL_W / 2
        p.y = row === 'top' ? 0 : height
      })
    }
    assign(top, 'top')
    assign(bottom, 'bottom')
    d.ports = [...top, ...bottom]
  }
  for (const l of links) {
    const sp = byId.get(l.source)?.ports.find((p) => p.key === l.sourcePortKey)
    const tp = byId.get(l.target)?.ports.find((p) => p.key === l.targetPortKey)
    if (sp) {
      l.sourceRow = sp.row
      l.sourceCol = sp.col
    }
    if (tp) {
      l.targetRow = tp.row
      l.targetCol = tp.col
    }
  }
  return { depth, orientedEdges }
}

export function dagreLayout(
  devices: DeviceSpec[],
  links: LinkSpec[],
  direction: 'TB' | 'LR' = 'TB',
): PositionMap {
  if (!devices.length) return {}
  const { orientedEdges } = preparePortLayout(devices, links)

  const isLR = direction === 'LR'
  const runDagre = (ranksep: number, nodesep: number) => {
    const g = new dagre.graphlib.Graph({ multigraph: true })
    g.setGraph({
      rankdir: direction,
      nodesep,
      ranksep,
      ranker: 'network-simplex',
      acyclicer: 'greedy',
      marginx: 16,
      marginy: 16,
    })
    g.setDefaultEdgeLabel(() => ({}))
    for (const d of devices) {
      g.setNode(d.id, { width: d.width, height: d.height })
    }
    orientedEdges.forEach(([a, b], i) => g.setEdge(a, b, { minlen: 1, weight: 1 }, `e${i}`))
    dagre.layout(g)
    const out: PositionMap = {}
    let minX = Infinity
    let minY = Infinity
    let maxX = -Infinity
    let maxY = -Infinity
    for (const d of devices) {
      const n = g.node(d.id)
      if (!n) continue
      const x = Math.round(n.x - d.width / 2)
      const y = Math.round(n.y - d.height / 2)
      out[d.id] = { x, y }
      minX = Math.min(minX, x)
      minY = Math.min(minY, y)
      maxX = Math.max(maxX, x + d.width)
      maxY = Math.max(maxY, y + d.height)
    }
    return { out, W: Math.max(1, maxX - minX), H: Math.max(1, maxY - minY) }
  }

  const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v))
  let ranksep = isLR ? 380 : 260
  let nodesep = 110
  let result = runDagre(ranksep, nodesep)
  for (let i = 0; i < 6; i += 1) {
    const ratio = result.W / result.H
    if (ratio >= 0.85 && ratio <= 1.18) break
    const factor = Math.sqrt(ratio)
    // 限制层间距上限，避免为了接近正方形把上下层拉得过远
    const nextRanksep = clamp(isLR ? ranksep / factor : ranksep * factor, 180, isLR ? 620 : 420)
    const nextNodesep = clamp(isLR ? nodesep * factor : nodesep / factor, 90, 420)
    if (Math.abs(nextRanksep - ranksep) < 1 && Math.abs(nextNodesep - nodesep) < 1) break
    ranksep = nextRanksep
    nodesep = nextNodesep
    result = runDagre(ranksep, nodesep)
  }

  // 每一层以整图中心线对齐，避免设备偏向一侧
  const recs = devices
    .map((d) => {
      const p = result.out[d.id]
      return p ? { id: d.id, w: d.width, h: d.height, x: p.x, y: p.y } : null
    })
    .filter(Boolean) as Array<{ id: string; w: number; h: number; x: number; y: number }>
  if (recs.length > 1) {
    const primaryOf = (r: { x: number; y: number; w: number; h: number }) => (isLR ? r.x + r.w / 2 : r.y + r.h / 2)
    const crossMinOf = (r: { x: number; y: number; h: number }) => (isLR ? r.y : r.x)
    const crossMaxOf = (r: { x: number; y: number; w: number; h: number }) => (isLR ? r.y + r.h : r.x + r.w)
    const globalMin = Math.min(...recs.map(crossMinOf))
    const globalMax = Math.max(...recs.map(crossMaxOf))
    const targetCenter = (globalMin + globalMax) / 2
    const sorted = [...recs].sort((a, b) => primaryOf(a) - primaryOf(b))
    const clusters: Array<Array<{ id: string; w: number; h: number; x: number; y: number }>> = []
    for (const r of sorted) {
      const last = clusters[clusters.length - 1]
      if (last && Math.abs(primaryOf(r) - primaryOf(last[0])) <= 60) last.push(r)
      else clusters.push([r])
    }
    for (const group of clusters) {
      const lo = Math.min(...group.map(crossMinOf))
      const hi = Math.max(...group.map(crossMaxOf))
      const delta = Math.round(targetCenter - (lo + hi) / 2)
      if (!delta) continue
      for (const r of group) {
        result.out[r.id] = isLR
          ? { x: r.x, y: r.y + delta }
          : { x: r.x + delta, y: r.y }
      }
    }
  }
  return result.out
}
