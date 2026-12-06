import dayjs from 'dayjs'
import { TOKEN_KEY } from '@/constants/auth'
import { CATEGORY_MAJOR, LABEL_SUB, PAGE_SIZE, QUEUE_DEPT, TICKET_STATUS } from '@/constants/ticket'
import { MOCK_TICKETS, findMockTicket } from '@/mock/tickets'
import { getCreatedTicket, getLatestCreatedTicket, saveCreatedTicket } from '@/utils/localTicket'
import { uploadFile } from '@/api/file'
import { predictImage } from '@/api/cv'
import { predictUrgency } from '@/api/nlp'
import {
  createTicket,
  dispatchTicket,
  getTicketDetail,
  getTicketList,
  rateTicket,
  submitTicketResult,
  transitionTicket,
} from '@/api/ticket'
import { USE_MOCK, USE_MOCK_CV, mockDelay } from './mode'
import { appendOperationLog } from './admin'

const LABEL_TEXT = {
  SYSTEM_CRASH: LABEL_SUB.SYSTEM_CRASH,
  APP_ERROR: LABEL_SUB.APP_ERROR,
  NETWORK: LABEL_SUB.NETWORK,
  PRINTER: LABEL_SUB.PRINTER,
  DISK: LABEL_SUB.DISK,
  ACCOUNT: LABEL_SUB.ACCOUNT,
  HARDWARE: LABEL_SUB.HARDWARE,
  OTHER: LABEL_SUB.OTHER,
}

const LABEL_TO_CATEGORY_OPTION = {
  NETWORK: '网络异常',
  SYSTEM_CRASH: '系统蓝屏或崩溃',
  APP_ERROR: '系统或软件报错弹窗',
  PRINTER: '打印机故障',
  DISK: '磁盘空间不足',
  ACCOUNT: '账号与权限异常',
  HARDWARE: '硬件异常',
  OTHER: '其他或非故障图片',
}

const CATEGORY_OPTION_TO_MAJOR = {
  网络异常: 'NETWORK',
  系统蓝屏或崩溃: 'DEVICE',
  系统或软件报错弹窗: 'DEVICE',
  打印机故障: 'DEVICE',
  磁盘空间不足: 'DEVICE',
  账号与权限异常: 'OTHER',
  硬件异常: 'DEVICE',
  环境设施: 'ENVIRONMENT',
  其他或非故障图片: 'OTHER',
}

const DEVICE_TYPE_BY_LABEL = {
  SYSTEM_CRASH: '办公终端',
  APP_ERROR: '办公终端',
  NETWORK: '网络设备',
  PRINTER: '打印机',
  DISK: '办公终端',
  ACCOUNT: '账号系统',
  HARDWARE: '硬件设备',
  OTHER: '其他设备',
}

const DEVICE_TYPE_BY_CATEGORY = {
  DEVICE: '办公设备',
  NETWORK: '网络设备',
  ENVIRONMENT: '环境设备',
  OTHER: '其他设备',
}

const MAJOR_TO_CATEGORY_OPTION = {
  DEVICE: '系统或软件报错弹窗',
  NETWORK: '网络异常',
  ENVIRONMENT: '环境设施',
  OTHER: '其他或非故障图片',
}

const MOCK_RECOGNITION = {
  label: 'NETWORK',
  labelText: '网络异常',
  categoryOption: '网络异常',
  category: 'NETWORK',
  confidence: 0.83,
  model: 'v1.2',
  costMs: 126,
  top3: [
    { label: '网络异常', confidence: 0.83 },
    { label: '系统报错弹窗', confidence: 0.09 },
    { label: '其他', confidence: 0.05 },
  ],
  basis: '证书错误页、浏览器安全警告布局',
  keywords: ['共享盘', '证书错误', '多人受影响'],
}

const MOCK_STATE_KEY = 'it_ticket_mock_state'

function readMockState() {
  try {
    return JSON.parse(sessionStorage.getItem(MOCK_STATE_KEY) || '{}')
  } catch {
    return {}
  }
}

function writeMockState(id, patch) {
  try {
    const state = readMockState()
    state[id] = { ...(state[id] || {}), ...patch }
    sessionStorage.setItem(MOCK_STATE_KEY, JSON.stringify(state))
  } catch {
    // sessionStorage 不可用时只影响演示状态回看，不阻断页面操作
  }
}

