<script setup>
import { onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Lock, Right, User as UserIcon } from '@element-plus/icons-vue'
import { ROLE_OPTIONS } from '@/constants/ticket'
import { useUserStore } from '@/stores/user'
import { loginWithPassword } from '@/services/auth'
import { fetchUsers } from '@/services/admin'
import { USE_MOCK } from '@/services/mode'

const router = useRouter()
const route = useRoute()
const userStore = useUserStore()

const demoAccounts = {
  REPORTER: 'zhangsan',
  HANDLER: 'liwei',
  ADMIN: 'admin',
}
const demoAccountValues = Object.values(demoAccounts)
const mockUsers = ref([])

const formRef = ref(null)
const loading = ref(false)
const form = reactive({
  username: '',
  password: '',
  role: 'REPORTER',
})

const rules = {
  username: [{ required: true, message: '请输入账号', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }],
}

watch(
  () => form.role,
  (role) => {
    // 仅演示模式回填默认演示账号；真实登录不要替用户填一个可能不存在的账号
    if (!USE_MOCK) return
    if (!form.username || demoAccountValues.includes(form.username)) {
      form.username = demoAccounts[role] || ''
    }
  },
)

function syncRoleFromAccount(account) {
  const matched = mockUsers.value.find((user) => user.account === account)
  if (matched) form.role = matched.role
}

onMounted(async () => {
  if (!USE_MOCK) return
  try {
    mockUsers.value = (await fetchUsers()).filter((user) => user.status === 'ENABLED')
  } catch {
    mockUsers.value = []
  }
})

function resolveLandingPath(redirect) {
  if (!redirect || !redirect.startsWith('/') || redirect.startsWith('//')) {
    return userStore.homePath
  }
  const target = router.resolve(redirect)
  const roles = target.meta?.roles
  // 目标页面有角色限制时，只有当前角色允许才按原地址跳；否则回角色首页
  if (Array.isArray(roles) && roles.includes(userStore.role)) {
    return target.fullPath || redirect
  }
  return userStore.homePath
}

