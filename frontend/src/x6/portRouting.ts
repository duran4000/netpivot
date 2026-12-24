import type { DeviceSpec, LinkSpec } from './portTopology'

export interface Pt {
  x: number
  y: number
}

export interface Box {
  x: number
  y: number
  w: number
  h: number
}

/** 端口引出短桩长度：连线先从端口垂直离开设备卡片，再走正交折线 */
export const EDGE_STUB = 10

export function simplifyPath(pts: Pt[]): Pt[] {
  const out: Pt[] = []
  for (const p of pts) {
    const last = out[out.length - 1]
    if (!last || Math.abs(last.x - p.x) > 0.5 || Math.abs(last.y - p.y) > 0.5) {
      out.push({ x: Math.round(p.x * 10) / 10, y: Math.round(p.y * 10) / 10 })
    }
  }
  const res: Pt[] = []
  for (const p of out) {
    while (res.length >= 2) {
      const a = res[res.length - 2]
      const b = res[res.length - 1]
      const colX = Math.abs(a.x - b.x) < 0.5 && Math.abs(b.x - p.x) < 0.5
      const colY = Math.abs(a.y - b.y) < 0.5 && Math.abs(b.y - p.y) < 0.5
      if (colX || colY) res.pop()
      else break
    }
    res.push(p)
  }
  return res
}

export function hitsBox(a: Pt, b: Pt, box: Box): boolean {
  if (Math.abs(a.x - b.x) < 0.5) {
    const lo = Math.min(a.y, b.y)
    const hi = Math.max(a.y, b.y)
    return a.x > box.x && a.x < box.x + box.w && hi > box.y && lo < box.y + box.h
  }
  if (Math.abs(a.y - b.y) < 0.5) {
    const lo = Math.min(a.x, b.x)
    const hi = Math.max(a.x, b.x)
    return a.y > box.y && a.y < box.y + box.h && hi > box.x && lo < box.x + box.w
  }
  return false
}

function gapTracks(boxes: Box[], axis: 'x' | 'y', linkCount: number): number[] {
  const items = boxes
    .map((b) => (axis === 'x' ? [b.x, b.x + b.w] : [b.y, b.y + b.h]))
    .sort((a, b) => a[0] - b[0])
  const merged: number[][] = []
  for (const iv of items) {
    const last = merged[merged.length - 1]
    if (last && iv[0] <= last[1]) last[1] = Math.max(last[1], iv[1])
    else merged.push([iv[0], iv[1]])
  }
  const tracks: number[] = []
  if (!merged.length) return tracks
  const gapTrackCount = Math.max(4, Math.min(14, linkCount + 2))
  const pushGap = (lo: number, hi: number) => {
    const margin = Math.min(16, Math.max(11, (hi - lo) / 6))
    const a = lo + margin
    const b = hi - margin
    if (b <= a) {
      tracks.push((lo + hi) / 2)
      return
    }
    for (let k = 0; k < gapTrackCount; k += 1) tracks.push(a + ((b - a) * k) / (gapTrackCount - 1))
  }
  for (let k = 0; k < 4; k += 1) tracks.push(merged[0][0] - EDGE_STUB - 10 - k * 12)
  for (let i = 0; i < merged.length - 1; i += 1) pushGap(merged[i][1], merged[i + 1][0])
  for (let k = 0; k < 4; k += 1) tracks.push(merged[merged.length - 1][1] + EDGE_STUB + 10 + k * 12)
  return tracks
}

/**
 * 根据设备卡片位置为所有端口链路规划正交走线。
 * 返回的路径首尾严格落在源/目标端口坐标上，且每段都是横平竖直。
 */
