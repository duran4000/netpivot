<template>
  <el-dialog
    :model-value="modelValue"
    width="min(960px, 94vw)"
    top="5vh"
    destroy-on-close
    class="snap-dialog"
    @update:model-value="$emit('update:modelValue', $event)"
  >
    <template #header>
      <div class="sd-head">
        <div class="sd-title">
          <span class="sd-name">{{ label || info?.asset?.hostname || ip }}</span>
          <el-tag v-if="ip" size="small" type="info" effect="plain" class="mono">{{ ip }}</el-tag>
        </div>
        <div v-if="network" class="sd-sub">网络：{{ network }}</div>
      </div>
    </template>

    <div v-loading="loading" class="sd-body">
      <template v-if="info">
        <div class="sd-meta">
          <div>
            <span class="k">最新快照批次</span>
            <b>{{ info.snapshot?.batch || '-' }}</b>
          </div>
          <div>
            <span class="k">快照文件</span>
            <b class="ellipsis" :title="info.snapshot?.file">{{ info.snapshot?.file || '-' }}</b>
          </div>
          <div>
            <span class="k">快照大小</span>
            <b>{{ info.snapshot ? fmtSize(info.snapshot.size) : '-' }}</b>
          </div>
          <div>
            <span class="k">解析时间</span>
            <b>{{ info.asset?.updated_at || '尚未解析' }}</b>
          </div>
        </div>

        <el-tabs v-model="tab">
          <el-tab-pane label="解析出的主要信息" name="parsed">
            <template v-if="info.asset">
              <el-descriptions :column="2" size="small" border>
                <el-descriptions-item label="主机名">{{ info.asset.hostname || '-' }}</el-descriptions-item>
                <el-descriptions-item label="管理 IP">{{ info.ip || '-' }}</el-descriptions-item>
                <el-descriptions-item label="厂商">{{ info.asset.vendor || '-' }}</el-descriptions-item>
                <el-descriptions-item label="型号">{{ info.asset.model || '-' }}</el-descriptions-item>
                <el-descriptions-item label="序列号">{{ info.asset.serial_number || '-' }}</el-descriptions-item>
                <el-descriptions-item label="软件版本">{{ info.asset.software_version || '-' }}</el-descriptions-item>
                <el-descriptions-item label="运行时长">{{ info.asset.uptime || '-' }}</el-descriptions-item>
                <el-descriptions-item label="快照来源">{{ info.asset.source_file || '-' }}</el-descriptions-item>
                <el-descriptions-item v-if="info.device?.alias" label="设备别名">{{ info.device.alias }}</el-descriptions-item>
                <el-descriptions-item v-if="info.device?.name" label="台账名称">{{ info.device.name }}</el-descriptions-item>
              </el-descriptions>

              <div class="sd-counts">
                <div v-for="c in countItems" :key="c.key" class="sd-count">
                  <b>{{ c.value }}</b>
                  <span>{{ c.label }}</span>
                </div>
              </div>

              <div class="sd-section-title">接口（{{ info.counts.interfaces || 0 }}）</div>
              <el-table v-if="info.interfaces?.length" :data="info.interfaces" size="small" max-height="240" border>
                <el-table-column prop="name" label="接口" min-width="130" />
                <el-table-column prop="phy_status" label="物理状态" width="90" />
                <el-table-column prop="proto_status" label="协议状态" width="90" />
                <el-table-column prop="speed" label="速率" width="80" />
                <el-table-column prop="duplex" label="双工" width="70" />
                <el-table-column prop="vlan" label="VLAN" width="80" />
                <el-table-column prop="description" label="描述" min-width="140" show-overflow-tooltip />
              </el-table>
              <div v-else class="sd-empty">暂无解析出的接口数据</div>

              <div class="sd-section-title">LLDP 邻居（{{ info.counts.lldp || 0 }}）</div>
              <el-table v-if="info.lldp?.length" :data="info.lldp" size="small" max-height="200" border>
                <el-table-column prop="local_interface" label="本端接口" min-width="130" />
                <el-table-column prop="remote_device_name" label="对端设备" min-width="150" />
                <el-table-column prop="remote_interface" label="对端接口" min-width="130" />
                <el-table-column prop="remote_ip" label="对端 IP" width="130" />
              </el-table>
              <div v-else class="sd-empty">暂无解析出的 LLDP 邻居</div>
            </template>
            <el-empty v-else description="该设备还没有解析记录" :image-size="70" />
          </el-tab-pane>

          <el-tab-pane :label="`最新快照文本${info.snapshot ? '（' + fmtSize(info.snapshot.size) + '）' : ''}`" name="text">
            <template v-if="info.snapshot">
              <div class="sd-text-bar">
                <span class="muted">{{ info.snapshot.file }} · {{ info.snapshot.batch }}</span>
                <div class="flex1"></div>
                <el-tag v-if="info.snapshot.truncated" size="small" type="warning">文件较大，仅显示前 4MB</el-tag>
                <el-button size="small" :icon="CopyDocument" @click="copyText">复制全文</el-button>
              </div>
              <pre class="sd-text">{{ info.snapshot.content || '（空文件）' }}</pre>
            </template>
            <el-empty v-else description="未找到该设备的最新快照文件" :image-size="70" />
          </el-tab-pane>
        </el-tabs>
      </template>
      <el-empty v-else-if="!loading" description="加载设备快照信息失败" :image-size="70" />
    </div>
  </el-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { CopyDocument } from '@element-plus/icons-vue'
