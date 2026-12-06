import request from '@/utils/request'

const NLP_BASE = import.meta.env.VITE_NLP_BASE_URL || '/api/nlp'

/**
 * NLP 优先级判断。
 * 请求体：text、affectedScope；响应：urgency、keywords、basis。
 * 说明：部分实现会由 Java 工单服务在创建工单时内部调用；
 * 如果后端不开放前端直调，只需要保留本文件、页面不调用即可。
 */
export function predictUrgency(data, timeout = 3000) {
  return request.post(`${NLP_BASE}/urgency`, data, { baseURL: '/', timeout })
}

export function checkNlpHealth() {
  return request.get(`${NLP_BASE}/health`, { baseURL: '/', timeout: 3000 })
}
