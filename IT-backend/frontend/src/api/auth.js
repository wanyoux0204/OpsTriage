import request from '@/utils/request'

/** 登录：替换演示登录后使用 */
export function login(data) {
  return request.post('/auth/login', data)
}
