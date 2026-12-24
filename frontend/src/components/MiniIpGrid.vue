<template>
  <div class="mig-wrap" v-loading="loading">
    <div class="mig-head">
      <span class="mig-title">IP 选择器（C 段方块）</span>
      <span class="mig-legend">
        <i class="sq free"></i>空闲
        <i class="sq allocated"></i>已分配
        <i class="sq observed"></i>未登记
        <i class="sq disabled"></i>已禁用
        <i class="sq reserved"></i>保留/网关
        <i class="sq conflict"></i>冲突
      </span>
      <span v-if="modelValue" class="mig-selected">已选 <b class="mono">{{ modelValue }}</b></span>
    </div>
    <div v-if="groups.length" class="mig-body">
      <div v-for="g in groups" :key="g.c_segment" class="mig-group">
        <div class="mig-group-head">
          <span class="mono">{{ g.c_segment }}</span>
          <span class="mig-counts">
            <b class="free">{{ g.counts.free || 0 }}</b> 空闲 ·
            <b>{{ g.counts.allocated || 0 }}</b> 已分配 ·
            <b class="observed">{{ g.counts.observed || 0 }}</b> 未登记<template v-if="g.counts.disabled"> ·
            <b>{{ g.counts.disabled }}</b> 已禁用</template>
          </span>
        </div>
        <div class="mig-grid">
          <button
            v-for="t in g.ips"
            :key="t.ip"
            type="button"
            class="mig-tile"
            :class="['st-' + t.tile_state, { 'is-gw': t.is_gateway, selected: modelValue === t.ip, disabled: t.tile_state !== 'free' }]"
            :disabled="t.tile_state !== 'free'"
            :title="`${t.ip} · ${stateLabel(t.tile_state)}${t.is_gateway ? ' · 网关' : ''}`"
            @click="$emit('update:modelValue', t.ip)"
          >{{ t.octet }}</button>
        </div>
      </div>
    </div>
    <div v-else-if="!loading" class="mig-empty">{{ network ? '该网络尚未配置 IP 网段，可手动输入 IP 或联系管理员配置' : '请先选择目标网络' }}</div>
  </div>
</template>

<script setup>
import { ref, watch } from 'vue'
import { get } from '../api'

const props = defineProps({
  network: { type: String, default: '' },
  modelValue: { type: String, default: '' },
})
defineEmits(['update:modelValue'])

const loading = ref(false)
const groups = ref([])
let seq = 0

function stateLabel(s) {
  return { free: '空闲', allocated: '已分配', observed: '未登记', disabled: '已禁用', reserved: '保留', conflict: '冲突' }[s] || s
}

async function load() {
  groups.value = []
  if (!props.network) return
  const my = ++seq
  loading.value = true
  try {
    const res = await get(`/api/requests/grid?network=${encodeURIComponent(props.network)}`)
    if (my === seq) groups.value = res.groups || []
  } catch {
    if (my === seq) groups.value = []
  } finally {
    if (my === seq) loading.value = false
  }
}

watch(() => props.network, load, { immediate: true })
</script>

<style scoped>
.mig-wrap {
  border: 1px solid #e5e7eb;
  border-radius: 9px;
  background: #fbfcfe;
  padding: 10px 12px;
  width: 100%;
  min-height: 60px;
}
.mig-head {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 8px;
}
.mig-title {
  font-size: 12.5px;
  font-weight: 600;
  color: #374151;
}
.mig-legend {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 11px;
  color: #6b7280;
  flex-wrap: wrap;
}
.mig-legend .sq {
  display: inline-block;
  width: 9px;
  height: 9px;
  border-radius: 2px;
  margin-right: 2px;
  vertical-align: -1px;
}
.sq.free { background: #e5e7eb; }
.sq.allocated { background: #22c55e; }
.sq.observed { background: #f59e0b; }
.sq.disabled { background: #334155; }
.sq.reserved { background: #8b5cf6; }
.sq.conflict { background: #ef4444; }
.mig-selected {
  margin-left: auto;
  font-size: 12px;
  color: #1d4ed8;
}
.mig-body {
  display: flex;
  flex-direction: column;
  gap: 10px;
  max-height: 250px;
  overflow: auto;
  padding-right: 2px;
}
.mig-group {
  border: 1px solid #eef2f7;
  border-radius: 8px;
  background: #fff;
  padding: 8px 10px;
}
.mig-group-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  font-size: 11.5px;
  color: #374151;
  margin-bottom: 6px;
  flex-wrap: wrap;
}
.mig-counts {
  font-size: 10.5px;
  color: #6b7280;
}
.mig-counts b { color: #374151; }
.mig-counts b.free { color: #16a34a; }
.mig-counts b.observed { color: #d97706; }
.mig-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(24px, 1fr));
  gap: 3px;
}
.mig-tile {
  height: 22px;
  border: 1px solid transparent;
  border-radius: 4px;
  font-size: 9.5px;
  font-family: Consolas, monospace;
  color: #6b7280;
  background: #e5e7eb;
  cursor: pointer;
  padding: 0;
  transition: transform 0.1s, box-shadow 0.1s;
}
.mig-tile.st-free:hover {
  transform: scale(1.12);
  box-shadow: 0 2px 6px rgba(37, 99, 235, 0.3);
  border-color: #2563eb;
}
.mig-tile.st-allocated { background: #22c55e; color: #fff; }
.mig-tile.st-observed { background: #f59e0b; color: #fff; }
.mig-tile.st-disabled { background: #334155; color: #fff; }
.mig-tile.st-reserved { background: #8b5cf6; color: #fff; }
.mig-tile.st-conflict { background: #ef4444; color: #fff; }
.mig-tile.disabled { cursor: not-allowed; opacity: 0.85; }
.mig-tile.is-gw { box-shadow: 0 0 0 1.5px #fff inset; }
.mig-tile.selected {
  outline: 2px solid #2563eb;
  outline-offset: 1px;
  transform: scale(1.08);
  z-index: 1;
}
.mig-empty {
  font-size: 12px;
  color: #6b7280;
  padding: 8px 2px;
}
html.dark .mig-wrap { background: #0f172a; border-color: #1f2937; }
html.dark .mig-group { background: #111827; border-color: #1f2937; }
html.dark .mig-title { color: #e5e7eb; }
</style>
