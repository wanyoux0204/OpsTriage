import request from '@/utils/request'

/** 创建工单：需要 idempotencyKey、fileId、description、category、urgencyHint */
export function createTicket(data, config = {}) {
  return request.post('/ticket/create', data, config)
}

/** 工单列表：page、size、status、category、urgency */
export function getTicketList(params) {
  return request.get('/ticket/list', { params })
}

/** 工单详情：返回工单字段、识别结果、附件与流转时间线 */
export function getTicketDetail(id) {
  return request.get(`/ticket/${id}`)
}

/** 分派与改派：ticketId、handlerId、reason */
export function dispatchTicket(data) {
  return request.post('/ticket/dispatch', data)
}

/** 状态流转：from、to、opinion */
export function transitionTicket(id, data) {
  return request.post(`/ticket/${id}/transition`, data)
}

/** 处理结果：opinion、photoIds */
export function submitTicketResult(id, data) {
  return request.put(`/ticket/${id}/result`, data)
}

/** 评价：score、content */
export function rateTicket(id, data) {
  return request.post(`/ticket/${id}/rate`, data)
}
