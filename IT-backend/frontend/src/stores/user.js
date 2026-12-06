import { defineStore } from 'pinia'
import { ROLE } from '@/constants/ticket'
import { TOKEN_KEY, ROLE_KEY, USER_KEY } from '@/constants/auth'

const DEMO_USERS = {
  REPORTER: { account: 'zhangsan', name: '张三', employeeId: 'E1001', dept: '财务部' },
  HANDLER: { account: 'liwei', name: '李伟', employeeId: 'E2001', dept: '网络组' },
  ADMIN: { account: 'admin', name: '系统管理员', employeeId: 'E9001', dept: 'IT 运维组' },
}

function readUser() {
  try {
    const raw = sessionStorage.getItem(USER_KEY)
    return raw ? JSON.parse(raw) : null
  } catch {
    return null
  }
}

function readRole() {
  return sessionStorage.getItem(ROLE_KEY) || 'REPORTER'
}

const EMPTY_USER = { account: '', name: '', employeeId: '', dept: '' }
const SESSION_VERSION = '2'
const SESSION_VERSION_KEY = 'it_ticket_session_version'
const LEGACY_LOCAL_AUTH_CLEARED = 'it_ticket_legacy_local_auth_cleared'

function clearLegacyLocalAuth() {
  // 旧版本把登录态放在 localStorage，所有标签页共享；升级后统一改用 sessionStorage
  try {
    if (localStorage.getItem(LEGACY_LOCAL_AUTH_CLEARED) === '1') return
    localStorage.removeItem(TOKEN_KEY)
    localStorage.removeItem(ROLE_KEY)
    localStorage.removeItem(USER_KEY)
    localStorage.setItem(LEGACY_LOCAL_AUTH_CLEARED, '1')
  } catch {
    // localStorage 不可用时不阻断登录
  }
}
clearLegacyLocalAuth()

function readInitialUser() {
  // 只在版本升级时清理一次当前标签页的旧缓存
  if (sessionStorage.getItem(SESSION_VERSION_KEY) !== SESSION_VERSION) {
    sessionStorage.removeItem(TOKEN_KEY)
    sessionStorage.removeItem(ROLE_KEY)
    sessionStorage.removeItem(USER_KEY)
    sessionStorage.setItem(SESSION_VERSION_KEY, SESSION_VERSION)
    return { ...EMPTY_USER }
  }
  return readUser() || { ...EMPTY_USER }
}

export const useUserStore = defineStore('user', {
  state: () => {
    const user = readInitialUser()
    return {
      token: sessionStorage.getItem(TOKEN_KEY) || '',
      role: readRole(),
      user,
    }
  },

  getters: {
    isLoggedIn: (state) => Boolean(state.token),
    roleLabel: (state) => ROLE[state.role]?.label || '未知角色',
    homePath: (state) => ROLE[state.role]?.home || '/tickets',
  },

  actions: {
    /**
     * 演示登录：不校验密码，只用于预览三种角色。
     * 后续替换为 POST /api/auth/login，并把返回的 token、role、dept 写入 store。
     */
    loginDemo({ username, role = 'REPORTER', user = null }) {
      const roleMeta = ROLE[role] || ROLE.REPORTER
      const demo = DEMO_USERS[role] || DEMO_USERS.REPORTER
      this.token = `demo-token-${Date.now()}`
      this.role = role
      this.user = {
        account: user?.account || username || demo.account,
        name: user?.name || demo.name,
        employeeId: user?.employeeId || demo.employeeId,
        dept: user?.dept || roleMeta.dept || demo.dept,
      }
      sessionStorage.setItem(TOKEN_KEY, this.token)
      sessionStorage.setItem(ROLE_KEY, this.role)
      sessionStorage.setItem(USER_KEY, JSON.stringify(this.user))
      sessionStorage.setItem(SESSION_VERSION_KEY, SESSION_VERSION)
    },

    /**
     * 真实登录成功后写入会话。
     * 账号、姓名、工号、部门全部来自后端登录返回，不再用角色演示资料兜底，
     * 否则任何报修人都会显示成演示账号“张三”。
     */
    loginWithApi(payload) {
      const role = ROLE[payload.role] ? payload.role : 'REPORTER'
      this.token = payload.token
      this.role = role
      this.user = {
        account: payload.account || payload.username || '',
        name: payload.name || payload.realName || '',
        employeeId: payload.employeeId || payload.employeeNo || '',
        dept: payload.dept || '',
      }
      sessionStorage.setItem(TOKEN_KEY, this.token)
      sessionStorage.setItem(ROLE_KEY, this.role)
      sessionStorage.setItem(USER_KEY, JSON.stringify(this.user))
      sessionStorage.setItem(SESSION_VERSION_KEY, SESSION_VERSION)
    },

    setRole(role) {
      if (!ROLE[role]) return
      const demo = DEMO_USERS[role] || DEMO_USERS.REPORTER
      this.role = role
      this.user = {
        ...this.user,
        name: demo.name,
        employeeId: demo.employeeId,
        dept: ROLE[role].dept || demo.dept,
      }
      sessionStorage.setItem(ROLE_KEY, role)
      sessionStorage.setItem(USER_KEY, JSON.stringify(this.user))
    },

    logout() {
      this.token = ''
      this.role = 'REPORTER'
      this.user = { ...EMPTY_USER }
      sessionStorage.removeItem(TOKEN_KEY)
      sessionStorage.removeItem(ROLE_KEY)
      sessionStorage.removeItem(USER_KEY)
    },
  },
})
