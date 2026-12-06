<script setup>
import { computed } from 'vue'
import { RouterView, useRoute, useRouter } from 'vue-router'
import { ArrowDown, SwitchButton } from '@element-plus/icons-vue'
import { useUserStore } from '@/stores/user'

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()

const pageTitle = computed(() => route.meta.title || '工作台')
const displayName = computed(() => userStore.user?.name || '当前用户')

const pageProfile = computed(() => {
  if (route.path === '/submit') {
    return {
      kicker: 'SERVICE DESK / INTAKE',
      subtitle: '上传现场截图并描述故障，系统将完成识别、分派与流转跟踪。',
      order: '02',
    }
  }
  if (route.path.startsWith('/tickets/')) {
    return {
      kicker: 'SERVICE DESK / CASE FILE',
      subtitle: '查看工单全生命周期信息、处理凭证与状态流转记录。',
      order: '03',
    }
  }
  const profiles = {
    '/tickets': {
      kicker: 'SERVICE DESK / QUEUE',
      subtitle: '在所属工作范围内筛选、跟踪并处理运维工单。',
      order: '01',
    },
    '/admin/config': {
      kicker: 'GOVERNANCE / CONFIGURATION',
      subtitle: '维护识别阈值、分派规则与 SLA 时限等运行参数。',
      order: '04',
    },
    '/admin/logs': {
      kicker: 'GOVERNANCE / AUDIT TRAIL',
      subtitle: '审计系统关键操作、工单状态变更与数据导出记录。',
      order: '05',
    },
    '/admin/users': {
      kicker: 'GOVERNANCE / ACCESS',
      subtitle: '管理账号、部门归属与角色权限边界。',
      order: '06',
    },
  }
  return profiles[route.path] || {
    kicker: 'IT SERVICE DESK / WORKSPACE',
    subtitle: '统一处理运维请求、配置与审计工作。',
    order: '00',
  }
})

const scopeLabel = computed(() => {
  if (userStore.role === 'ADMIN') return '全域视图'
  if (userStore.role === 'HANDLER') {
    return userStore.user?.dept ? `${userStore.user.dept}视图` : '部门视图'
  }
  return '个人工作台'
})

const now = new Date()
const dateLabel = `${now.getFullYear()}.${String(now.getMonth() + 1).padStart(2, '0')}.${String(now.getDate()).padStart(2, '0')}`
const weekdayLabel = new Intl.DateTimeFormat('zh-CN', { weekday: 'long' }).format(now)
const isMock = import.meta.env.VITE_USE_MOCK === 'true'

const navItems = computed(() => {
  const items = [
    { path: '/submit', title: '提交报修', roles: ['REPORTER'] },
    { path: '/tickets', title: '工单列表', roles: ['REPORTER', 'HANDLER', 'ADMIN'] },
    { path: '/admin/config', title: '后台配置', roles: ['ADMIN'] },
    { path: '/admin/logs', title: '操作日志', roles: ['ADMIN'] },
    { path: '/admin/users', title: '用户与权限管理', roles: ['ADMIN'] },
  ]
  return items.filter((item) => item.roles.includes(userStore.role))
})

function handleNavigate(path) {
  if (path === route.path) return
  router.push(path)
}

function handleLogout() {
  userStore.logout()
  router.push('/login')
}
</script>

<template>
  <div class="app-shell">
    <header class="app-header">
      <el-dropdown trigger="click" @command="handleNavigate">
        <button class="brand-button" type="button">
          <span class="brand-name">IT 运维工单系统</span>
          <span class="brand-divider">/</span>
          <span class="brand-page">工作台</span>
          <el-icon class="brand-arrow"><ArrowDown /></el-icon>
        </button>
        <template #dropdown>
          <el-dropdown-menu>
            <el-dropdown-item
              v-for="item in navItems"
              :key="item.path"
              :command="item.path"
              :disabled="item.path === route.path"
            >
              {{ item.title }}
            </el-dropdown-item>
          </el-dropdown-menu>
        </template>
      </el-dropdown>

      <div class="header-right">
        <span class="user-role">{{ userStore.roleLabel }}：{{ displayName }}</span>
        <span class="header-sep">|</span>
        <button class="logout-link" type="button" @click="handleLogout">
          <el-icon><SwitchButton /></el-icon>
          <span>退出</span>
        </button>
      </div>
    </header>

    <main class="app-main">
      <section class="workspace-masthead" aria-labelledby="workspace-title">
        <div class="workspace-masthead-inner">
          <div class="workspace-masthead-copy">
            <p class="masthead-kicker">
              <span class="masthead-kicker-rule"></span>
              {{ pageProfile.kicker }}
            </p>
            <h1 id="workspace-title">{{ pageTitle }}</h1>
            <p class="masthead-subtitle">{{ pageProfile.subtitle }}</p>
          </div>
          <div class="workspace-masthead-aside">
            <div class="masthead-meta">
              <span class="masthead-scope">工作范围 · {{ scopeLabel }}</span>
              <span class="masthead-date">{{ dateLabel }} · {{ weekdayLabel }}</span>
              <span v-if="isMock" class="masthead-mode">DEMO DATA</span>
            </div>
            <span class="masthead-serial" aria-hidden="true">{{ pageProfile.order }}</span>
          </div>
        </div>
      </section>
      <RouterView />
    </main>
  </div>