function applyMockState(ticket) {
  if (!ticket) return ticket
  const patch = readMockState()[ticket.id]
  return patch ? { ...ticket, ...patch } : ticket
}

export function saveMockTicketPatch(id, patch) {
  if (USE_MOCK) writeMockState(id, patch)
}

function logTicketAction({ operator = '系统', action = 'TRANSITION', ticketId, before = '—', after = '—' }) {
  appendOperationLog({
    operator,
    action,
    object: `TICKET ${ticketId}`,
    before,
    after,
  })
}

function readFileAsDataUrl(file) {
  if (!file || typeof FileReader === 'undefined') return Promise.resolve('')
  return new Promise((resolve) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result || ''))
    reader.onerror = () => resolve('')
    reader.readAsDataURL(file)
  })
}

function normalizeTop3(top3) {
  if (!Array.isArray(top3)) return MOCK_RECOGNITION.top3
  return top3.map((item) => ({
    label: LABEL_TEXT[item.label] || item.label_zh || item.labelText || item.label || '未知',
    confidence: Number(item.prob ?? item.confidence ?? item.score ?? 0),
  }))
}

function normalizeRecognition(payload) {
  const label = payload?.label || payload?.category || 'OTHER'
  const categoryMajor = payload?.category_major || payload?.category || ''
  const categoryOption = payload?.categoryOption
    || LABEL_TO_CATEGORY_OPTION[label]
    || MAJOR_TO_CATEGORY_OPTION[categoryMajor]
    || '其他或非故障图片'
  const category = ['DEVICE', 'NETWORK', 'ENVIRONMENT', 'OTHER'].includes(categoryMajor)
    ? categoryMajor
    : CATEGORY_OPTION_TO_MAJOR[categoryOption] || 'OTHER'
  const confidence = Number(payload?.confidence ?? 0)
  const threshold = Number(payload?.threshold ?? 0.6)
  return {
    label,
    labelText: LABEL_TEXT[label] || payload?.label_zh || payload?.labelText || '其他或非故障图片',
    categoryOption,
    category,
    confidence,
    threshold,
    needConfirm: Boolean(payload?.need_confirm ?? confidence < threshold),
    decision: payload?.decision || '',
    isNonfault: Boolean(payload?.is_nonfault ?? label === 'OTHER'),
    suggestDept: payload?.suggest_dept || '',
    model: payload?.model_version || payload?.model || 'v1.2',
    costMs: Number(payload?.cost_ms ?? payload?.costMs ?? 0),
    top3: normalizeTop3(payload?.top3),
    basis: payload?.basis || (payload?.category_major_zh ? `CV 判定大类：${payload.category_major_zh}` : ''),
    keywords: payload?.keywords || [],
  }
}

function formatTime(value) {
  if (!value) return ''
  return String(value)
    .replace('T', ' ')
    .replace(/\+\d{2}:\d{2}$/, '')
    .slice(0, 16)
}

// 附件预览接口需要鉴权，而 <img> 带不了 Authorization 头，这里补上 query 令牌
function fileUrlWithToken(url) {
  if (typeof url !== 'string' || !url.startsWith('/api/file/')) return url
  if (/[?&]token=/.test(url)) return url
  const token = sessionStorage.getItem(TOKEN_KEY)
  if (!token) return url
  return `${url}${url.includes('?') ? '&' : '?'}token=${encodeURIComponent(token)}`
}

const TIMELINE_ACTION_TITLES = {
  SUBMIT: '提交报修',
  AUTO_DISPATCH: '自动分派',
  DISPATCH: '管理员派单',
  REASSIGN: '改派处理人',
  CLOSE: '管理员关闭工单',
  CV_DEGRADED: '识别服务降级',
}

/**
 * 操作日志里的枚举文案：库里存的是 actionType / objectType 代码，
 * 页面、筛选下拉和导出 CSV 都要显示中文，统一在这里映射，避免各处各写一份。
 * 新增日志类型时只需补这张表，未收录的值原样返回，不会显示空白。
 */
