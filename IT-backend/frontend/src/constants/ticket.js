/**
 * 工单领域常量，口径与《需求规格说明书 V0.3》《概要设计说明书 V0.1》一致。
 * 页面展示统一使用中文，接口传参统一使用英文常量。
 */

export const TICKET_STATUS = {
  PENDING: { label: '待受理', type: 'warning' },
  ASSIGNED: { label: '已分派', type: 'primary' },
  PROCESSING: { label: '处理中', type: 'primary' },
  DONE: { label: '已完成', type: 'success' },
  RATED: { label: '已评价', type: 'info' },
  CANCELLED: { label: '已撤销', type: 'info' },
}

export const TICKET_STATUS_OPTIONS = Object.entries(TICKET_STATUS).map(([value, meta]) => ({
  value,
  ...meta,
}))

export const URGENCY = {
  LOW: { label: '轻微', type: 'info' },
  MEDIUM: { label: '一般', type: 'warning' },
  HIGH: { label: '严重', type: 'danger' },
}

export const URGENCY_OPTIONS = Object.entries(URGENCY).map(([value, meta]) => ({
  value,
  ...meta,
}))

export const QUEUE_DEPT = '值班网管队列'
export const QUEUE_HANDLER_NAME = '值班网管'
/** 值班队列的部门存在“值班网管 / 值班网管队列”两种写法，统一视为同一共享池；“值班网关”用于兼容手工录入误差。 */
export const QUEUE_DEPTS = [QUEUE_HANDLER_NAME, QUEUE_DEPT, '值班网关']

export function isQueueDept(dept) {
  return QUEUE_DEPTS.includes(dept)
}

export const CATEGORY_MAJOR = {
  DEVICE: { label: '设备', dept: '桌面运维组', rule: 'R-DEV-01' },
  NETWORK: { label: '网络', dept: '网络组', rule: 'R-NET-01' },
  ENVIRONMENT: { label: '环境', dept: '后勤支持', rule: 'R-ENV-01' },
  OTHER: { label: '其他', dept: QUEUE_DEPT, rule: 'R-OTH-01' },
}

export const CATEGORY_MAJOR_OPTIONS = Object.entries(CATEGORY_MAJOR).map(([value, meta]) => ({
  value,
  ...meta,
}))

/** 八个细标签，用于展示、标注与样本积累；写入工单时映射为四个大类 */
export const LABEL_SUB = {
  SYSTEM_CRASH: '系统蓝屏或崩溃',
  APP_ERROR: '系统或软件报错弹窗',
  NETWORK: '网络异常',
  PRINTER: '打印机故障',
  DISK: '磁盘空间不足',
  ACCOUNT: '账号与权限异常',
  HARDWARE: '硬件异常',
  OTHER: '其他或非故障图片',
}

export const ROLE = {
  REPORTER: { label: '报修人', home: '/submit', dept: '财务部' },
  HANDLER: { label: '处理人', home: '/tickets', dept: 'IT 运维组' },
  ADMIN: { label: '管理员', home: '/tickets', dept: 'IT 运维组' },
}

/** 新增用户时可选的部门；值班队列统一使用“值班网管队列”，旧数据中的其他写法由 isQueueDept 兼容。 */
export const DEPARTMENTS = [
  '财务部',
  'IT 运维组',
  '桌面运维组',
  '网络组',
  '后勤支持',
  '值班网管队列',
]

export const ROLE_OPTIONS = Object.entries(ROLE).map(([value, meta]) => ({
  value,
  ...meta,
}))

/**
 * 业务错误码，取自概要设计 5.4。
 * errCode 用于语义识别，code 用于分支判断，前端优先展示 message。
 */
export const ERROR_CODE_MESSAGES = {
  SUCCESS: '操作成功',
  PARAM_INVALID: '参数校验失败',
  FILE_INVALID: '文件类型或大小不合法',
  DUPLICATE_TICKET: '疑似重复工单',
  AI_UNAVAILABLE: '识别服务暂时不可用',
  LOW_CONFIDENCE: '识别置信度较低，建议人工确认',
  STATE_TRANSITION_INVALID: '当前状态不允许该操作',
  RETURN_LIMIT_EXCEEDED: '退回次数已达上限',
  FORBIDDEN: '无权限访问该资源',
  UNAUTHORIZED: '登录已过期，请重新登录',
  ACCOUNT_DISABLED: '账号已停用',
  INTERNAL_ERROR: '服务内部错误',
  1001: '参数校验失败',
  1002: '文件类型或大小不合法',
  1003: '疑似重复工单',
  2001: '识别服务暂时不可用',
  2002: '识别置信度较低，建议人工确认',
  3001: '当前状态不允许该操作',
  3002: '退回次数已达上限',
  4001: '无权限访问该资源',
  4002: '账号已停用',
  4003: '登录已过期，请重新登录',
  5001: '服务内部错误',
}

export const FILE_RULES = {
  maxSize: 5 * 1024 * 1024,
  accept: ['image/jpeg', 'image/png'],
  acceptText: '仅支持 jpg / png',
  sizeText: '单张不超过 5MB',
}

export const PAGE_SIZE = {
  default: 10,
  max: 200,
}

export const CONFIDENCE_THRESHOLD = 0.6

/** 允许的状态流转，供详情页计算按钮可用性 */
export const STATUS_TRANSITIONS = {
  PENDING: ['PROCESSING', 'CANCELLED'],
  ASSIGNED: ['PROCESSING', 'CANCELLED', 'PENDING'],
  PROCESSING: ['DONE', 'PENDING'],
  DONE: ['RATED'],
  RATED: [],
  CANCELLED: [],
}