async function handleLogin() {
  try {
    await formRef.value.validate()
  } catch {
    return
  }

  loading.value = true
  try {
    if (USE_MOCK) {
      const users = await fetchUsers()
      const matched = users.find((user) => user.account === form.username.trim())
      if (!matched) throw new Error('账号不存在，请检查账号或选择对应角色')
      if (matched.status === 'DISABLED') throw new Error('账号已停用，请联系管理员')
      if (matched.role !== form.role) throw new Error('账号角色与所选工作台不匹配')
      userStore.loginDemo({ username: form.username, role: form.role, user: matched })
    } else {
      const session = await loginWithPassword({
        username: form.username,
        password: form.password,
        role: form.role,
      })
      userStore.loginWithApi(session)
    }
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : ''
    ElMessage.success(`已进入${userStore.roleLabel}工作台`)
    await router.push(resolveLandingPath(redirect))
  } catch (error) {
    // 请求拦截器已经弹过错误提示的，这里不再重复弹一次
    if (!error?.toastShown) {
      ElMessage.error(error?.message || '登录失败，请检查账号或后端服务')
    }
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="login-page">
    <section class="login-brand">
      <span class="brand-coordinate" aria-hidden="true">SERVICE OPERATIONS / 2026</span>
      <div class="brand-top">
        <div class="brand-mark">IT</div>
        <div>
          <p class="brand-name">IT 运维工单系统</p>
          <p class="brand-sub">IT SERVICE MANAGEMENT</p>
        </div>
      </div>

      <div class="brand-main">
        <h1>报修、识别、分派、<br />处理与评价的<span class="brand-accent">闭环</span></h1>
        <p class="brand-desc">
          一张故障截图加一段描述，系统自动识别类别与优先级，提交后进入待受理工单池。
        </p>
        <ul class="brand-points">
          <li>
            <span class="point-index">01</span>
            <span>截图识别故障类别，低置信度转人工确认</span>
          </li>
          <li>
            <span class="point-index">02</span>
            <span>按设备、网络、环境、其他四大类归档，由处理人受理或管理员指派</span>
          </li>
          <li>
            <span class="point-index">03</span>
            <span>六状态流转、退回限制与操作日志全程留痕</span>
          </li>
        </ul>
      </div>

      <p class="brand-foot">IT 运维工单系统 · 内部使用</p>
      <span class="brand-watermark" aria-hidden="true">OPS</span>
    </section>

    <section class="login-panel">
      <span class="panel-index" aria-hidden="true">01</span>
      <div class="login-card">
        <p class="login-eyebrow">SECURE ACCESS</p>
        <h2>登录</h2>
        <p class="login-desc">选择角色进入对应工作台</p>

        <el-form
          ref="formRef"
          :model="form"
          :rules="rules"
          label-position="top"
          @submit.prevent
        >
          <el-form-item label="账号" prop="username">
            <el-select
              v-if="USE_MOCK"
              v-model="form.username"
              size="large"
              class="role-full"
              filterable
              allow-create
              default-first-option
              placeholder="选择或输入账号"
              @change="syncRoleFromAccount"
            >
              <el-option
                v-for="user in mockUsers"
                :key="user.account"
                :label="`${user.name}（${user.dept}） · ${user.account}`"
                :value="user.account"
              />
            </el-select>
            <el-input
              v-else
              v-model="form.username"
              size="large"
              placeholder="请输入账号"
              :prefix-icon="UserIcon"
            />
          </el-form-item>

          <el-form-item label="密码" prop="password">
            <el-input
              v-model="form.password"
              size="large"
              type="password"
              show-password
              placeholder="请输入密码"
              :prefix-icon="Lock"
            />
          </el-form-item>

          <el-form-item label="角色">
            <el-select v-model="form.role" size="large" class="role-full">
              <el-option
                v-for="item in ROLE_OPTIONS"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
          </el-form-item>

          <el-button
            class="login-button"
            type="primary"
            size="large"
            :loading="loading"
            @click="handleLogin"
          >
            进入系统
            <el-icon class="login-arrow"><Right /></el-icon>
          </el-button>
        </el-form>

        <p v-if="USE_MOCK" class="login-note">
          演示登录：账号下拉展示用户表中已启用的账号，也可直接输入；选择账号后自动匹配角色。
        </p>
        <p v-else class="login-note">
          请选择与账号角色一致的工作台；账号角色由管理员在用户管理中配置。
        </p>
      </div>
    </section>
  </div>
</template>

<style scoped>
.login-page {
  position: relative;
  display: grid;
  grid-template-columns: minmax(0, 1.06fr) minmax(0, 0.94fr);
  min-height: 100vh;
  overflow: hidden;
  background:
    radial-gradient(ellipse at 78% 20%, rgba(42, 91, 215, 0.14), transparent 40%),
    linear-gradient(135deg, #071226 0%, #0a1b34 60%, #0d2342 100%);
}

.login-page::after {
  position: absolute;
  inset: 15px;
  z-index: 3;
  border: 1px solid rgba(199, 164, 95, 0.12);
  content: '';
  pointer-events: none;
}

.login-brand {
  position: relative;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  min-height: 100vh;
  padding: 44px clamp(36px, 5vw, 72px);
  border-right: 1px solid rgba(230, 211, 168, 0.08);
  color: #fff;
  background:
    radial-gradient(ellipse at 90% 8%, rgba(42, 91, 215, 0.32), transparent 42%),
    radial-gradient(ellipse at 8% 94%, rgba(15, 168, 162, 0.18), transparent 38%),
    linear-gradient(135deg, #071226 0%, #0d2142 52%, #143a65 100%);
  overflow: hidden;
  isolation: isolate;
}

.login-brand::before {
  position: absolute;
  inset: 0;
  z-index: -1;
  background-image:
    linear-gradient(rgba(255, 255, 255, 0.04) 1px, transparent 1px),
    linear-gradient(90deg, rgba(255, 255, 255, 0.04) 1px, transparent 1px);
  background-size: 40px 40px;
  content: '';
  mask-image: linear-gradient(135deg, rgba(0, 0, 0, 0.5), transparent 62%);
  pointer-events: none;
}

.login-brand::after {
  position: absolute;
  right: -140px;
  bottom: -180px;
  z-index: -1;
  width: 520px;
  height: 520px;
  border: 1px solid rgba(255, 255, 255, 0.10);
  border-radius: 50%;
  box-shadow: inset 0 0 0 80px rgba(255, 255, 255, 0.025);
  content: '';
  pointer-events: none;
  animation: brand-orbit 18s ease-in-out infinite;
}

.brand-coordinate {
  position: absolute;
  top: 48px;
  right: 34px;
  color: rgba(255, 255, 255, 0.34);
  font-size: 9px;
  font-weight: 600;
  letter-spacing: 0.17em;
  line-height: 1.4;
  pointer-events: none;
}

.brand-watermark {
  position: absolute;
  right: 18px;
  bottom: -22px;
  z-index: -1;
  color: transparent;
  font-family: 'Source Han Serif SC', 'Songti SC', 'STSong', 'SimSun', serif;
  font-size: clamp(110px, 13vw, 190px);
  font-weight: 600;
  letter-spacing: 0.05em;
  line-height: 0.85;
  opacity: 0.9;
  pointer-events: none;
  -webkit-text-stroke: 1px rgba(230, 211, 168, 0.08);
}

.brand-accent {
  color: #e2ca96;
}

.brand-top {
  display: flex;
  align-items: center;
  gap: 14px;
}

.brand-mark {
  display: grid;
  place-items: center;
  width: 50px;
  height: 50px;
  border: 1px solid rgba(230, 211, 168, 0.30);
  border-radius: 14px;
  background: linear-gradient(135deg, rgba(42, 91, 215, 0.95), rgba(15, 168, 162, 0.72));
  box-shadow: 0 14px 30px -18px rgba(15, 168, 162, 0.8), inset 0 1px 0 rgba(255, 255, 255, 0.24);
  font-size: 15px;
  font-weight: 800;
  letter-spacing: 0.08em;
}

.brand-name {
  color: #fff;
  font-size: 20px;
  font-weight: 700;
  letter-spacing: 0.02em;
}

.brand-sub {
  margin-top: 3px;
  color: rgba(255, 255, 255, 0.48);
  font-size: 10px;
  letter-spacing: 0.18em;
}

.brand-main {
  max-width: 580px;
  padding: 52px 0 42px;
}

.brand-main h1 {
  position: relative;
  color: #fff;
  font-family: 'Source Han Serif SC', 'Songti SC', 'STSong', 'SimSun', serif;
  font-size: clamp(34px, 3.4vw, 48px);
  font-weight: 700;
  letter-spacing: -0.02em;
  line-height: 1.38;
}

.brand-main h1::after {
  display: block;
  width: 58px;
  height: 2px;
  margin-top: 24px;
  border-radius: 999px;
  background: linear-gradient(90deg, #d8b66b, rgba(216, 182, 107, 0));
  content: '';
}

.brand-desc {
  max-width: 500px;
  margin-top: 20px;
  color: rgba(255, 255, 255, 0.66);
  font-size: 14px;
  line-height: 1.9;
}

.brand-points {
  display: grid;
  gap: 9px;
  margin-top: 30px;
}

.brand-points li {
  display: flex;
  align-items: center;
  gap: 13px;
  padding: 12px 14px;
  border: 1px solid rgba(255, 255, 255, 0.09);
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.045);
  color: rgba(255, 255, 255, 0.76);
  font-size: 13px;
  line-height: 1.6;
  backdrop-filter: blur(8px);
}

.point-index {
  display: grid;
  flex: 0 0 auto;
  place-items: center;
  width: 28px;
  height: 28px;
  border: 1px solid rgba(230, 211, 168, 0.24);
  border-radius: 50%;
  background: rgba(199, 164, 95, 0.08);
  color: #e2ca96;
  font-family: ui-monospace, Consolas, monospace;
  font-size: 11px;
}

.brand-foot {
  color: rgba(255, 255, 255, 0.38);
  font-size: 11px;
  letter-spacing: 0.06em;
}

.login-panel {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 44px 26px;
  background:
    radial-gradient(ellipse at 86% 10%, rgba(42, 91, 215, 0.26), transparent 38%),
    radial-gradient(ellipse at 92% 92%, rgba(199, 164, 95, 0.13), transparent 40%),
    radial-gradient(ellipse at 8% 90%, rgba(15, 168, 162, 0.12), transparent 36%),
    linear-gradient(160deg, #08152b 0%, #0a1c37 54%, #0c2242 100%);
  overflow: hidden;
  isolation: isolate;
}

.login-panel::before {
  position: absolute;
  right: 26px;
  bottom: 34px;
  color: rgba(255, 255, 255, 0.30);
  content: 'SECURE OPERATIONS PORTAL';
  font-size: 9px;
  font-weight: 600;
  letter-spacing: 0.20em;
  line-height: 1.4;
  pointer-events: none;
  writing-mode: vertical-rl;
}

.login-panel::after {
  position: absolute;
  right: -170px;
  bottom: -220px;
  z-index: -1;
  width: 540px;
  height: 540px;
  border: 1px solid rgba(230, 211, 168, 0.16);
  border-radius: 50%;
  box-shadow: inset 0 0 0 86px rgba(230, 211, 168, 0.035);
  content: '';
  pointer-events: none;
}

.panel-index {
  position: absolute;
  top: 24px;
  right: 32px;
  color: transparent;
  font-family: 'Source Han Serif SC', 'Songti SC', 'STSong', 'SimSun', serif;
  font-size: 92px;
  font-weight: 600;
  line-height: 1;
  pointer-events: none;
  -webkit-text-stroke: 1px rgba(230, 211, 168, 0.18);
}

.login-card {
  position: relative;
  z-index: 2;
  width: 100%;
  max-width: 438px;
  padding: 38px 38px 30px;
  border: 1px solid rgba(230, 211, 168, 0.20);
  border-radius: 24px;
  background: linear-gradient(165deg, rgba(255, 255, 255, 0.985) 0%, rgba(248, 251, 255, 0.97) 100%);
  box-shadow: 0 0 0 1px rgba(230, 211, 168, 0.08), 0 44px 110px -34px rgba(0, 0, 0, 0.72), 0 0 80px -28px rgba(42, 91, 215, 0.38);
  backdrop-filter: blur(22px);
  overflow: hidden;
  animation: login-card-in 0.65s cubic-bezier(0.22, 1, 0.36, 1) both;
}

.login-card::before {
  position: absolute;
  top: 0;
  right: 0;
  left: 0;
  height: 4px;
  background: linear-gradient(90deg, #1d3e9a 0%, #2a5bd7 42%, #c7a45f 72%, #0fa8a2 100%);
  background-size: 180% 100%;
  content: '';
  animation: login-topline 18s ease infinite;
}

.login-card::after {
  position: absolute;
  top: 23px;
  right: 25px;
  color: rgba(100, 116, 139, 0.56);
  content: 'PORTAL / 2026';
  font-size: 9px;
  font-weight: 600;
  letter-spacing: 0.16em;
  pointer-events: none;
}

.login-eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 3px 10px;
  border: 1px solid rgba(199, 164, 95, 0.24);
  border-radius: 999px;
  background: #fbf8f1;
  color: #8a6a2e;
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.16em;
}

.login-eyebrow::before {
  width: 4px;
  height: 4px;
  border-radius: 50%;
  background: #c7a45f;
  content: '';
}

.login-card h2 {
  margin-top: 14px;
  color: var(--app-heading);
  font-family: 'Source Han Serif SC', 'Songti SC', 'STSong', 'SimSun', serif;
  font-size: 34px;
  font-weight: 600;
  letter-spacing: -0.02em;
  line-height: 1.22;
}

.login-desc {
  margin: 7px 0 26px;
  color: var(--app-text-secondary);
  font-size: 13px;
}

.login-card :deep(.el-form-item) {
  margin-bottom: 19px;
}

.login-card :deep(.el-form-item__label) {
  padding-bottom: 7px;
  color: #43536b;
  font-size: 13px;
  font-weight: 600;
}

.login-card :deep(.el-input__wrapper),
.login-card :deep(.el-select__wrapper) {
  min-height: 46px;
  border-radius: 12px;
  background: #fbfcff;
}

.login-card :deep(.el-input__wrapper.is-focus),
.login-card :deep(.el-select__wrapper.is-focused) {
  background: #fff;
}

.role-full {
  width: 100%;
}

.login-button {
  width: 100%;
  height: 48px;
  margin-top: 4px;
  border-radius: 12px;
  font-size: 15px;
  letter-spacing: 0.03em;
  box-shadow: 0 14px 28px -16px rgba(42, 91, 215, 0.75);
}

.login-arrow {
  margin-left: 6px;
  font-size: 14px;
}

.login-note {
  margin-top: 22px;
  padding: 12px 14px;
  border: 1px solid rgba(42, 91, 215, 0.08);
  border-radius: 12px;
  background: #f6f9ff;
  color: var(--app-text-secondary);
  font-size: 12px;
  line-height: 1.7;
}

@keyframes brand-orbit {
  0%,
  100% {
    opacity: 0.8;
    transform: scale(1);
  }
  50% {
    opacity: 1;
    transform: scale(1.035);
  }
}

@keyframes login-topline {
  0% {
    background-position: 0% 50%;
  }
  100% {
    background-position: 180% 50%;
  }
}

@keyframes login-card-in {
  from {
    opacity: 0;
    transform: translateY(16px) scale(0.985);
  }
  to {
    opacity: 1;
    transform: translateY(0) scale(1);
  }
}

@media (max-width: 1020px) {
  .login-page {
    grid-template-columns: minmax(0, 1fr);
  }

  .login-page::after {
    display: none;
  }

  .login-brand {
    min-height: 176px;
    padding: 18px 32px;
    border-right: 0;
    border-bottom: 1px solid rgba(230, 211, 168, 0.12);
  }

  .brand-main {
    padding: 6px 0 0;
  }

  .brand-main h1 {
    max-width: 720px;
    font-size: 27px;
    line-height: 1.32;
  }

  .brand-main h1::after {
    margin-top: 10px;
  }

  .brand-desc,
  .brand-points,
  .brand-foot {
    display: none;
  }

  .login-panel {
    padding: 20px 20px 34px;
  }

  .login-card {
    max-width: 460px;
    padding: 26px 30px 22px;
    border-radius: 20px;
  }

  .login-card h2 {
    margin-top: 11px;
    font-size: 29px;
  }

  .login-desc {
    margin: 5px 0 16px;
  }

  .login-card :deep(.el-form-item) {
    margin-bottom: 14px;
  }

  .login-card :deep(.el-input__wrapper),
  .login-card :deep(.el-select__wrapper) {
    min-height: 43px;
  }

  .login-button {
    height: 46px;
  }

  .login-note {
    margin-top: 16px;
    padding: 10px 12px;
    font-size: 11px;
  }
}

@media (min-width: 1021px) and (max-width: 1380px) {
  .panel-index,
  .login-panel::before {
    display: none;
  }
}

@media (max-width: 720px) {
  .panel-index,
  .login-panel::before {
    display: none;
  }
}

@media (max-width: 600px) {
  .login-panel::before,
  .login-panel::after,
  .login-card::after,
  .panel-index,
  .brand-coordinate,
  .brand-watermark {
    display: none;
  }

  .login-brand {
    min-height: 168px;
    padding: 18px 20px;
  }
  .brand-mark {
    width: 40px;
    height: 40px;
    border-radius: 11px;
    font-size: 12px;
  }

  .brand-name {
    font-size: 17px;
  }

  .brand-sub {
    font-size: 9px;
  }

  .brand-main {
    padding: 6px 0 0;
  }

  .brand-main h1 {
    font-size: 23px;
    line-height: 1.38;
  }

  .brand-main h1::after {
    width: 42px;
    margin-top: 10px;
  }

  .login-panel {
    padding: 18px 12px 26px;
  }

  .login-card {
    padding: 24px 18px 18px;
    border-radius: 18px;
  }

  .login-card h2 {
    font-size: 26px;
  }

  .login-card :deep(.el-form-item) {
    margin-bottom: 13px;
  }

  .login-button {
    height: 44px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .login-card,
  .login-card::before,
  .login-brand::after {
    animation: none;
  }
}
</style>
