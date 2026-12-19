<template>
  <div class="page onboarding-page">
    <div class="page-header">
      <div>
        <h2 class="page-title">新手管理员引导</h2>
        <div class="page-subtitle">从空项目开始，按步骤准备网络、凭证、设备、快照与 IPAM 数据；也可以一键加载脱敏演示数据立即体验</div>
      </div>
      <div class="page-actions">
        <el-button :icon="Refresh" :loading="loading" @click="load">刷新进度</el-button>
        <el-button @click="$router.push('/dashboard')">进入系统总览</el-button>
      </div>
    </div>

    <div class="card onboard-hero" v-loading="loading && !data">
      <div class="hero-left">
        <div class="progress-ring" :style="ringStyle">
          <div class="ring-inner">
            <b>{{ data?.progress ?? 0 }}%</b>
            <span>初始化进度</span>
          </div>
        </div>
      </div>
      <div class="hero-mid">
        <div class="hero-title">
          {{ data?.initialized ? '必要初始化步骤已完成，开始使用吧' : '欢迎使用 NetPivot，请按向导完成初始化' }}
          <el-tag v-if="data?.initialized" type="success" size="small">已就绪</el-tag>
          <el-tag v-else type="warning" size="small">待完成 {{ (data?.total || 0) - (data?.completed || 0) }} 步</el-tag>
        </div>
        <div class="hero-desc">
          必要步骤：修改默认密码 → 创建网络 → 准备快照 → 解析快照。完成后拓扑、端口面板、终端追踪、排障向导、变更中心、健康驾驶舱等即可使用；设备采集与 IPAM 为推荐步骤。
        </div>
        <div class="hero-counts" v-if="data">
          <span>凭证 <b>{{ data.counts.credentials }}</b></span>
          <span>网络 <b>{{ data.counts.networks }}</b></span>
          <span>设备台账 <b>{{ data.counts.devices }}</b></span>
          <span>快照文件 <b>{{ data.counts.snapshot_files }}</b></span>
          <span>已解析设备 <b>{{ data.counts.assets }}</b></span>
          <span>IP 网段 <b>{{ data.counts.subnets }}</b></span>
        </div>
      </div>
      <div class="hero-right">
        <div class="demo-box">
          <div class="demo-title">想先快速体验？</div>
          <div class="demo-desc">一键生成脱敏演示数据：DEMO 网络、两台模拟华为交换机（含 LLDP/ARP/MAC/端口/STP）、演示网段 192.168.100.0/24。不会影响你后续的真实数据。</div>
          <el-button type="primary" :icon="MagicStick" :loading="seeding" @click="seedDemo">一键加载演示数据</el-button>
        </div>
      </div>
    </div>

    <el-alert v-if="demoResult" type="success" :closable="false" show-icon style="margin-bottom: 12px"
      :title="demoResult.message" :description="`快照目录：${demoResult.snapshot_dir}`">
      <template #default>
        <div style="margin-top: 6px">
          <el-button size="small" type="primary" plain @click="go('/topology', demoResult.network)">查看演示拓扑</el-button>
          <el-button size="small" plain @click="go('/ports', demoResult.network)">端口面板</el-button>
          <el-button size="small" plain @click="go('/ipam', demoResult.network)">IP 地址管理</el-button>
          <el-button size="small" plain @click="go('/diagnose', demoResult.network)">用演示数据排障</el-button>
        </div>
      </template>
    </el-alert>

    <div class="cards-title">初始化步骤</div>
    <div class="step-list">
      <div v-for="(s, idx) in data?.steps || []" :key="s.key" class="card step-card" :class="'st-' + s.status">
        <div class="step-index" :class="s.status">
          <el-icon v-if="s.status === 'done'" :size="18"><Check /></el-icon>
          <span v-else>{{ idx + 1 }}</span>
        </div>
        <div class="step-main">
          <div class="step-head">
            <span class="step-title">{{ s.title }}</span>
            <el-tag v-if="s.status === 'done'" size="small" type="success">已完成</el-tag>
            <el-tag v-else-if="s.optional" size="small" type="info" effect="plain">可选 / 推荐</el-tag>
            <el-tag v-else size="small" type="warning">待完成</el-tag>
            <el-tag v-if="s.required" size="small" type="danger" effect="plain">必要</el-tag>
          </div>
          <div class="step-desc">{{ s.description }}</div>
          <ul v-if="s.tips?.length" class="step-tips">
            <li v-for="(t, i) in s.tips" :key="i">{{ t }}</li>
          </ul>
        </div>
        <div class="step-actions">
          <el-button v-for="a in s.actions" :key="a.route + a.label" size="small" plain type="primary" @click="$router.push(a.route)">
            {{ a.label }}
          </el-button>
          <el-button v-if="s.key === 'explore' && data?.initialized" size="small" type="success" plain @click="$router.push('/dashboard')">
            开始使用
          </el-button>
        </div>
      </div>
    </div>

    <div class="card card-pad foot-tip">
      <div class="foot-title">提示</div>
      <div class="foot-list">
        <span>· 快照目录结构：<code>快照根目录/网络名/批次目录/设备IP.txt</code></span>
        <span>· 当前快照根目录：<code>{{ data?.snapshot_root || '-' }}</code>（可在系统设置中修改）</span>
        <span>· 真实采集需在「网络与设备」中配置登录凭证与设备台账，再到「采集中心」执行</span>
        <span>· 安全提示：内置 admin 默认密码必须修改后才能使用系统；对外开放前请到「系统维护 → 安全加固」配置白名单与 HTTPS</span>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh, MagicStick, Check } from '@element-plus/icons-vue'
