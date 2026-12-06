import request from '@/utils/request'

/** 操作日志：page、size、operator(用户ID)、objectType、action、from、to */
export function getOperationLogs(params) {
  return request.get('/log', { params })
}

/** 日志筛选项：库里真实存在的操作类型与对象类型 */
export function getOperationLogOptions() {
  return request.get('/log/options')
}
