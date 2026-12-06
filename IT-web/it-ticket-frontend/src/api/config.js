import request from '@/utils/request'

/** 读取配置：后端未定义时可按 items[] 或 groups[] 返回，服务层会做兼容。 */
export function getConfig(params) {
  return request.get('/config', { params })
}

/** 参数配置：key、value；修改仅对新工单生效 */
export function updateConfig(data) {
  return request.put('/config', data)
}

/** 删除配置项；后端也可改为逻辑停用 */
export function deleteConfig(key) {
  return request.delete(`/config/${encodeURIComponent(key)}`)
}
