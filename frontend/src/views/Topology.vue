<template>
  <div class="page topology-shell">
    <div class="page-header topology-header">
      <div class="topo-heading">
        <h2 class="page-title">网络拓扑</h2>
        <span class="topo-heading-tip">设备架构 · 端口排布 · 分区导览</span>
      </div>
      <div class="toolbar-row">
        <el-radio-group v-model="tab" size="default" @change="onTabChange">
          <el-radio-button value="devices">设备拓扑</el-radio-button>
          <el-radio-button value="ports">端口拓扑</el-radio-button>
          <el-radio-button value="guide">导览视图</el-radio-button>
        </el-radio-group>
        <el-select v-model="network" placeholder="选择网络" filterable style="width: 200px" @change="onNetworkChange">
          <el-option v-for="n in networks" :key="n.network" :label="`${n.network}（${n.devices} 台）`" :value="n.network" />
        </el-select>
        <el-button :icon="Refresh" :loading="loading" @click="refreshActive">刷新</el-button>
      </div>
    </div>

    <TopologyDevices v-if="tab === 'devices'" ref="devicesRef" />
    <TopologyPorts v-else-if="tab === 'ports'" embedded ref="portsRef" />
    <TopologyGuide v-else ref="guideRef" />
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Refresh } from '@element-plus/icons-vue'
import TopologyDevices from './TopologyDevices.vue'
import TopologyPorts from './TopologyPorts.vue'
import TopologyGuide from './TopologyGuide.vue'
import { appState, refreshOverview, setCurrentNetwork } from '../store'

const route = useRoute()
const router = useRouter()
const networks = computed(() => appState.networks || [])
const network = computed(() => appState.currentNetwork || '')
const tab = ref(route.query.tab === 'ports' ? 'ports' : route.query.tab === 'guide' ? 'guide' : 'devices')
const loading = ref(false)
const devicesRef = ref(null)
const portsRef = ref(null)
const guideRef = ref(null)

function onTabChange(val) {
  const query = { ...route.query }
  if (val === 'ports') query.tab = 'ports'
  else if (val === 'guide') query.tab = 'guide'
  else delete query.tab
  if (network.value) query.network = network.value
  router.replace({ path: '/topology', query })
}

function onNetworkChange(val) {
  setCurrentNetwork(val)
  const query = { ...route.query }
  if (val) query.network = val
  else delete query.network
  router.replace({ path: '/topology', query })
}

async function refreshActive() {
  loading.value = true
  try {
    if (tab.value === 'devices') await devicesRef.value?.refresh?.()
    else if (tab.value === 'ports') await portsRef.value?.refresh?.()
    else await guideRef.value?.refresh?.()
  } finally {
    loading.value = false
  }
}

watch(
  () => route.query.tab,
  (val) => {
    const next = val === 'ports' ? 'ports' : val === 'guide' ? 'guide' : 'devices'
    if (next !== tab.value) tab.value = next
  },
)

onMounted(async () => {
  if (!appState.networks.length) {
    try {
      await refreshOverview()
    } catch {
      /* ignore */
    }
  }
  const qNet = typeof route.query.network === 'string' ? route.query.network : ''
  if (qNet && networks.value.some((n) => n.network === qNet)) {
    setCurrentNetwork(qNet)
  } else if (!appState.currentNetwork && networks.value.length) {
    setCurrentNetwork(networks.value[0].network)
  }
})
</script>

<style scoped>
.topology-shell {
  display: flex;
  flex-direction: column;
  overflow: hidden;
  padding: 10px 14px 10px;
}
.topology-shell .topology-header {
  align-items: center;
  margin-bottom: 8px;
  gap: 10px;
}
.topo-heading {
  display: flex;
  align-items: baseline;
  gap: 10px;
  min-width: 0;
}
.topo-heading-tip {
  font-size: 12px;
  color: var(--np-text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.topology-shell > :deep(.topology-view) {
  flex: 1;
  min-height: 0;
}
</style>
