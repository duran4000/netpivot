<template>
  <div
    class="rsi-wrap"
    :class="attrs.class"
    :style="attrs.style"
    @focusin="panelOpen = true"
    @click="panelOpen = true"
    @input="onInput"
    @keyup.enter="record(modelValue)"
    @keyup.esc="panelOpen = false"
    @focusout="onFocusOut"
  >
    <el-input
      v-bind="inputAttrs"
      :model-value="modelValue"
      @update:model-value="onUpdate"
    >
      <template v-for="(_, name) in $slots" #[name]="slotProps">
        <slot :name="name" v-bind="slotProps || {}" />
      </template>
    </el-input>
    <div v-if="panelOpen" class="rsi-history" @mousedown.prevent>
      <div class="rsi-history-head">
        <span class="rsi-history-title">最近输入</span>
        <button
          v-if="recent.length"
          type="button"
          class="rsi-clear"
          title="清空该搜索框的最近记录"
          @click="clear"
        >清空</button>
      </div>
      <div v-if="recent.length" class="rsi-chips">
        <button
          v-for="item in recent"
          :key="item"
          type="button"
          class="rsi-chip"
          :title="'填入：' + item"
          @click="pick(item)"
        >{{ item }}</button>
      </div>
      <div v-else class="rsi-empty">暂无记录，输入后将自动保存</div>
    </div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, useAttrs } from 'vue'
import { clearSearchHistory, readSearchHistory, rememberSearch } from '../searchHistory'

defineOptions({ inheritAttrs: false })

const props = defineProps({
  modelValue: { type: String, default: '' },
  historyKey: { type: String, required: true },
  maxChips: { type: Number, default: 6 },
})
const emit = defineEmits(['update:modelValue', 'select'])
const attrs = useAttrs()

const recent = ref(readSearchHistory(props.historyKey, props.maxChips))
const panelOpen = ref(false)
let inputTimer = null

const inputAttrs = computed(() => {
  const rest = { ...attrs }
  delete rest.class
  delete rest.style
  return rest
})

function onUpdate(value) {
  emit('update:modelValue', value == null ? '' : String(value))
}

function record(value) {
  const text = String(value ?? '').trim()
  if (!text) return
  recent.value = rememberSearch(props.historyKey, text, Math.max(props.maxChips, 8))
    .slice(0, props.maxChips)
}

function onInput() {
  panelOpen.value = true
  if (inputTimer) clearTimeout(inputTimer)
  // 输入停顿后自动记录，无需等回车或失焦即可在下方看到最近输入
  inputTimer = setTimeout(() => record(props.modelValue), 700)
}

function onFocusOut() {
  if (inputTimer) {
    clearTimeout(inputTimer)
    inputTimer = null
  }
  panelOpen.value = false
  record(props.modelValue)
}

function pick(item) {
  emit('update:modelValue', item)
  record(item)
  emit('select', item)
  panelOpen.value = false
}

function clear() {
  if (inputTimer) clearTimeout(inputTimer)
  inputTimer = null
  clearSearchHistory(props.historyKey)
  recent.value = []
}

onBeforeUnmount(() => {
  if (inputTimer) clearTimeout(inputTimer)
})
</script>

<style scoped>
.rsi-wrap {
  position: relative;
  display: inline-flex;
  max-width: 100%;
  vertical-align: middle;
}
.rsi-wrap :deep(.el-input) {
  width: 100%;
}
.rsi-history {
  position: absolute;
  top: calc(100% + 6px);
  left: 0;
  z-index: 2000;
  min-width: 100%;
  width: max-content;
  max-width: min(420px, 70vw);
  padding: 8px 10px 9px;
  border: 1px solid var(--np-border);
  border-radius: 8px;
  background: var(--el-bg-color-overlay, var(--el-bg-color, #fff));
  box-shadow: 0 10px 28px rgba(15, 23, 42, 0.16);
}
.rsi-history-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  margin-bottom: 6px;
}
.rsi-history-title {
  font-size: 11px;
  color: var(--np-text-muted);
  line-height: 1.2;
}
.rsi-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  max-width: 400px;
}
.rsi-chip {
  max-width: 260px;
  padding: 3px 8px;
  border: 1px solid var(--np-border);
  border-radius: 5px;
  background: var(--np-page-bg);
  color: var(--np-text-secondary);
  font-size: 12px;
  line-height: 1.4;
  cursor: pointer;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.rsi-chip:hover {
  border-color: #93c5fd;
  color: #2563eb;
}
.rsi-empty {
  font-size: 12px;
  color: var(--np-text-muted);
  white-space: nowrap;
}
.rsi-clear {
  padding: 0;
  border: none;
  background: transparent;
  color: var(--np-text-muted);
  font-size: 11px;
  cursor: pointer;
}
.rsi-clear:hover {
  color: #2563eb;
}
</style>
