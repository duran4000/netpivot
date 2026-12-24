<template>
  <teleport to="body">
    <div v-if="appState.commandOpen" class="cp-mask" @click.self="close">
      <div class="cp-panel">
        <div class="cp-input-row">
          <el-icon :size="18" class="cp-icon"><Search /></el-icon>
          <input
            ref="inputEl"
            v-model="query"
            class="cp-input"
            placeholder="搜索 IP / MAC / 主机名 / 设备 / 告警 / 功能…"
            @keydown.down.prevent="move(1)"
            @keydown.up.prevent="move(-1)"
            @keydown.enter.prevent="chooseActive"
            @keydown.esc.prevent="close"
          />
          <kbd class="cp-kbd">ESC</kbd>
        </div>
        <div v-if="recentSearches.length" class="cp-recent">
          <span class="cp-recent-label">最近搜索：</span>
          <button
            v-for="item in recentSearches"
            :key="item"
            type="button"
            class="cp-recent-chip"
            :title="'填入：' + item"
            @click="useRecent(item)"
          >{{ item }}</button>
          <button type="button" class="cp-recent-clear" @click="clearRecent">清空</button>
        </div>
        <div class="cp-body" ref="bodyEl">
          <template v-for="section in sections" :key="section.title">
            <div v-if="section.items.length" class="cp-section">
              <div class="cp-section-title">{{ section.title }}</div>
              <div
                v-for="item in section.items"
                :key="item.key"
                class="cp-item"
                :class="{ active: activeKey === item.key }"
                @mouseenter="activeKey = item.key"
                @click="run(item)"
              >
                <span class="cp-badge" :class="'t-' + (item.type || 'menu')">{{ item.badge || typeLabel(item.type) }}</span>
                <span class="cp-item-main">
                  <span class="cp-item-label">{{ item.label }}</span>
                  <span v-if="item.sub" class="cp-item-sub">{{ item.sub }}</span>
                </span>
                <span v-if="item.tag" class="cp-item-tag">{{ item.tag }}</span>
                <el-icon v-if="activeKey === item.key" class="cp-enter"><Right /></el-icon>
              </div>
            </div>
          </template>
          <div v-if="!hasAny" class="cp-empty">{{ loading ? '搜索中…' : '没有匹配的结果' }}</div>
        </div>
        <div class="cp-foot">
          <span><kbd>↑</kbd><kbd>↓</kbd> 选择</span>
          <span><kbd>Enter</kbd> 打开</span>
          <span><kbd>Ctrl</kbd><kbd>K</kbd> 呼出 / 关闭</span>
          <span class="cp-foot-right">NetPivot 全局命令面板</span>
        </div>
      </div>
    </div>
  </teleport>
</template>

<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { Search, Right } from '@element-plus/icons-vue'
import { get } from '../api'
import { MENU_ORDER } from '../router'
import { clearSearchHistory, readSearchHistory, rememberSearch } from '../searchHistory'
import { appState } from '../store'

const router = useRouter()
const inputEl = ref(null)
const bodyEl = ref(null)
const query = ref('')
const results = ref([])
const loading = ref(false)
const activeKey = ref('')
const HISTORY_KEY = 'global.palette'
const recentSearches = ref(readSearchHistory(HISTORY_KEY))
let timer = null
let seq = 0

const role = computed(() => appState.auth.user?.role || '')

const menuItems = computed(() => {
  const all = router.getRoutes()
  return MENU_ORDER.map((path) => all.find((r) => r.path === path))
    .filter((r) => r && r.meta?.title)
    .filter((r) => !r.meta.roles || r.meta.roles.includes(role.value))
    .map((r) => ({
      type: 'menu', key: 'menu|' + r.path, badge: '功能', label: r.meta.title,
      sub: r.meta.group || '', route: { path: r.path },
    }))
})

function typeLabel(t) {
  return { device: '设备', ip: 'IP', port: '端口', alert: '告警', change: '变更', ticket: '工单', action: '动作', menu: '功能' }[t] || '结果'
}

const keyword = computed(() => query.value.trim())

const filteredMenu = computed(() => {
  const k = keyword.value.toLowerCase()
  if (!k) return menuItems.value.slice(0, 9)
  return menuItems.value.filter((m) => m.label.toLowerCase().includes(k) || (m.sub || '').toLowerCase().includes(k))
})

