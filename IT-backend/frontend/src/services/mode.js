/**
 * 接口模式开关。
 * VITE_USE_MOCK=true：使用本地演示数据，保证后端未启动时页面可演示。
 * VITE_USE_MOCK=false：走 src/api 下的真实接口。
 */
function readFlag(value, fallback) {
  if (value === undefined || value === '') return fallback
  return String(value).toLowerCase() !== 'false'
}

export const USE_MOCK = readFlag(import.meta.env.VITE_USE_MOCK, true)
export const IS_REAL_API = !USE_MOCK

/**
 * CV 可以单独切真实服务：当 Java 工单服务或 NLP 还没就绪时，
 * 登录/工单仍走 mock，只把截图识别接到 8001 的 CV 服务。
 */
export const USE_MOCK_CV = readFlag(import.meta.env.VITE_CV_USE_MOCK, USE_MOCK)
export const IS_REAL_CV = !USE_MOCK_CV

/** 让 mock 分支也有稳定的异步时序，页面 loading 态不会一闪而过。 */
export function mockDelay(ms = 260) {
  return new Promise((resolve) => window.setTimeout(resolve, ms))
}