</template>

<style scoped>
.app-shell {
  display: flex;
  flex-direction: column;
  min-height: 100%;
}

.app-header {
  position: sticky;
  top: 0;
  z-index: 30;
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  justify-content: space-between;
  gap: 24px;
  height: var(--app-header-height);
  padding: 0 30px;
  border-bottom: 1px solid rgba(199, 164, 95, 0.18);
  background: var(--app-gradient-brand);
  box-shadow: 0 10px 30px -22px rgba(7, 18, 38, 0.65);
  overflow: hidden;
  isolation: isolate;
}

.app-header::before {
  position: absolute;
  inset: 0;
  z-index: -1;
  background-image:
    linear-gradient(rgba(255, 255, 255, 0.035) 1px, transparent 1px),
    linear-gradient(90deg, rgba(255, 255, 255, 0.035) 1px, transparent 1px);
  background-size: 34px 34px;
  content: '';
  mask-image: linear-gradient(90deg, rgba(0, 0, 0, 0.45), transparent 58%);
  pointer-events: none;
}

.app-header::after {
  position: absolute;
  top: -160px;
  right: 9%;
  z-index: -1;
  width: 460px;
  height: 460px;
  border-radius: 50%;
  background: radial-gradient(circle, rgba(42, 91, 215, 0.30), transparent 66%);
  content: '';
  pointer-events: none;
}

.brand-button {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 0;
  border: 0;
  background: transparent;
  color: #fff;
  cursor: pointer;
  font-family: var(--el-font-family);
  text-align: left;
}

.brand-button::before {
  display: grid;
  flex: 0 0 auto;
  place-items: center;
  width: 38px;
  height: 38px;
  border: 1px solid rgba(230, 211, 168, 0.28);
  border-radius: 11px;
  background: linear-gradient(135deg, rgba(42, 91, 215, 0.95), rgba(15, 168, 162, 0.76));
  box-shadow: 0 8px 20px -12px rgba(15, 168, 162, 0.7), inset 0 1px 0 rgba(255, 255, 255, 0.24);
  color: #fff;
  content: 'IT';
  font-size: 12px;
  font-weight: 800;
  letter-spacing: 0.08em;
}

.brand-name {
  font-size: 18px;
  font-weight: 700;
  letter-spacing: 0.02em;
  line-height: 1.3;
  white-space: nowrap;
}

.brand-divider {
  color: rgba(255, 255, 255, 0.32);
  font-size: 14px;
}

.brand-page {
  padding: 3px 10px;
  border: 1px solid rgba(255, 255, 255, 0.12);
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.07);
  color: rgba(255, 255, 255, 0.78);
  font-size: 13px;
  font-weight: 500;
  line-height: 1.5;
  white-space: nowrap;
}

.brand-arrow {
  margin-left: 1px;
  color: rgba(255, 255, 255, 0.55);
  font-size: 11px;
}

.header-right {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  gap: 12px;
  padding: 7px 14px;
  border: 1px solid rgba(255, 255, 255, 0.13);
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.07);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.08);
  color: #fff;
  font-size: 14px;
  white-space: nowrap;
}

.user-role {
  color: rgba(255, 255, 255, 0.92);
}

.header-sep {
  color: rgba(255, 255, 255, 0.26);
}

.logout-link {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 8px;
  border: 0;
  border-radius: 999px;
  background: transparent;
  color: rgba(255, 255, 255, 0.84);
  cursor: pointer;
  font-family: var(--el-font-family);
  font-size: 13px;
  transition: background 0.18s ease, color 0.18s ease;
}

.logout-link:hover {
  background: rgba(255, 255, 255, 0.10);
  color: #fff;
}

.app-main {
  flex: 1 1 auto;
  min-width: 0;
}

/* 页面级编辑式标题区 */
.workspace-masthead {
  position: relative;
  width: 100%;
  max-width: 1600px;
  margin: 0 auto;
  padding: 34px 32px 24px;
}

