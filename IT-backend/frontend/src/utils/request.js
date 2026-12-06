import axios from 'axios'
import { ElMessage } from 'element-plus'
import { ERROR_CODE_MESSAGES } from '@/constants/ticket'
import { TOKEN_KEY, ROLE_KEY, USER_KEY } from '@/constants/auth'

/**
 * 统一请求实例。
 * 后端响应结构（工单服务与 Python 能力服务一致）：
 * { code, errCode, message, data, requestId }
 */
const service = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api',
  timeout: 15000,
})

service.interceptors.request.use(
  (config) => {
    const token = sessionStorage.getItem(TOKEN_KEY)
    if (token) {
      config.headers.Authorization = `Bearer ${token}`
    }
    return config
  },
  (error) => Promise.reject(error),
)

function resolveErrorMessage(payload) {
  if (!payload) return '请求失败，请稍后重试'
  return (
    payload.message ||
    (payload.errCode && ERROR_CODE_MESSAGES[payload.errCode]) ||
    (payload.code !== undefined && ERROR_CODE_MESSAGES[payload.code]) ||
    '请求失败，请稍后重试'
  )
}

/**
 * 登录态失效统一处理：清掉本地会话并回到登录页，避免每个页面各自展示一条 403 报错。
 * 用整页跳转而不是 router，避免 request.js 反向依赖路由模块。
 */
function redirectToLogin() {
  sessionStorage.removeItem(TOKEN_KEY)
  sessionStorage.removeItem(ROLE_KEY)
  sessionStorage.removeItem(USER_KEY)
  const { pathname, search, hash } = window.location
  if (pathname.startsWith('/login')) return
  const redirect = encodeURIComponent(`${pathname}${search}${hash}`)
  window.location.replace(`/login?redirect=${redirect}`)
}

service.interceptors.response.use(
  (response) => {
    const body = response.data
    // 非统一结构（例如文件流）直接返回
    if (!body || typeof body !== 'object' || !('code' in body)) {
      return body
    }
    if (body.code === 0) {
      return body.data
    }
    if (body.errCode === 'UNAUTHORIZED' || body.code === 4003) {
      ElMessage.warning('登录已过期，请重新登录')
      redirectToLogin()
      return Promise.reject(Object.assign(new Error('登录已过期'), { payload: body, toastShown: true }))
    }
    const message = resolveErrorMessage(body)
    const suffix = body.code === 5001 && body.requestId ? `（错误号 ${body.requestId}）` : ''
    const quietCodes = Array.isArray(response.config?.quietCodes) ? response.config.quietCodes : []
    if (!quietCodes.includes(body.code)) {
      ElMessage.error(`${message}${suffix}`)
    }
    // toastShown 标记避免页面再次弹出同一条错误提示；quietCodes 只关闭 toast，错误仍交给页面处理
    return Promise.reject(Object.assign(new Error(message), { payload: body, toastShown: true }))
  },
  (error) => {
    const status = error.response?.status
    const body = error.response?.data
    // 后端把未登录/过期报成 401 + code 4003，这里按 payload 判断，避免误当普通越权
    const unauthorized = status === 401 || body?.errCode === 'UNAUTHORIZED' || body?.code === 4003
    let message = body && typeof body === 'object' && 'code' in body ? resolveErrorMessage(body) : ''

    if (!message) {
      if (status === 401) message = '登录状态已失效，请重新登录'
      else if (status === 403) message = '无权限访问该资源'
      else if (status === 404) message = '请求的资源不存在'
      else if (status >= 500) message = '服务暂时不可用，请稍后重试'
      else if (error.code === 'ECONNABORTED') message = '请求超时，请稍后重试'
      else message = '网络异常，请检查网络后重试'
    }

    // 页面常直接展示 error.message，这里同步成可读文案，避免出现 axios 的英文原文
    error.message = message
    if (unauthorized) {
      ElMessage.warning('登录已过期，请重新登录')
      redirectToLogin()
    } else {
      ElMessage.error(message)
    }
    error.toastShown = true
    return Promise.reject(error)
  },
)

export default service