export const LOG_ACTION_TEXT = {
  SUBMIT: '提交报修',
  AUTO_DISPATCH: '自动分派',
  DISPATCH: '管理员派单',
  REASSIGN: '改派处理人',
  TRANSITION: '状态流转',
  CLOSE: '关闭工单',
  CV_DEGRADED: '识别降级',
  LOGIN: '登录',
  CONFIG: '修改配置',
  USER_CHANGE: '用户变更',
  EXPORT: '导出日志',
}

export const LOG_OBJECT_TEXT = {
  TICKET: '工单',
  USER: '用户',
  CONFIG: '配置',
  LOG: '日志',
}

export function logActionLabel(code) {
  return LOG_ACTION_TEXT[code] || code || '—'
}

export function logObjectLabel(code) {
  return LOG_OBJECT_TEXT[code] || code || '—'
}

/**
 * 日志“变更前 → 变更后”里的值：流转记录存的是状态码（ASSIGNED/PROCESSING…），
 * 登录记录存的是 SUCCESS。这些也一并显示成中文，其余值（部门/人名、关闭原因）原样返回。
 */
export function logValueLabel(value) {
  if (value === null || value === undefined || value === '') return '—'
  if (value === 'SUCCESS') return '成功'
  return TICKET_STATUS[value]?.label || value
}

function timelineStatusLabel(status) {
  return TICKET_STATUS[status]?.label || status || '—'
}

function timelineTitle(action, before, after) {
  if (action === 'TRANSITION') {
    if (after === 'ASSIGNED') return '分派处理人'
    if (after === 'PROCESSING') return '受理工单'
    if (after === 'PENDING') return '退回报修人'
    if (after === 'DONE') return '提交处理结果'
    if (after === 'RATED') return '完成评价'
    if (after === 'CANCELLED') return '撤销工单'
    return '状态变更'
  }
  return TIMELINE_ACTION_TITLES[action] || '工单动态'
}

function timelineDetail(action, before, after) {
  if (action === 'SUBMIT') return `工单已提交（${timelineStatusLabel(after)}）`
  if (action === 'AUTO_DISPATCH') return after || '系统已按故障类别自动分派'
  if (action === 'TRANSITION') {
    return before ? `${timelineStatusLabel(before)} → ${timelineStatusLabel(after)}` : timelineStatusLabel(after)
  }
  if (action === 'DISPATCH') return '管理员已派单'
  if (action === 'REASSIGN') return '管理员已改派处理人'
  if (action === 'CV_DEGRADED') return '图片识别未完成，已转人工处理'
  return ''
}

function timelineTone(action, after) {
  if (after === 'CANCELLED') return 'muted'
  if (after === 'PENDING' || action === 'CV_DEGRADED') return 'warning'
  if (after === 'DONE' || after === 'RATED') return 'success'
  return 'primary'
}

function formatTimelineTime(value, baseDate) {
  const text = String(value ?? '').trim()
  if (!text || text === '—') return text || '—'
  if (/^\d{2}:\d{2}$/.test(text)) {
    const date = String(baseDate || '').slice(0, 10)
    return date ? `${date} ${text}` : text
  }
  return formatTime(text)
}

function normalizeTimeline(timeline, baseDate) {
  return (timeline || [])
    .map((item) => {
      if (!item) return null
      if (item.title) {
        return { ...item, time: formatTimelineTime(item.time, baseDate) }
      }
      const action = item.action || ''
      const before = item.before
      const after = item.after
      return {
        ...item,
        title: timelineTitle(action, before, after),
        time: formatTimelineTime(item.time, baseDate),
        operator: item.operatorName || item.operator || '系统',
        detail: timelineDetail(action, before, after),
        state: 'done',
        tone: timelineTone(action, after),
      }
    })
    .filter(Boolean)
}

