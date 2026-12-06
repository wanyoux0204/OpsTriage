import { createRouter, createWebHistory } from 'vue-router'
import { ElMessage } from 'element-plus'
import AppLayout from '@/layout/AppLayout.vue'
import { TOKEN_KEY, ROLE_KEY } from '@/constants/auth'
import { ROLE } from '@/constants/ticket'

const routes = [
  {
    path: '/login',
    name: 'login',
    component: () => import('@/views/LoginView.vue'),
    meta: { title: '登录', public: true },
  },
  {
    path: '/',
    component: AppLayout,
    redirect: '/submit',
    children: [
      {
        path: 'submit',
        name: 'submit',
        component: () => import('@/views/SubmitView.vue'),
        meta: { title: '提交报修', roles: ['REPORTER'] },
      },
      {
        path: 'tickets',
        name: 'tickets',
        component: () => import('@/views/TicketListView.vue'),
        meta: { title: '工单列表', roles: ['REPORTER', 'HANDLER', 'ADMIN'] },
      },
      {
        path: 'tickets/:id',
        name: 'ticket-detail',
        component: () => import('@/views/TicketDetailView.vue'),
        meta: { title: '工单详情', roles: ['REPORTER', 'HANDLER', 'ADMIN'] },
      },
      {
        path: 'admin/config',
        name: 'admin-config',
        component: () => import('@/views/ConfigView.vue'),
        meta: { title: '后台配置', roles: ['ADMIN'] },
      },
      {
        path: 'admin/logs',
        name: 'admin-logs',
        component: () => import('@/views/LogView.vue'),
        meta: { title: '操作日志', roles: ['ADMIN'] },
      },
      {
        path: 'admin/users',
        name: 'admin-users',
        component: () => import('@/views/UserView.vue'),
        meta: { title: '用户与权限管理', roles: ['ADMIN'] },
      },
    ],
  },
  {
    path: '/:pathMatch(.*)*',
    redirect: '/submit',
  },
]

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes,
  scrollBehavior() {
    return { top: 0 }
  },
})

/**
 * 路由守卫：
 * 1. 未登录只能进入登录页；
 * 2. 按 meta.roles 做前端角色拦截（仅提升体验，真正权限在后端校验）；
 * 3. 已登录访问登录页时回到当前角色首页。
 */
router.beforeEach((to) => {
  const token = sessionStorage.getItem(TOKEN_KEY)
  const role = sessionStorage.getItem(ROLE_KEY) || 'REPORTER'
  const home = ROLE[role]?.home || '/tickets'

  if (to.meta.public) {
    if (to.name === 'login' && token) return home
    return true
  }

  if (!token) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }

  if (Array.isArray(to.meta.roles) && !to.meta.roles.includes(role)) {
    ElMessage.warning('当前角色无权访问该页面')
    return home
  }

  return true
})

router.afterEach((to) => {
  const appTitle = import.meta.env.VITE_APP_TITLE || 'IT 运维工单系统'
  document.title = to.meta.title ? `${to.meta.title} · ${appTitle}` : appTitle
})

export default router