.workspace-masthead::before {
  position: absolute;
  top: -72px;
  right: 8%;
  width: 320px;
  height: 210px;
  background: radial-gradient(ellipse, rgba(199, 164, 95, 0.10), transparent 68%);
  content: '';
  pointer-events: none;
}

.workspace-masthead::after {
  position: absolute;
  right: 32px;
  bottom: 0;
  left: 32px;
  height: 1px;
  background: linear-gradient(90deg, rgba(199, 164, 95, 0.42), rgba(42, 91, 215, 0.10) 42%, transparent 82%);
  content: '';
}

.workspace-masthead-inner {
  position: relative;
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 36px;
}

.workspace-masthead-copy {
  max-width: 760px;
}

.masthead-kicker {
  display: flex;
  align-items: center;
  gap: 10px;
  color: #8a6a2e;
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.17em;
  line-height: 1.5;
}

.masthead-kicker-rule {
  width: 28px;
  height: 1.5px;
  border-radius: 999px;
  background: linear-gradient(90deg, #c7a45f, rgba(199, 164, 95, 0.18));
}

.workspace-masthead h1 {
  margin-top: 9px;
  color: var(--app-heading);
  font-family: 'Source Han Serif SC', 'Songti SC', 'STSong', 'SimSun', serif;
  font-size: clamp(32px, 2.8vw, 43px);
  font-weight: 600;
  letter-spacing: -0.015em;
  line-height: 1.14;
}

.masthead-subtitle {
  max-width: 620px;
  margin-top: 10px;
  color: var(--app-text-secondary);
  font-size: 13px;
  line-height: 1.75;
}

.workspace-masthead-aside {
  display: flex;
  flex: 0 0 auto;
  align-items: flex-end;
  gap: 24px;
  padding-bottom: 3px;
}

.masthead-meta {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 6px;
  padding-bottom: 2px;
}

.masthead-scope {
  color: #7b8799;
  font-size: 10px;
  font-weight: 600;
  letter-spacing: 0.10em;
}

.masthead-date {
  color: var(--app-text);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.masthead-mode {
  display: inline-flex;
  padding: 2px 9px;
  border: 1px solid rgba(199, 164, 95, 0.28);
  border-radius: 999px;
  background: #fbf7ee;
  color: #8a6a2e;
  font-size: 9px;
  font-weight: 700;
  letter-spacing: 0.12em;
  line-height: 18px;
}

.masthead-serial {
  color: #c7a45f;
  font-family: 'Source Han Serif SC', 'Songti SC', 'STSong', 'SimSun', serif;
  font-size: 48px;
  font-weight: 500;
  letter-spacing: 0.02em;
  line-height: 0.9;
  opacity: 0.72;
}

@media (max-width: 900px) {
  .workspace-masthead {
    padding: 26px 32px 18px;
  }

  .workspace-masthead::before {
    display: none;
  }

  .workspace-masthead::after {
    right: 32px;
    left: 32px;
  }

  .workspace-masthead-inner {
    gap: 20px;
  }

  .workspace-masthead h1 {
    font-size: 30px;
  }

  .masthead-meta {
    display: none;
  }

  .masthead-serial {
    font-size: 34px;
    padding-bottom: 2px;
  }
}

@media (max-width: 768px) {
  .workspace-masthead {
    padding: 23px 16px 16px;
  }

  .workspace-masthead::after {
    right: 16px;
    left: 16px;
  }
}

@media (max-width: 640px) {
  .workspace-masthead {
    padding: 20px 16px 14px;
  }

  .workspace-masthead::after {
    right: 16px;
    left: 16px;
  }

  .workspace-masthead-aside {
    display: none;
  }

  .workspace-masthead h1 {
    margin-top: 7px;
    font-size: 25px;
  }

  .masthead-kicker {
    font-size: 9px;
    letter-spacing: 0.14em;
  }

  .masthead-subtitle {
    display: none;
  }
}

@media (max-width: 900px) {
  .app-header {
    gap: 12px;
    padding: 0 18px;
  }

  .brand-button {
    gap: 8px;
  }

  .brand-button::before {
    width: 34px;
    height: 34px;
    border-radius: 10px;
  }

  .brand-name {
    font-size: 16px;
  }

  .brand-page {
    padding: 3px 9px;
    font-size: 12px;
  }

  .header-right {
    gap: 8px;
    padding: 6px 10px;
    font-size: 13px;
  }
}

@media (max-width: 640px) {
  .brand-divider,
  .brand-page,
  .brand-arrow {
    display: none;
  }

  .brand-name {
    font-size: 15px;
  }

  .user-role {
    max-width: 108px;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .logout-link span {
    display: none;
  }

  .header-sep {
    display: none;
  }
}
</style>