function normalizeTicket(ticket) {
  if (!ticket) return ticket
  const attachments = ticket.attachments || ticket.files || []
  const faultAttachment = attachments.find((item) => item.attachType === 'FAULT_SCREENSHOT') || attachments[0]
  const proofAttachments = attachments.filter((item) => item.attachType === 'COMPLETION_PHOTO')
  const createdAt = formatTime(ticket.createdAt || ticket.createTime || ticket.created_at)
  const cv = ticket.cvResult || ticket.cv || {}
  const labelKey = ticket.labelSub || ticket.labelSubKey || cv.finalLabel || cv.top1Label || ''
  const subLabel = LABEL_TEXT[labelKey] || ticket.subLabel || labelKey || '—'
  const deviceType = ticket.deviceType
    || DEVICE_TYPE_BY_LABEL[labelKey]
    || DEVICE_TYPE_BY_CATEGORY[ticket.category || ticket.categoryMajor]
    || '—'
  const confidence = ticket.confidence !== null && ticket.confidence !== undefined && ticket.confidence !== ''
    ? ticket.confidence
    : (cv.confidence != null ? cv.confidence : null)
  const top3 = ticket.recognitionTop3?.length
    ? ticket.recognitionTop3
    : [
      [cv.top1Label, cv.top1Prob],
      [cv.top2Label, cv.top2Prob],
      [cv.top3Label, cv.top3Prob],
    ]
      .filter(([label]) => label)
      .map(([label, value]) => ({
        label: LABEL_TEXT[label] || label,
        confidence: Number(value ?? 0),
      }))
  return {
    ...ticket,
    id: ticket.id || ticket.ticketNo,
    summary: ticket.summary || ticket.description || '未填写描述',
    // 后端字段是 createTime/acceptTime/finishTime，页面统一用 createdAt 这套命名
    createdAt,
    acceptedAt: formatTime(ticket.acceptedAt || ticket.acceptTime || ''),
    completedAt: formatTime(ticket.completedAt || ticket.finishTime || ticket.result?.completedAt || ''),
    dispatchAt: formatTime(ticket.dispatchAt || ''),
    slaDeadline: formatTime(ticket.slaDeadline || ''),
    timeline: normalizeTimeline(ticket.timeline, createdAt),
    handlerId: ticket.handlerId ?? null,
    handler: ticket.handler || ticket.dispatch?.handler || '未分派',
    handlerDept: ticket.handlerDept || ticket.dispatch?.dept || '待分派',
    targetDept: ticket.targetDept || ticket.dispatch?.dept || '',
    deviceType,
    subLabel,
    confidence,
    faultImage: fileUrlWithToken(
      ticket.faultImage || ticket.faultImageUrl || ticket.imageUrl
      || faultAttachment?.signedUrl || faultAttachment?.url || '',
    ),
    proofImages: (ticket.proofImages || proofAttachments)
      .map((item) => fileUrlWithToken(typeof item === 'string' ? item : item.signedUrl || item.url))
      .filter(Boolean),
    resultOpinion: ticket.resultOpinion || ticket.result?.opinion || '',
    // 评价只存在 rating 子对象里，之前没映射，详情页永远显示“— 星”
    score: ticket.score ?? ticket.rating?.score ?? '',
    ratingOpinion: ticket.ratingOpinion || ticket.rating?.content || '',
    ratingTime: ticket.ratingTime || ticket.rating?.ratingTime || '',
    // CV 降级时没有结果，不能当成“低置信待确认”
    recognitionDegraded: Boolean(ticket.recognitionDegraded ?? cv.degraded),
    recognitionPending: Boolean(
      !(ticket.recognitionDegraded ?? cv.degraded)
      && (ticket.recognitionPending
        ?? (confidence != null && Number(confidence) < Number(ticket.threshold ?? 0.6))),
    ),
    recognitionModel: ticket.recognitionModel || ticket.recognition?.model || cv.modelVersion || ticket.modelVersion || '',
    recognitionTop3: top3,
    recognitionDecision: ticket.recognitionDecision || ticket.recognition?.decision || '',
  }
}

function filterAndPageMock(params = {}) {
  const latest = getLatestCreatedTicket()
  const all = (latest
    ? [latest, ...MOCK_TICKETS.filter((ticket) => ticket.id !== latest.id)]
    : MOCK_TICKETS).map(applyMockState)

  const urgencyRank = { HIGH: 0, MEDIUM: 1, LOW: 2 }
  const viewer = params.viewer || {}
  let records = all.filter((ticket) => {
    if (viewer.role === 'REPORTER' && ticket.reporter !== viewer.name) return false
    if (viewer.role === 'HANDLER') {
      const pool = ticket.status === 'PENDING'
        && !ticket.handlerId
        && ['未分派', '待分派', '—'].includes(ticket.handler)
      if (!pool && ticket.handler !== viewer.name) return false
    }
    if (params.status && ticket.status !== params.status) return false
    if (params.category && ticket.category !== params.category) return false
    if (params.urgency && ticket.urgency !== params.urgency) return false
    if (params.dateRange?.length === 2) {
      const day = ticket.createdAt.slice(0, 10)
      if (day < params.dateRange[0] || day > params.dateRange[1]) return false
    }
    return true
  })

  records = [...records].sort((a, b) => {
    const urgencyDiff = urgencyRank[a.urgency] - urgencyRank[b.urgency]
    if (urgencyDiff !== 0) return urgencyDiff
    return b.createdAt.localeCompare(a.createdAt)
  })

  const page = Number(params.page || 1)
  const size = Number(params.size || PAGE_SIZE.default)
  return {
    records: records.slice((page - 1) * size, page * size),
    total: records.length,
    page,
    size,
  }
}

