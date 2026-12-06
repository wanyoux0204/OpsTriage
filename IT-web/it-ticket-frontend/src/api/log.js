import request from '@/utils/request'

/** 操作日志：operator、from、to、objectType */
export function getOperationLogs(params) {
  return request.get('/log', { params })
}
