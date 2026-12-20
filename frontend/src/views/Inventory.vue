<template>
  <div class="page">
    <div class="page-header">
      <div>
        <h2 class="page-title">资产盘点</h2>
        <div class="page-subtitle">来源于已解析快照的设备版本、型号、序列号与运行时间</div>
      </div>
      <div class="toolbar-row">
        <el-select v-model="network" placeholder="全部网络" clearable style="width: 170px" @change="load">
          <el-option v-for="n in networks" :key="n.network" :label="n.network" :value="n.network" />
        </el-select>
        <el-input v-model="keyword" placeholder="搜索 IP / 主机名 / 型号" clearable style="width: 220px">
          <template #prefix><el-icon><Search /></el-icon></template>
        </el-input>
        <el-button :icon="Refresh" @click="load">刷新</el-button>
        <el-button type="primary" plain :icon="Download" @click="exportCsv">导出 CSV</el-button>
      </div>
    </div>

    <div class="stat-grid" style="margin-bottom: 14px">
      <div class="stat-card">
        <div class="stat-label">设备总数</div>
        <div class="stat-value">{{ data.total }}</div>
        <div class="stat-hint">来源于已解析快照</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">覆盖网络</div>
        <div class="stat-value">{{ Object.keys(data.networks || {}).length }}</div>
        <div class="stat-hint">{{ Object.keys(data.networks || {}).join('、') || '-' }}</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">设备型号数量</div>
        <div class="stat-value">{{ Object.keys(data.models || {}).length }}</div>
        <div class="stat-hint">按型号去重统计</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">厂商分布</div>
        <div class="vendor-list">
          <el-tag v-for="(count, name) in data.vendors" :key="name" size="small" effect="plain" style="margin: 3px 5px 0 0">
            {{ vendorLabel(name) }}: {{ count }}
          </el-tag>
          <span v-if="!Object.keys(data.vendors || {}).length" class="muted">暂无数据</span>
        </div>
      </div>
    </div>

    <div class="card card-pad">
      <div class="card-head" style="margin-bottom: 10px">
        <div class="card-title">
          设备清单
          <el-tag size="small" type="info">{{ filtered.length }} / {{ data.total }} 台</el-tag>
        </div>
        <span class="muted">点击右上角「导出 CSV」可按当前筛选结果导出</span>
      </div>
      <el-table v-if="filtered.length" :data="filtered" size="small" v-loading="loading" max-height="calc(100vh - 360px)">
        <el-table-column prop="network_name" label="网络" width="100" />
        <el-table-column prop="device_ip" label="IP 地址" width="136" />
        <el-table-column prop="hostname" label="主机名" min-width="180" show-overflow-tooltip />
        <el-table-column prop="vendor" label="厂商" width="96">
          <template #default="{ row }">{{ vendorLabel(row.vendor) }}</template>
        </el-table-column>
        <el-table-column prop="model" label="型号" min-width="145" show-overflow-tooltip />
        <el-table-column prop="software_version" label="软件版本" min-width="165" show-overflow-tooltip />
        <el-table-column label="序列号" min-width="125">
          <template #default="{ row }">{{ row.serial_number || '-' }}</template>
        </el-table-column>
        <el-table-column prop="uptime" label="运行时间" min-width="180" show-overflow-tooltip />
        <el-table-column label="位置 / 责任人" min-width="150" show-overflow-tooltip>
          <template #default="{ row }">
            <span>{{ lifeOf(row)?.location || '-' }}</span>
            <span v-if="lifeOf(row)?.owner" class="muted"> · {{ lifeOf(row).owner }}</span>
          </template>
        </el-table-column>
        <el-table-column label="保修 / EOL" min-width="150">
          <template #default="{ row }">
            <template v-if="lifeOf(row)?.warranty_until || lifeOf(row)?.eol_date">
              <div v-if="lifeOf(row).warranty_until">保修至 {{ lifeOf(row).warranty_until }}</div>
              <div v-if="lifeOf(row).eol_date">EOL {{ lifeOf(row).eol_date }}</div>
            </template>
            <span v-else class="muted">-</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="96" fixed="right">
          <template #default="{ row }">
            <el-button v-if="isAdmin" link type="primary" size="small" @click="openLife(row)">生命周期</el-button>
            <span v-else class="muted">-</span>
          </template>
        </el-table-column>
        <el-table-column prop="updated_at" label="更新时间" width="156" fixed="right" />
      </el-table>
      <el-empty v-else-if="!loading" :description="data.total ? '没有匹配当前筛选条件的结果' : '暂无资产数据，请先解析快照'" :image-size="70">
        <el-button v-if="!data.total && isAdmin" type="primary" @click="$router.push('/snapshots')">前往快照管理</el-button>
      </el-empty>
    </div>

    <el-dialog v-model="life.visible" :title="`资产生命周期 · ${life.hostname || life.device_ip}`" width="520px">
      <el-form label-width="96px">
        <el-form-item label="位置"><el-input v-model="life.location" placeholder="例如 A栋3楼机柜 2" /></el-form-item>
        <el-form-item label="责任人"><el-input v-model="life.owner" placeholder="设备责任人" /></el-form-item>
        <el-form-item label="采购日期"><el-date-picker v-model="life.purchase_date" type="date" value-format="YYYY-MM-DD" style="width: 100%" /></el-form-item>
        <el-form-item label="保修截止"><el-date-picker v-model="life.warranty_until" type="date" value-format="YYYY-MM-DD" style="width: 100%" /></el-form-item>
        <el-form-item label="EOL 日期"><el-date-picker v-model="life.eol_date" type="date" value-format="YYYY-MM-DD" style="width: 100%" /></el-form-item>
        <el-form-item label="备注"><el-input v-model="life.note" type="textarea" :rows="2" /></el-form-item>
      </el-form>
      <div class="muted" style="font-size: 12px">保修/EOL 到期前 30 天或已过期时，调度器会自动生成告警。</div>
      <template #footer>
        <el-button @click="life.visible = false">取消</el-button>
        <el-button type="primary" :loading="life.saving" @click="saveLife">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Refresh, Search, Download } from '@element-plus/icons-vue'