import { get, post } from '../api'
import { setCurrentNetwork, refreshOverview } from '../store'

const router = useRouter()
const loading = ref(false)
const seeding = ref(false)
const data = ref(null)
const demoResult = ref(null)

const ringStyle = computed(() => {
  const p = Math.max(0, Math.min(100, Number(data.value?.progress || 0)))
  return { background: `conic-gradient(${p >= 100 ? '#16a34a' : '#2563eb'} ${p * 3.6}deg, #e5e7eb 0)` }
})

async function load() {
  loading.value = true
  try {
    data.value = await get('/api/onboarding')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

async function seedDemo() {
  try {
    await ElMessageBox.confirm(
      '将创建一个 DEMO 演示网络与两台模拟交换机快照，并解析生成拓扑/端口/终端数据，同时创建演示网段 192.168.100.0/24。不会影响已有真实网络数据，可随时在数据维护中清理。确定继续？',
      '加载演示数据', { type: 'info', confirmButtonText: '生成演示数据', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  seeding.value = true
  try {
    const res = await post('/api/onboarding/demo', {})
    demoResult.value = res
    if (res.network) setCurrentNetwork(res.network)
    ElMessage.success(res.message || '演示数据已生成')
    await load()
    refreshOverview().catch(() => {})
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    seeding.value = false
  }
}

function go(path, network) {
  router.push({ path, query: network ? { network } : {} })
}

onMounted(load)
</script>

<style scoped>
.onboarding-page {
  overflow: auto;
}
.onboard-hero {
  display: flex;
  gap: 20px;
  align-items: center;
  padding: 18px 20px;
  margin-bottom: 14px;
  flex-wrap: wrap;
}
.hero-left {
  flex-shrink: 0;
}
.progress-ring {
  width: 118px;
  height: 118px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
}
.ring-inner {
  width: 90px;
  height: 90px;
  border-radius: 50%;
  background: #fff;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
}
.ring-inner b {
  font-size: 24px;
  font-weight: 800;
  color: #1d4ed8;
  line-height: 1.1;
}
.ring-inner span {
  font-size: 10.5px;
  color: #6b7280;
  margin-top: 2px;
}
.hero-mid {
  flex: 1;
  min-width: 280px;
}
.hero-title {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 17px;
  font-weight: 700;
  color: #111827;
}
.hero-desc {
  font-size: 12.5px;
  color: #6b7280;
  line-height: 1.7;
  margin-top: 6px;
  max-width: 760px;
}
.hero-counts {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 10px;
  font-size: 11.5px;
  color: #6b7280;
}
.hero-counts span {
  background: #f1f5f9;
  border-radius: 6px;
  padding: 3px 8px;
}
.hero-counts b {
  color: #111827;
  font-size: 13px;
}
.hero-right {
  flex-shrink: 0;
  width: 280px;
}
.demo-box {
  border: 1px dashed #93c5fd;
  border-radius: 10px;
  padding: 12px 14px;
  background: #f8fbff;
  display: flex;
  flex-direction: column;
  gap: 7px;
}
.demo-title {
  font-size: 13.5px;
  font-weight: 600;
  color: #1d4ed8;
}
.demo-desc {
  font-size: 11.5px;
  color: #6b7280;
  line-height: 1.6;
}
.cards-title {
  font-size: 13px;
  font-weight: 600;
  color: #374151;
  margin: 4px 0 8px;
}
.step-list {
  display: flex;
  flex-direction: column;
  gap: 9px;
}
.step-card {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 12px 14px;
  border-left: 4px solid #cbd5e1;
}
.step-card.st-done {
  border-left-color: #16a34a;
  background: #fbfefc;
}
.step-card.st-pending {
  border-left-color: #f59e0b;
}
.step-index {
  width: 28px;
  height: 28px;
  border-radius: 50%;
  background: #f1f5f9;
  color: #64748b;
  font-size: 12px;
  font-weight: 700;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  margin-top: 1px;
}
.step-index.done {
  background: #dcfce7;
  color: #16a34a;
}
.step-main {
  flex: 1;
  min-width: 0;
}
.step-head {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.step-title {
  font-size: 14px;
  font-weight: 600;
  color: #111827;
}
.step-desc {
  font-size: 12.5px;
  color: #4b5563;
  line-height: 1.65;
  margin-top: 4px;
}
.step-tips {
  margin: 6px 0 0;
  padding-left: 16px;
  font-size: 11.5px;
  color: #6b7280;
  line-height: 1.75;
}
.step-actions {
  display: flex;
  flex-direction: column;
  gap: 6px;
  flex-shrink: 0;
  align-items: flex-end;
}
.step-actions .el-button {
  margin-left: 0;
}
.foot-tip {
  margin-top: 12px;
}
.foot-title {
  font-size: 13px;
  font-weight: 600;
  color: #374151;
  margin-bottom: 6px;
}
.foot-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 12px;
  color: #6b7280;
  line-height: 1.65;
}
.foot-list code {
  background: #f1f5f9;
  border-radius: 4px;
  padding: 1px 5px;
  color: #1d4ed8;
}
html.dark .ring-inner { background: #0b1220; }
html.dark .hero-title, html.dark .step-title, html.dark .hero-counts b { color: #f1f5f9; }
html.dark .demo-box { background: #0f172a; border-color: #1e40af; }
html.dark .step-card.st-done { background: #0f1f17; }
</style>
