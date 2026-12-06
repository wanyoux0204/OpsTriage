import request from '@/utils/request'

/** 用户列表：建议后端返回 records[] 或 items[]。 */
export function getUsers(params) {
  return request.get('/user', { params })
}

/** 用户与权限：userId、dept、role、status */
export function updateUser(data) {
  return request.put('/user', data)
}

/** 新增用户：文档未列出，联调时按后端实际字段调整。 */
export function createUser(data) {
  return request.post('/user', data)
}

/** 删除用户：建议后端做逻辑删除，保留历史工单与日志引用 */
export function deleteUser(account, reason = '') {
  return request.delete(`/user/${encodeURIComponent(account)}`, { data: { reason } })
}
