<template>
  <div class="login-page">
    <div class="login-card">
      <div class="brand-row">
        <div class="brand-logo">N</div>
        <div>
          <div class="brand-name">NetPivot</div>
          <div class="brand-sub">网络拓扑与运维管理平台</div>
        </div>
      </div>

      <div class="tab-row">
        <button class="tab-btn" :class="{ active: mode === 'login' }" @click="mode = 'login'">登录</button>
        <button class="tab-btn" :class="{ active: mode === 'register' }" @click="mode = 'register'">注册申请</button>
      </div>

      <el-alert v-if="blockedMsg" type="error" :closable="false" show-icon style="margin-bottom: 12px"
        :title="blockedMsg"
        description="已自动退出当前登录会话。如需访问，请使用允许访问的网段/终端，或联系管理员调整 IP 白名单。" />

      <el-form v-if="mode === 'login'" @submit.prevent="doLogin">
        <el-form-item>
          <el-input v-model="loginForm.username" size="large" placeholder="用户名" autocomplete="username" :prefix-icon="User" />
        </el-form-item>
        <el-form-item>
          <el-input v-model="loginForm.password" size="large" type="password" show-password placeholder="密码"
                    autocomplete="current-password" :prefix-icon="Lock" @keyup.enter="doLogin" />
        </el-form-item>
        <el-form-item v-if="otpRequired">
          <el-input v-model="otpCode" size="large" placeholder="6 位动态验证码（TOTP）" maxlength="6"
                    :prefix-icon="Key" @keyup.enter="doLogin" />
        </el-form-item>
        <el-button type="primary" size="large" class="submit-btn" :loading="loading" @click="doLogin">登 录</el-button>
        <div class="hint-box">
          默认管理员账号：<b>admin</b>，默认密码：<b>netpivot</b>（登录后请尽快修改密码）<br />
          其他人员请先提交注册申请，管理员审批通过后，账号与随机密码将通过短信或企业微信发送。
        </div>
      </el-form>

      <el-form v-else @submit.prevent="doRegister">
        <template v-if="!submitted">
          <el-form-item>
            <el-input v-model="regForm.username" size="large" placeholder="登录用户名（2-32 位字母/数字/_ . -）" :prefix-icon="User" />
          </el-form-item>
          <el-form-item>
            <el-input v-model="regForm.name" size="large" placeholder="真实姓名" :prefix-icon="Postcard" />
          </el-form-item>
          <el-form-item>
            <el-input v-model="regForm.phone" size="large" placeholder="手机号码（用于短信接收初始密码）" :prefix-icon="Phone" />
          </el-form-item>
          <el-form-item>
            <el-input v-model="regForm.org" size="large" placeholder="所在单位 / 部门" :prefix-icon="OfficeBuilding" />
          </el-form-item>
          <el-form-item label="申请角色" label-width="78px">
            <el-radio-group v-model="regForm.role">
              <el-radio value="maintainer">维护人员</el-radio>
              <el-radio value="requester">网络申请人员</el-radio>
            </el-radio-group>
            <div class="hint-box" style="margin-top: 6px; width: 100%">
              {{ regForm.role === 'maintainer'
                ? '维护人员：查看总览、拓扑、快照、资产与排障分析（只读，不可修改配置）。'
                : '网络申请人员：提交分配空闲 IP、绑定/解绑 IP-MAC 申请，仅可查看本人申请。' }}
            </div>
          </el-form-item>
          <el-form-item>
            <el-input v-model="regForm.wecom_account" size="large" placeholder="企业微信账号（可选，用于接收初始密码）" :prefix-icon="ChatDotRound" @keyup.enter="doRegister" />
          </el-form-item>
          <el-form-item>
            <el-input v-model="regForm.reason" type="textarea" :rows="2" placeholder="申请说明（可选）：负责的岗位、需要使用的功能等" />
          </el-form-item>
          <el-button type="primary" size="large" class="submit-btn" :loading="loading" @click="doRegister">提交注册申请</el-button>
          <div class="hint-box">
            维护人员：查看拓扑与排障查询；网络申请人员：提交分配空闲 IP、绑定/解绑 IP-MAC 申请。<br />
            提交后需管理员审批，审批通过后由系统随机生成密码并通过短信或企业微信发送。
          </div>
        </template>
        <div v-else class="success-box">
          <el-icon :size="42" color="#16a34a"><CircleCheckFilled /></el-icon>
          <div class="success-title">申请已提交</div>
          <div class="success-desc">
            申请编号 #{{ submittedId }} 已进入待审批队列。<br />
            管理员审批通过后，初始密码将通过短信或企业微信发送给您，请注意查收。
          </div>
          <el-button type="primary" @click="backToLogin">返回登录</el-button>
        </div>
      </el-form>
    </div>
    <div class="login-footer">NetPivot v1.0.0 · 本地部署</div>
  </div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  User, Lock, Key, Postcard, Phone, OfficeBuilding, ChatDotRound, CircleCheckFilled,
} from '@element-plus/icons-vue'
import { get, post } from '../api'
import { setAuth } from '../store'

