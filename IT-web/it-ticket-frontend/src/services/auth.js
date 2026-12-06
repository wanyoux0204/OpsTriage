import { login } from '@/api/auth'
import { USE_MOCK, mockDelay } from './mode'

/**
 * 真实登录。
 * 文档返回 token、role、dept；name/employeeId 若后端未返回，由 store 用角色演示资料补齐。
 */
export async function loginWithPassword({ username, password, role }) {
  if (USE_MOCK) {
    await mockDelay(120)
    return null
  }
  const data = await login({ username, password, role })
  if (!data?.token) {
    throw new Error('登录接口未返回 token')
  }
  return {
    token: data.token,
    role: data.role || role,
    dept: data.dept,
    name: data.name,
    employeeId: data.employeeId,
    account: data.account || username,
  }
}