import { get, put, qs } from '../api'
import { appState } from '../store'

const VENDOR_NAMES = {
  huawei: '华为', hikvision: '海康', h3c: 'H3C', cisco: '思科', zte: '中兴', tplink: 'TP-Link', linux: 'Linux',
}
const isAdmin = computed(() => appState.auth.user?.role === 'admin')
const networks = computed(() => appState.networks || [])
function vendorLabel(v) {
  if (!v) return '-'
  return VENDOR_NAMES[String(v).toLowerCase()] || v
}
const network = ref('')
const keyword = ref('')
const data = ref({ total: 0, vendors: {}, models: {}, networks: {}, items: [] })
const loading = ref(false)

const filtered = computed(() => {
  const k = keyword.value.trim().toLowerCase()
  const items = data.value.items || []
  if (!k) return items
  return items.filter((r) =>
    [r.device_ip, r.hostname, r.vendor, r.model, r.software_version, r.network_name]
      .some((v) => String(v || '').toLowerCase().includes(k)))
})

const lifeMap = ref({})
const life = reactive({
  visible: false, saving: false, network_name: '', device_ip: '', hostname: '',
  location: '', owner: '', purchase_date: '', warranty_until: '', eol_date: '', note: '',
})
const keyOf = (row) => `${row.network_name}|${row.device_ip}`
function lifeOf(row) {
  return lifeMap.value[keyOf(row)] || null
}
async function loadLifecycle() {
  try {
    const res = await get(`/api/assets/lifecycle${qs({ network: network.value })}`)
    const map = {}
    for (const it of res.items || []) map[`${it.network_name}|${it.device_ip}`] = it
    lifeMap.value = map
  } catch {
    lifeMap.value = {}
  }
}
function openLife(row) {
  const cur = lifeOf(row) || {}
  Object.assign(life, {
    visible: true, saving: false, network_name: row.network_name, device_ip: row.device_ip,
    hostname: row.hostname, location: cur.location || '', owner: cur.owner || '',
    purchase_date: cur.purchase_date || '', warranty_until: cur.warranty_until || '',
    eol_date: cur.eol_date || '', note: cur.note || '',
  })
}
async function saveLife() {
  life.saving = true
  try {
    await put('/api/assets/lifecycle', {
      network_name: life.network_name, device_ip: life.device_ip, location: life.location,
      owner: life.owner, purchase_date: life.purchase_date, warranty_until: life.warranty_until,
      eol_date: life.eol_date, note: life.note,
    })
    ElMessage.success('生命周期信息已保存')
    life.visible = false
    await loadLifecycle()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    life.saving = false
  }
}

async function load() {
  loading.value = true
  try {
    const [inv] = await Promise.all([get(`/api/analysis/inventory${qs({ network: network.value })}`), loadLifecycle()])
    data.value = inv
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

function exportCsv() {
  const rows = filtered.value
  if (!rows.length) {
    ElMessage.warning('没有可导出的数据')
    return
  }
  const headers = ['网络', 'IP', '主机名', '厂商', '型号', '软件版本', '序列号', '运行时间', '更新时间']
  const keys = ['network_name', 'device_ip', 'hostname', 'vendor', 'model', 'software_version', 'serial_number', 'uptime', 'updated_at']
  const esc = (v) => `"${String(v ?? '').replace(/"/g, '""')}"`
  const csv = '\ufeff' + [headers.map(esc).join(','), ...rows.map((r) => keys.map((k) => esc(r[k])).join(','))].join('\n')
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = `netpivot-assets-${new Date().toISOString().slice(0, 10)}.csv`
  a.click()
  URL.revokeObjectURL(a.href)
}

onMounted(load)
</script>

<style scoped>
.vendor-list {
  margin-top: 6px;
  max-height: 46px;
  overflow: auto;
  line-height: 1.4;
}
</style>