const router = useRouter()
const route = useRoute()
const mode = ref('login')
const loading = ref(false)
const submitted = ref(false)
const submittedId = ref(null)
const loginForm = reactive({ username: '', password: '' })
const otpRequired = ref(false)
const otpCode = ref('')
const blockedMsg = ref('')

function onBlocked(ev) {
  blockedMsg.value = ev?.detail?.message || '来源 IP 不在允许访问的网段内'
}
onMounted(() => window.addEventListener('netpivot:blocked', onBlocked))
onBeforeUnmount(() => window.removeEventListener('netpivot:blocked', onBlocked))
const regForm = reactive({
  username: '', name: '', phone: '', org: '', role: 'maintainer', wecom_account: '', reason: '',
})

async function enterApp(token, user) {
  setAuth(token, user)
  const hasRedirect = typeof route.query.redirect === 'string' && route.query.redirect.startsWith('/')
  let target = hasRedirect ? route.query.redirect : (user.role === 'requester' ? '/requests' : '/dashboard')
  // 管理员登录且项目为空/尚未完成初始化时，自动进入新手引导
  if (!hasRedirect && user.role === 'admin' && !user.must_change_password) {
    try {
      const ob = await get('/api/onboarding')
      if (ob && !ob.initialized) target = '/onboarding'
    } catch {
      /* ignore */
    }
  }
  router.replace(target)
}

async function doLogin() {
  if (!loginForm.username.trim() || !loginForm.password) {
    ElMessage.warning('请输入用户名和密码')
    return
  }
  loading.value = true
  try {
    const res = await post('/api/auth/login', {
      username: loginForm.username.trim(), password: loginForm.password, otp_code: otpCode.value.trim(),
    })
    otpRequired.value = false
    otpCode.value = ''
    blockedMsg.value = ''
    await enterApp(res.token, res.user)
    ElMessage.success(`欢迎回来，${res.user.name || res.user.username}`)
  } catch (e) {
    if (String(e.message || '').includes('动态验证码')) otpRequired.value = true
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

async function doRegister() {
  const f = regForm
  if (!f.username.trim()) {
    ElMessage.warning('请输入登录用户名')
    return
  }
  if (!f.name.trim()) {
    ElMessage.warning('请输入真实姓名')
    return
  }
  if (!f.phone.trim()) {
    ElMessage.warning('请输入手机号码')
    return
  }
  if (!f.org.trim()) {
    ElMessage.warning('请输入所在单位')
    return
  }
  loading.value = true
  try {
    const res = await post('/api/auth/register', {
      username: f.username.trim(), name: f.name.trim(), phone: f.phone.trim(), org: f.org.trim(),
      role: f.role, wecom_account: f.wecom_account.trim(), reason: f.reason.trim(),
    })
    submittedId.value = res.request_id
    submitted.value = true
    ElMessage.success('注册申请已提交，请等待管理员审批')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

function backToLogin() {
  submitted.value = false
  mode.value = 'login'
  loginForm.username = regForm.username
  loginForm.password = ''
}
</script>

<style scoped>
.login-page {
  min-height: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  background: radial-gradient(circle at 20% 15%, #1e3a8a 0%, #0f1b2d 45%, #0a1220 100%);
  color: #e5e7eb;
  padding: 24px 0;
}
.login-card {
  width: 420px;
  max-width: calc(100vw - 32px);
  background: #ffffff;
  border-radius: 16px;
  padding: 28px 32px 22px;
  box-shadow: 0 24px 60px rgba(0, 0, 0, 0.35);
  color: #1f2937;
  margin: auto 0;
}
.brand-row {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 20px;
}
.brand-logo {
  width: 46px;
  height: 46px;
  border-radius: 12px;
  background: linear-gradient(160deg, #2563eb, #38bdf8);
  color: #fff;
  font-size: 24px;
  font-weight: 800;
  display: flex;
  align-items: center;
  justify-content: center;
}
.brand-name {
  font-size: 20px;
  font-weight: 700;
  color: #111827;
  line-height: 1.2;
}
.brand-sub {
  font-size: 12px;
  color: #6b7280;
  margin-top: 2px;
}
.tab-row {
  display: flex;
  gap: 24px;
  border-bottom: 1px solid #e5e7eb;
  margin-bottom: 16px;
}
.tab-btn {
  background: none;
  border: none;
  padding: 8px 2px 10px;
  font-size: 15px;
  color: #6b7280;
  cursor: pointer;
  border-bottom: 2px solid transparent;
  margin-bottom: -1px;
  font-family: inherit;
}
.tab-btn.active {
  color: #2563eb;
  font-weight: 600;
  border-bottom-color: #2563eb;
}
.submit-btn {
  width: 100%;
  margin-top: 2px;
}
.hint-box {
  margin-top: 14px;
  font-size: 12px;
  color: #6b7280;
  line-height: 1.7;
  background: #f8fafc;
  border-radius: 8px;
  padding: 8px 10px;
}
.success-box {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  padding: 18px 6px 10px;
}
.success-title {
  font-size: 17px;
  font-weight: 600;
  color: #111827;
  margin-top: 10px;
}
.success-desc {
  font-size: 13px;
  color: #6b7280;
  line-height: 1.8;
  margin: 8px 0 18px;
}
.login-footer {
  margin-top: 16px;
  font-size: 12px;
  color: #64748b;
}
</style>