const actionItems = computed(() => {
  const k = keyword.value
  if (!k) return []
  const net = appState.currentNetwork || undefined
  return [
    { type: 'action', key: 'act|diagnose', badge: '排障', label: `一键排障诊断：${k}`, sub: '自动检查 ARP/MAC/端口/VLAN/STP/路径/IP 台账',
      route: { path: '/diagnose', query: { q: k, ...(net ? { network: net } : {}) } } },
    { type: 'action', key: 'act|terminal', badge: '追踪', label: `终端追踪定位：${k}`, sub: '定位 IP/MAC 接入的交换机端口并高亮拓扑',
      route: { path: '/terminal', query: { q: k } } },
    { type: 'action', key: 'act|ipam', badge: 'IPAM', label: `在 IP 地址管理中查找：${k}`, sub: 'C 段方块台账',
      route: { path: '/ipam', query: { q: k, ...(net ? { network: net } : {}) } } },
    { type: 'action', key: 'act|changes', badge: '变更', label: `搜索变更记录：${k}`, sub: '设备/链路/端口/配置漂移',
      route: { path: '/changes', query: { q: k, ...(net ? { network: net } : {}) } } },
  ]
})

const sections = computed(() => {
  const apiItems = results.value.map((x, i) => ({ ...x, key: x.key || `r|${i}` }))
  return [
    { title: keyword.value ? '快捷动作' : '常用功能', items: actionItems.value.length ? actionItems.value : filteredMenu.value },
    { title: '数据检索结果', items: apiItems },
    ...(keyword.value && filteredMenu.value.length && actionItems.value.length ? [{ title: '功能页面', items: filteredMenu.value }] : []),
  ]
})

const flat = computed(() => sections.value.flatMap((s) => s.items))
const hasAny = computed(() => flat.value.length > 0)

function move(step) {
  const arr = flat.value
  if (!arr.length) return
  let idx = arr.findIndex((x) => x.key === activeKey.value)
  if (idx < 0) idx = 0
  else idx = (idx + step + arr.length) % arr.length
  activeKey.value = arr[idx].key
  nextTick(() => {
    const el = bodyEl.value?.querySelector('.cp-item.active')
    el?.scrollIntoView({ block: 'nearest' })
  })
}

function chooseActive() {
  const item = flat.value.find((x) => x.key === activeKey.value) || flat.value[0]
  if (item) run(item)
}

function run(item) {
  if (!item) return
  if (keyword.value) recentSearches.value = rememberSearch(HISTORY_KEY, keyword.value)
  close()
  if (item.route) router.push(item.route)
  else if (item.path) router.push(item.path)
}

function useRecent(item) {
  query.value = item
  nextTick(() => inputEl.value?.focus())
}

function clearRecent() {
  clearSearchHistory(HISTORY_KEY)
  recentSearches.value = []
}

function close() {
  appState.commandOpen = false
}

watch(
  () => appState.commandOpen,
  async (open) => {
    if (open) {
      await nextTick()
      recentSearches.value = readSearchHistory(HISTORY_KEY)
      inputEl.value?.focus()
      activeKey.value = sections.value.flatMap((s) => s.items)[0]?.key || ''
    }
  },
)

watch(keyword, (val) => {
  activeKey.value = ''
  if (timer) clearTimeout(timer)
  if (!val) {
    results.value = []
    loading.value = false
    activeKey.value = actionItems.value[0]?.key || menuItems.value[0]?.key || ''
    return
  }
  loading.value = true
  timer = setTimeout(async () => {
    const my = ++seq
    try {
      const res = await get(`/api/ops/search?q=${encodeURIComponent(val)}&limit=24`)
      if (my === seq) results.value = res.items || []
    } catch {
      if (my === seq) results.value = []
    } finally {
      if (my === seq) loading.value = false
    }
    nextTick(() => {
      activeKey.value = sections.value.flatMap((s) => s.items)[0]?.key || ''
    })
  }, 180)
})

watch(flat, () => {
  if (!flat.value.some((x) => x.key === activeKey.value)) {
    activeKey.value = flat.value[0]?.key || ''
  }
})
</script>