function buildTimeline({ now, recognition, categoryLabel, response }) {
  const confidenceText = recognition?.confidence != null
    ? `识别置信度 ${Number(recognition.confidence).toFixed(2)}`
    : '识别不可用，按人工确认类别建单'
  const assigned = response?.status === 'ASSIGNED' && response?.dispatch?.handler
  const dispatchText = assigned
    ? `${response.dispatch.dept} / ${response.dispatch.handler}`
    : `类别：${categoryLabel}`
  return [
    { title: '提交报修', time: now.slice(11), operator: '报修人', detail: '工单已提交', state: 'done' },
    {
      title: '识别完成',
      time: now.slice(11),
      operator: confidenceText,
      detail: recognition ? 'Top-3 已入库' : '降级为人工确认',
      state: 'done',
    },
    {
      title: assigned ? '自动分派' : '进入待受理池',
      time: now.slice(11),
      operator: dispatchText,
      detail: assigned
        ? '已分派到对应部门，等待处理人受理'
        : '目标部门暂无可用处理人，等待管理员派单',
      state: 'done',
    },
    {
      title: '受理',
      time: '—',
      operator: assigned ? response.dispatch.handler : '待处理人受理',
      detail: assigned ? '已分派 → 处理中' : '待受理 → 处理中',
      state: 'pending',
    },
    { title: '填写处理意见', time: '—', operator: '必填，≤ 500 字', detail: '提交后转已完成', state: 'pending' },
    { title: '评价', time: '—', operator: '报修人评分', detail: '7 日未评价自动置已评价', state: 'pending' },
  ]
}

function buildTicket({ id, description, category, urgency, recognition, user, response, deptOverride, imagePreview, relatedTicketId }) {
  const now = dayjs().format('YYYY-MM-DD HH:mm')
  const categoryKey = category || recognition?.category || 'OTHER'
  const dispatch = CATEGORY_MAJOR[categoryKey] || CATEGORY_MAJOR.OTHER
  const status = response?.status || 'PENDING'
  const hasHandler = Boolean(response?.dispatch?.handler)
  const dept = deptOverride || (hasHandler ? response.dispatch.dept : (status === 'PENDING' ? '待分派' : dispatch.dept))
  const handler = hasHandler ? response.dispatch.handler : (status === 'PENDING' ? '未分派' : (dispatch.handler || '未分派'))
  const categoryLabel = CATEGORY_MAJOR[categoryKey]?.label || recognition?.labelText || '其他'
  return {
    id,
    summary: response?.summary || (description.length > 26 ? `${description.slice(0, 26)}…` : description),
    category: categoryKey,
    urgency: response?.urgency || urgency || 'MEDIUM',
    status,
    handlerId: response?.handlerId ?? null,
    handler,
    handlerDept: dept,
    createdAt: response?.createdAt || now,
    reporter: user?.name || '张三',
    reporterDept: user?.dept || '财务部',
    deviceType: response?.deviceType || '台式机',
    subLabel: recognition?.labelText || '待确认',
    description,
    faultImage: response?.faultImage || response?.faultImageUrl || response?.imageUrl || imagePreview || '',
    proofImages: [],
    resultOpinion: '',
    completedAt: '',
    relatedTicketId: relatedTicketId || response?.relatedTicketId || '',
    confidence: recognition?.confidence ?? null,
    threshold: recognition?.threshold ?? 0.6,
    recognitionPending: Boolean(
      recognition
      && Number(recognition.confidence) < Number(recognition.threshold ?? 0.6),
    ),
    recognitionModel: recognition?.model || '',
    recognitionTop3: recognition?.top3 || [],
    recognitionDecision: recognition?.decision || '',
    acceptedAt: response?.acceptedAt || '—',
    returnCount: 0,
    dispatchRule: hasHandler ? (response?.dispatch?.rule || `${dispatch.rule}（识别结果 → ${dept}）`) : '',
    dispatchAt: hasHandler ? (response?.dispatch?.at || now) : '',
    slaDeadline: response?.slaDeadline || '待受理后计算',
    slaRemaining: response?.slaRemaining || '—',
    timeline: buildTimeline({ now, recognition, categoryLabel, response }),
  }
}