import { get, qs } from '../api'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  network: { type: String, default: '' },
  ip: { type: String, default: '' },
  label: { type: String, default: '' },
  initialTab: { type: String, default: 'parsed' },
})
const emit = defineEmits(['update:modelValue'])

const loading = ref(false)
const info = ref(null)
const tab = ref('parsed')
let reqSeq = 0

const countItems = computed(() => {
  const c = info.value?.counts || {}
  return [
    { key: 'interfaces', label: '接口', value: c.interfaces || 0 },
    { key: 'lldp', label: 'LLDP 邻居', value: c.lldp || 0 },
    { key: 'arp', label: 'ARP 表', value: c.arp || 0 },
    { key: 'mac', label: 'MAC 表', value: c.mac || 0 },
    { key: 'routes', label: '路由表', value: c.routes || 0 },
    { key: 'stp', label: 'STP', value: c.stp || 0 },
  ]
})

function fmtSize(n) {
  const v = Number(n || 0)
  if (v >= 1024 * 1024) return `${(v / 1024 / 1024).toFixed(2)} MB`
  if (v >= 1024) return `${(v / 1024).toFixed(1)} KB`
  return `${v} B`
}

async function load() {
  const seq = ++reqSeq
  info.value = null
  if (!props.network || !props.ip) return
  loading.value = true
  try {
    const res = await get(`/api/topology/${encodeURIComponent(props.network)}/device-info${qs({ ip: props.ip })}`)
    if (seq !== reqSeq) return
    info.value = res
  } catch (e) {
    if (seq !== reqSeq) return
    ElMessage.error(e.message || '加载设备快照信息失败')
  } finally {
    if (seq === reqSeq) loading.value = false
  }
}

async function copyText() {
  try {
    await navigator.clipboard.writeText(info.value?.snapshot?.content || '')
    ElMessage.success('已复制快照文本')
  } catch {
    ElMessage.warning('复制失败，请手动选择文本复制')
  }
}

watch(
  () => [props.modelValue, props.network, props.ip],
  ([visible]) => {
    if (!visible) return
    tab.value = props.initialTab === 'text' ? 'text' : 'parsed'
    load()
  },
)
</script>

<style scoped>
.sd-head {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding-right: 24px;
}
.sd-title {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.sd-name {
  font-size: 16px;
  font-weight: 600;
  color: #111827;
}
.sd-sub {
  font-size: 12px;
  color: #6b7280;
}
.sd-body {
  min-height: 240px;
}
.sd-meta {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
  margin-bottom: 12px;
}
.sd-meta > div {
  min-width: 0;
  padding: 8px 10px;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  background: #f8fafc;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.sd-meta .k {
  font-size: 11px;
  color: #6b7280;
}
.sd-meta b {
  font-size: 12.5px;
  color: #111827;
  font-weight: 600;
}
.sd-counts {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 8px;
  margin: 12px 0;
}
.sd-count {
  padding: 8px 6px;
  border-radius: 8px;
  border: 1px solid #e5e7eb;
  background: #fff;
  text-align: center;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.sd-count b {
  font-size: 18px;
  color: #1d4ed8;
  line-height: 1.2;
}
.sd-count span {
  font-size: 11px;
  color: #6b7280;
}
.sd-section-title {
  margin: 14px 0 6px;
  font-size: 13px;
  font-weight: 600;
  color: #374151;
}
.sd-empty {
  font-size: 12px;
  color: #9ca3af;
  padding: 8px 0;
}
.sd-text-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}
.sd-text {
  margin: 0;
  max-height: 560px;
  overflow: auto;
  padding: 12px 14px;
  border-radius: 8px;
  border: 1px solid #e5e7eb;
  background: #0f172a;
  color: #e2e8f0;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
  line-height: 1.55;
  white-space: pre-wrap;
  word-break: break-word;
}
.ellipsis {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}
.flex1 {
  flex: 1;
}
html.dark .sd-meta > div,
html.dark .sd-count {
  background: #111827;
  border-color: #334155;
}
html.dark .sd-name,
html.dark .sd-meta b {
  color: #e5e7eb;
}
</style>