<style scoped>
.cp-mask {
  position: fixed;
  inset: 0;
  z-index: 3000;
  background: rgba(15, 23, 42, 0.45);
  backdrop-filter: blur(2px);
  display: flex;
  justify-content: center;
  align-items: flex-start;
  padding-top: 9vh;
}
.cp-panel {
  width: min(680px, 94vw);
  max-height: 78vh;
  background: #fff;
  border: 1px solid #e5e7eb;
  border-radius: 14px;
  box-shadow: 0 24px 60px rgba(15, 23, 42, 0.28);
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.cp-input-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 14px 16px;
  border-bottom: 1px solid #eef2f7;
}
.cp-icon { color: #64748b; }
.cp-input {
  flex: 1;
  border: none;
  outline: none;
  background: transparent;
  font-size: 15px;
  color: #111827;
}
.cp-kbd, .cp-foot kbd {
  font-family: Consolas, monospace;
  font-size: 11px;
  background: #f1f5f9;
  border: 1px solid #e2e8f0;
  border-radius: 5px;
  padding: 1px 6px;
  color: #64748b;
}
.cp-recent {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  padding: 8px 16px;
  border-bottom: 1px solid #eef2f7;
}
.cp-recent-label { font-size: 11px; color: #94a3b8; }
.cp-recent-chip {
  max-width: 200px;
  padding: 2px 7px;
  border: 1px solid #e2e8f0;
  border-radius: 5px;
  background: #f8fafc;
  color: #475569;
  font-size: 11.5px;
  cursor: pointer;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.cp-recent-chip:hover { border-color: #93c5fd; color: #2563eb; }
.cp-recent-clear {
  border: none;
  background: transparent;
  color: #94a3b8;
  font-size: 11px;
  cursor: pointer;
}
.cp-recent-clear:hover { color: #2563eb; }
.cp-body { overflow: auto; padding: 6px 8px 10px; flex: 1; }
.cp-section-title {
  font-size: 11px;
  color: #94a3b8;
  padding: 8px 8px 4px;
  letter-spacing: 0.4px;
}
.cp-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 10px;
  border-radius: 8px;
  cursor: pointer;
}
.cp-item.active { background: #eff6ff; }
.cp-badge {
  flex-shrink: 0;
  font-size: 11px;
  padding: 1px 7px;
  border-radius: 6px;
  background: #e2e8f0;
  color: #475569;
}
.cp-badge.t-device { background: #dbeafe; color: #1d4ed8; }
.cp-badge.t-ip { background: #dcfce7; color: #15803d; }
.cp-badge.t-port { background: #fef3c7; color: #b45309; }
.cp-badge.t-alert { background: #fee2e2; color: #b91c1c; }
.cp-badge.t-change { background: #ede9fe; color: #6d28d9; }
.cp-badge.t-ticket { background: #ffedd5; color: #c2410c; }
.cp-badge.t-action { background: #e0f2fe; color: #0369a1; }
.cp-item-main { flex: 1; min-width: 0; display: flex; flex-direction: column; }
.cp-item-label { font-size: 13.5px; color: #111827; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.cp-item-sub { font-size: 11.5px; color: #94a3b8; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; margin-top: 1px; }
.cp-item-tag { font-size: 11px; color: #64748b; flex-shrink: 0; }
.cp-enter { color: #2563eb; }
.cp-empty { text-align: center; color: #94a3b8; padding: 26px 0; font-size: 13px; }
.cp-foot {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 8px 14px;
  border-top: 1px solid #eef2f7;
  background: #f8fafc;
  font-size: 11.5px;
  color: #64748b;
}
.cp-foot-right { margin-left: auto; color: #94a3b8; }
html.dark .cp-panel { background: #111827; border-color: #1f2937; }
html.dark .cp-input { color: #f1f5f9; }
html.dark .cp-input-row, html.dark .cp-foot, html.dark .cp-recent { border-color: #1f2937; }
html.dark .cp-recent-chip { background: #0f172a; border-color: #1f2937; color: #cbd5e1; }
html.dark .cp-foot { background: #0b1220; }
html.dark .cp-item.active { background: #1e3a8a55; }
html.dark .cp-item-label { color: #e5e7eb; }
</style>
