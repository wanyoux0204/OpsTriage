import request from '@/utils/request'

const CV_BASE = import.meta.env.VITE_CV_BASE_URL || '/api/cv'

/**
 * CV 识别预览。
 * - 3 秒超时，不重试；超时或失败由页面切换到“降级”分支
 * - baseURL 置为 '/'，让请求直接走 /api/cv/predict，由 Vite / Nginx 转发到 CV 服务
 */
export function predictImage(file, timeout = 3000) {
  const formData = new FormData()
  formData.append('file', file)
  return request.post(`${CV_BASE}/predict`, formData, { baseURL: '/', timeout })
}

export function checkCvHealth() {
  return request.get(`${CV_BASE}/health`, { baseURL: '/', timeout: 3000 })
}