export function planPortRoutes(input: {
  boxes: Box[]
  links: LinkSpec[]
  deviceMap: Record<string, DeviceSpec>
  positions: Record<string, Pt>
}): Record<string, Pt[]> {
  const { boxes, links, deviceMap, positions } = input
  const xTracks = gapTracks(boxes, 'x', links.length)
  const yTracks = gapTracks(boxes, 'y', links.length)
  const used: Array<[number, number, number, number]> = []
  const nextPlan: Record<string, Pt[]> = {}

  const overlapPenalty = (pts: Pt[]): number => {
    let pen = 0
    for (let i = 0; i < pts.length - 1; i += 1) {
      const a = pts[i]
      const b = pts[i + 1]
      const horiz = Math.abs(a.y - b.y) < 0.5
      const vert = Math.abs(a.x - b.x) < 0.5
      if (!horiz && !vert) continue
      for (const u of used) {
        const uh = Math.abs(u[1] - u[3]) < 0.5
        const uv = Math.abs(u[0] - u[2]) < 0.5
        if (horiz && uh) {
          const d = Math.abs(a.y - u[1])
          if (d < 12) {
            const lo = Math.max(Math.min(a.x, b.x), Math.min(u[0], u[2]))
            const hi = Math.min(Math.max(a.x, b.x), Math.max(u[0], u[2]))
            if (hi > lo) pen += (hi - lo) * 80 + (12 - d) * 25
          }
        } else if (vert && uv) {
          const d = Math.abs(a.x - u[0])
          if (d < 12) {
            const lo = Math.max(Math.min(a.y, b.y), Math.min(u[1], u[3]))
            const hi = Math.min(Math.max(a.y, b.y), Math.max(u[1], u[3]))
            if (hi > lo) pen += (hi - lo) * 80 + (12 - d) * 25
          }
        }
      }
    }
    return pen
  }

  const crossingPenalty = (pts: Pt[]): number => {
    let pen = 0
    for (let i = 0; i < pts.length - 1; i += 1) {
      const a = pts[i]
      const b = pts[i + 1]
      const horiz = Math.abs(a.y - b.y) < 0.5
      const vert = Math.abs(a.x - b.x) < 0.5
      if (!horiz && !vert) continue
      for (const u of used) {
        const uh = Math.abs(u[1] - u[3]) < 0.5
        const uv = Math.abs(u[0] - u[2]) < 0.5
        if (horiz && uv) {
          const x = u[0]
          const y = a.y
          if (x > Math.min(a.x, b.x) + 1 && x < Math.max(a.x, b.x) - 1
            && y > Math.min(u[1], u[3]) + 1 && y < Math.max(u[1], u[3]) - 1) {
            pen += 5000
          }
        } else if (vert && uh) {
          const x = a.x
          const y = u[1]
          if (x > Math.min(u[0], u[2]) + 1 && x < Math.max(u[0], u[2]) - 1
            && y > Math.min(a.y, b.y) + 1 && y < Math.max(a.y, b.y) - 1) {
            pen += 5000
          }
        }
      }
    }
    return pen
  }

  interface RouteTask {
    link: LinkSpec
    start: Pt
    end: Pt
    S: Pt
    T: Pt
  }
  const tasks: RouteTask[] = []
  for (const l of links) {
    const sSpec = deviceMap[l.source]
    const tSpec = deviceMap[l.target]
    const sPos = positions[l.source]
    const tPos = positions[l.target]
    if (!sSpec || !tSpec || !sPos || !tPos) continue
    const sPort = l.sourcePortKey ? sSpec.portByKey[l.sourcePortKey] : null
    const tPort = l.targetPortKey ? tSpec.portByKey[l.targetPortKey] : null
    const start: Pt = sPort
      ? { x: sPos.x + sPort.x, y: sPos.y + sPort.y }
      : { x: sPos.x + sSpec.width / 2, y: sPos.y + sSpec.height / 2 }
    const end: Pt = tPort
      ? { x: tPos.x + tPort.x, y: tPos.y + tPort.y }
      : { x: tPos.x + tSpec.width / 2, y: tPos.y + tSpec.height / 2 }
    const sDir = l.sourceRow === 'top' ? -1 : l.sourceRow === 'bottom' ? 1 : 0
    const tDir = l.targetRow === 'top' ? -1 : l.targetRow === 'bottom' ? 1 : 0
    const sNum = parseInt(String(l.source).replace(/\D/g, ''), 10) || 0
    const tNum = parseInt(String(l.target).replace(/\D/g, ''), 10) || 0
    const oriented = sDir !== 0 && tDir !== 0 && sDir !== tDir
    const sStub = oriented ? EDGE_STUB : EDGE_STUB + l.sourceCol * 6 + (sNum % 4) * 7
    const tStub = oriented ? EDGE_STUB : EDGE_STUB + l.targetCol * 6 + (tNum % 4) * 7
    tasks.push({
      link: l,
      start,
      end,
      S: sDir ? { x: start.x, y: start.y + sDir * sStub } : { ...start },
      T: tDir ? { x: end.x, y: end.y + tDir * tStub } : { ...end },
    })
  }

  // 先布设跨度最大（最外侧）的链路，再布设内侧链路，形成嵌套扇出
  tasks.sort((a, b) => {
    const da = Math.abs(a.T.x - a.S.x)
    const db = Math.abs(b.T.x - b.S.x)
    if (Math.abs(da - db) > 1) return db - da
    return Math.abs(b.T.y - b.S.y) - Math.abs(a.T.y - a.S.y)
  })

  for (const { link: l, start, end, S, T } of tasks) {
    const cands: Pt[][] = []
    const add = (pts: Pt[]) => {
      const simp = simplifyPath(pts)
      if (simp.length < 2) return
      for (let i = 0; i < simp.length - 1; i += 1) {
        const a = simp[i]
        const b = simp[i + 1]
        if (Math.abs(a.x - b.x) > 0.5 && Math.abs(a.y - b.y) > 0.5) return
      }
      cands.push(simp)
    }
    const sDir = l.sourceRow === 'top' ? -1 : l.sourceRow === 'bottom' ? 1 : 0
    const tDir = l.targetRow === 'top' ? -1 : l.targetRow === 'bottom' ? 1 : 0
    const verticalFacing = sDir !== 0 && tDir !== 0 && sDir !== tDir
    add([S, T])
    if (!verticalFacing) {
      add([S, { x: T.x, y: S.y }, T])
      add([S, { x: S.x, y: T.y }, T])
    }
    for (let k = 1; k <= 5; k += 1) {
      const yl = S.y + ((T.y - S.y) * k) / 6
      add([S, { x: S.x, y: yl }, { x: T.x, y: yl }, T])
      const xl = S.x + ((T.x - S.x) * k) / 6
      add([S, { x: xl, y: S.y }, { x: xl, y: T.y }, T])
    }
    for (const xl of xTracks) add([S, { x: xl, y: S.y }, { x: xl, y: T.y }, T])
    for (const yl of yTracks) add([S, { x: S.x, y: yl }, { x: T.x, y: yl }, T])

    let best = cands[0] || [S, T]
    let bestScore = Infinity
    for (const c of cands) {
      let hits = 0
      let len = 0
      for (let i = 0; i < c.length - 1; i += 1) {
        const a = c[i]
        const b = c[i + 1]
        len += Math.abs(a.x - b.x) + Math.abs(a.y - b.y)
        for (const box of boxes) {
          if (hitsBox(a, b, box)) hits += 1
        }
      }
      const bends = Math.max(0, c.length - 2)
      const score = hits * 1_000_000 + overlapPenalty(c) + crossingPenalty(c) + bends * 20 + len * 0.02
      if (score < bestScore - 0.001) {
        bestScore = score
        best = c
      }
    }
    const route = simplifyPath([start, ...best, end])
    nextPlan[l.id] = route
    for (let i = 0; i < route.length - 1; i += 1) {
      used.push([route[i].x, route[i].y, route[i + 1].x, route[i + 1].y])
    }
  }

  return nextPlan
}