function createIdempotencyKey() {
  if (globalThis.crypto?.randomUUID) return globalThis.crypto.randomUUID()
  return `idem-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`
}

/**
 * 识别一张截图。mock 模式返回固定样例，real 模式调用 CV 服务。
 * CV 超时或失败时由调用方转为人工确认，不阻断提交。
 */
export async function recognizeImage(file) {
  if (USE_MOCK_CV) {
    await mockDelay(220)
    return { ...MOCK_RECOGNITION }
  }
  const payload = await predictImage(file)
  return normalizeRecognition(payload)
}

export async function predictUrgencyInfo(description) {
  if (USE_MOCK) {
    await mockDelay(120)
    const text = String(description || '')
    const highKeywords = ['整组', '多人', '四人', '全部', '无法访问', '断网', '宕机', '崩溃']
    const hits = highKeywords.filter((word) => text.includes(word))
    return {
      urgency: hits.length > 0 ? 'HIGH' : 'MEDIUM',
      keywords: hits.length > 0 ? hits : ['故障描述', '影响范围未知'],
      basis: hits.length > 0
        ? `命中影响范围关键词：${hits.join('、')}`
        : '按描述长度与关键词给出默认一般优先级',
    }
  }
  try {
    return await predictUrgency({ text: description, affectedScope: 'UNKNOWN' })
  } catch {
    return { urgency: 'MEDIUM', keywords: [], basis: 'NLP 服务不可用，按默认一般优先级处理' }
  }
}

function normalizedBigrams(text) {
  const value = String(text || '')
    .replace(/[\s，。！？、,.!?：:；;“”"'（）()-]/g, '')    .toLowerCase()
  const set = new Set()
  for (let index = 0; index < value.length - 1; index += 1) {
    set.add(value.slice(index, index + 2))
  }
  return set
}

function descriptionSimilarity(left, right) {
  const a = normalizedBigrams(left)
  const b = normalizedBigrams(right)
  if (!a.size || !b.size) return 0
  let overlap = 0
  a.forEach((item) => {
    if (b.has(item)) overlap += 1
  })
  return (2 * overlap) / (a.size + b.size)
}

/** mock 模式下的重复工单提示：同报修人、同大类、24 小时内、描述相似。 */
export async function detectDuplicateTicket({ description, category, user }) {
  if (!USE_MOCK) return null
  await mockDelay(60)
  const latest = getLatestCreatedTicket()
  const pool = (latest ? [applyMockState(latest), ...MOCK_TICKETS] : MOCK_TICKETS)
  const reporter = user?.name || ''
  return pool.find((ticket) => {
    if (ticket.reporter !== reporter || ticket.category !== category) return false
    if (ticket.status === 'CANCELLED') return false
    const diffHours = dayjs().diff(dayjs(ticket.createdAt), 'hour', true)
    if (diffHours < 0 || diffHours > 24) return false
    return descriptionSimilarity(description, ticket.description) >= 0.55
  }) || null
}

/** 列表：mock 模式本地筛选分页，real 模式走 /api/ticket/list。 */
export async function fetchTickets(params = {}) {
  if (USE_MOCK) {
    await mockDelay()
    return filterAndPageMock(params)
  }
  const query = { ...params }
  delete query.viewer
  const data = await getTicketList(query)
  const records = data?.records || data?.items || (Array.isArray(data) ? data : [])
  return {
    records: records.map(normalizeTicket),
    total: Number(data?.total ?? records.length),
    page: Number(params.page || 1),
    size: Number(params.size || PAGE_SIZE.default),
  }
}

/** 详情：mock 模式优先读新建工单，再读演示工单；real 模式走 /api/ticket/{id}。 */
export async function fetchTicketDetail(id) {
  if (USE_MOCK) {
    await mockDelay()
    return applyMockState(normalizeTicket(getCreatedTicket(id) || findMockTicket(id)))
  }
  return normalizeTicket(await getTicketDetail(id))
}

/**
 * 提交报修完整链路：
 * real：上传附件 → CV 识别（失败可降级）→ NLP 优先级（失败用默认）→ 创建工单。
 * mock：本地生成工单，写入 sessionStorage，供列表和详情演示。
 */
export async function createTicketFlow({ file, description, category, user, relatedTicketId = '', confirmDuplicate = false }) {
  if (USE_MOCK) {
    await mockDelay(320)
    let recognition = null
    try {
      recognition = await recognizeImage(file)
    } catch {
      recognition = null
    }
    const urgencyInfo = await predictUrgencyInfo(description)
    const imagePreview = await readFileAsDataUrl(file)
    const ticket = buildTicket({
      id: `TK${dayjs().format('YYYYMMDD')}-${String(Math.floor(Math.random() * 9000) + 1000)}`,
      description,
      category,
      urgency: urgencyInfo.urgency,
      recognition,
      user,
      imagePreview,
      relatedTicketId,
    })
    saveCreatedTicket(ticket)
    logTicketAction({
      operator: user?.name || '报修人',
      action: 'SUBMIT',
      ticketId: ticket.id,
      before: '—',
      after: '待受理',
    })
    return { ticket, recognition, urgency: urgencyInfo }
  }

  // 上传是硬依赖，失败直接抛给页面。
  const uploaded = await uploadFile(file, 'FAULT_SCREENSHOT')
  if (!uploaded?.fileId) {
    throw new Error('附件上传未返回 fileId，无法创建工单')
  }

  // 识别允许降级，超时或失败不阻断提交。
  let recognition = null
  try {
    recognition = await recognizeImage(file)
  } catch {
    recognition = null
  }

  // NLP 允许降级，由 Java 或 NLP 服务返回的字段以后端为准。
  const urgencyInfo = await predictUrgencyInfo(description)
  const response = await createTicket({
    idempotencyKey: createIdempotencyKey(),
    fileId: uploaded.fileId,
    description,
    category,
    urgencyHint: 'AUTO',
    relatedTicketId: relatedTicketId || undefined,
    confirmDuplicate: confirmDuplicate || undefined,
  }, { quietCodes: [1003] })

  const ticket = buildTicket({
    id: response?.ticketNo || response?.id || `TK${dayjs().format('YYYYMMDD')}-0000`,
    description,
    category,
    urgency: response?.urgency || urgencyInfo.urgency,
    recognition,
    user,
    response,
    imagePreview: uploaded.signedUrl,
    relatedTicketId,
  })
  saveCreatedTicket(ticket)
  return { ticket, recognition, urgency: urgencyInfo, response, uploaded }
}

export async function acceptTicket(id, fromStatus, handlerName) {
  if (USE_MOCK) {
    await mockDelay(120)
    writeMockState(id, {
      status: 'PROCESSING',
      acceptedAt: dayjs().format('YYYY-MM-DD HH:mm'),
      handler: handlerName || '待分派',
    })
    logTicketAction({
      operator: handlerName || '处理人',
      ticketId: id,
      before: fromStatus === 'ASSIGNED' ? '已分派' : '待受理',
      after: '处理中',
    })
    return { status: 'PROCESSING' }
  }
  return transitionTicket(id, { from: fromStatus || 'PENDING', to: 'PROCESSING', opinion: '受理工单' })
}

export async function submitResult(id, opinion, proofFiles = []) {
  if (USE_MOCK) {
    await mockDelay(150)
    const proofImages = []
    for (const file of proofFiles) {
      const dataUrl = await readFileAsDataUrl(file)
      if (dataUrl) proofImages.push(dataUrl)
    }
    const completedAt = dayjs().format('YYYY-MM-DD HH:mm')
    const current = applyMockState(getCreatedTicket(id) || findMockTicket(id))
    writeMockState(id, {
      status: 'DONE',
      resultOpinion: opinion,
      proofImages,
      completedAt,
    })
    logTicketAction({
      operator: current?.handler || '处理人',
      ticketId: id,
      before: '处理中',
      after: '已完成',
    })
    return { status: 'DONE', resultOpinion: opinion, proofImages, completedAt }
  }

  const photoIds = []
  for (const file of proofFiles) {
    const uploaded = await uploadFile(file, 'COMPLETION_PHOTO')
    if (!uploaded?.fileId) throw new Error('完成照片上传未返回 fileId')
    photoIds.push(uploaded.fileId)
  }
  return submitTicketResult(id, { opinion, photoIds })
}

export async function returnTicket(id, reason, fromStatus = 'PROCESSING') {
  if (USE_MOCK) {
    await mockDelay(120)
    const current = applyMockState(getCreatedTicket(id) || findMockTicket(id))
    const nextCount = Number(current?.returnCount || 0) + 1
    if (nextCount > 2) throw new Error('退回次数已达上限')
    writeMockState(id, { status: 'PENDING', returnCount: nextCount })
    logTicketAction({
      operator: current?.handler || '处理人',
      ticketId: id,
      before: fromStatus === 'ASSIGNED' ? '已分派' : '处理中',
      after: `待受理（第 ${nextCount} 次退回）`,
    })
    return { status: 'PENDING', returnCount: nextCount }
  }
  return transitionTicket(id, { from: fromStatus, to: 'PENDING', opinion: reason })
}

export async function cancelTicket(id, fromStatus = 'PENDING') {
  if (USE_MOCK) {
    await mockDelay(120)
    const current = applyMockState(getCreatedTicket(id) || findMockTicket(id))
    writeMockState(id, { status: 'CANCELLED', cancelledAt: dayjs().format('YYYY-MM-DD HH:mm') })
    logTicketAction({
      operator: current?.reporter || '报修人',
      ticketId: id,
      before: fromStatus === 'ASSIGNED' ? '已分派' : '待受理',
      after: '已撤销',
    })
    return { status: 'CANCELLED' }
  }
  return transitionTicket(id, { from: fromStatus, to: 'CANCELLED', opinion: '报修人撤销工单' })
}

export async function closeTicket(id, reason, fromStatus = 'ASSIGNED') {
  if (USE_MOCK) {
    await mockDelay(120)
    const current = applyMockState(getCreatedTicket(id) || findMockTicket(id))
    writeMockState(id, {
      status: 'CANCELLED',
      cancelledAt: dayjs().format('YYYY-MM-DD HH:mm'),
      cancelReason: reason,
    })
    logTicketAction({
      operator: 'admin',
      action: 'CLOSE',
      ticketId: id,
      before: fromStatus,
      after: '已关闭',
    })
    return { status: 'CANCELLED' }
  }
  return transitionTicket(id, { from: fromStatus, to: 'CANCELLED', opinion: reason })
}

export async function dispatchTicketAction(id, data) {
  if (USE_MOCK) {
    await mockDelay(120)
    const current = applyMockState(getCreatedTicket(id) || findMockTicket(id))
    const handler = data.handlerName || data.handlerId || '待分派'
    const handlerDept = data.handlerDept || QUEUE_DEPT
    writeMockState(id, {
      status: 'ASSIGNED',
      handler,
      handlerDept,
    })
    logTicketAction({
      operator: data.operator || 'admin',
      action: 'DISPATCH',
      ticketId: id,
      before: current?.handler || '未分派',
      after: `${handlerDept} / ${handler}`,
    })
    return { ok: true }
  }
  return dispatchTicket({
    ticketId: id,
    handlerId: data.handlerId,
    assigneeType: data.assigneeType,
    reason: data.reason,
  })
}

export async function rateTicketAction(id, score, content) {
  if (USE_MOCK) {
    await mockDelay(120)
    const current = applyMockState(getCreatedTicket(id) || findMockTicket(id))
    writeMockState(id, {
      status: 'RATED',
      score,
      ratingOpinion: content,
      ratedAt: dayjs().format('YYYY-MM-DD HH:mm'),
    })
    logTicketAction({
      operator: current?.reporter || '报修人',
      ticketId: id,
      before: '已完成',
      after: `已评价（${score} 分）`,
    })
    return { status: 'RATED' }
  }
  return rateTicket(id, { score, content })
}
