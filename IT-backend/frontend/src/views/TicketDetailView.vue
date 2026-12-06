<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import dayjs from 'dayjs'
import { CATEGORY_MAJOR, CONFIDENCE_THRESHOLD, FILE_RULES, TICKET_STATUS, URGENCY } from '@/constants/ticket'
import { MOCK_TICKETS, findMockTicket } from '@/mock/tickets'
import { useUserStore } from '@/stores/user'
import { getCreatedTicket } from '@/utils/localTicket'
import { USE_MOCK } from '@/services/mode'
import { fetchUsers } from '@/services/admin'
import {
  acceptTicket,
  cancelTicket,
  closeTicket,
  dispatchTicketAction,
  fetchTicketDetail,
  rateTicketAction,
  returnTicket,
  saveMockTicketPatch,
  submitResult as submitResultApi,
} from '@/services/ticket'

const route = useRoute()
const userStore = useUserStore()

const remoteTicket = ref(null)
const loading = ref(false)
const loadError = ref('')

const ticket = computed(() => {
  if (remoteTicket.value) return remoteTicket.value
  const created = getCreatedTicket(route.params.id)
  if (created) return created

  const found = findMockTicket(route.params.id)
  if (found) return found

  if (!USE_MOCK) {
    return {
      id: route.params.id,
      summary: '—',
      category: 'OTHER',
      urgency: 'LOW',
      status: 'PENDING',
      handler: '—',
      handlerDept: '—',
      targetDept: '—',
      createdAt: '—',
      reporter: '—',
      reporterDept: '—',
      deviceType: '—',
      subLabel: '—',
      description: '—',
      confidence: null,
      acceptedAt: '—',
      returnCount: 0,
      dispatchRule: '—',
      dispatchAt: '—',
      slaDeadline: '—',
      slaRemaining: '—',
      timeline: [],
    }
  }

  return {
    ...MOCK_TICKETS[2],
    id: route.params.id,
    summary: '新提交的工单',
    status: 'PENDING',
    handler: '未分派',
    createdAt: dayjs().format('YYYY-MM-DD HH:mm'),
    acceptedAt: '—',
    returnCount: 0,
    slaDeadline: '—',
    slaRemaining: '—',
    timeline: [],
  }
})

async function loadTicket() {
  loading.value = true
  loadError.value = ''
  try {
    remoteTicket.value = await fetchTicketDetail(route.params.id)
  } catch (error) {
    remoteTicket.value = null
    loadError.value = error?.message || '工单详情加载失败，请稍后重试'
  } finally {
    loading.value = false
  }
}

// 只有真实上传过才给图；不要用演示占位图顶替，否则无附件工单会显示成“已上传截图”
const sceneImage = computed(() => ticket.value.faultImage || ticket.value.imageUrl || '')
const scenePreview = computed(() => [sceneImage.value])
const confidenceNumber = computed(() => {
  const raw = ticket.value.confidence
  // null/'' 时 Number(null) 会变成 0，不能当成“0.00 低置信”
  if (raw === null || raw === undefined || raw === '') return null
  const value = Number(raw)
  return Number.isFinite(value) ? value : null
})

const confidenceText = computed(() => {
  if (ticket.value.recognitionDegraded) return '识别服务降级，未取得结果（已按描述兜底建单）'
  if (confidenceNumber.value == null) return '—'
  return `${confidenceNumber.value.toFixed(2)}（${confidenceNumber.value < CONFIDENCE_THRESHOLD ? '低置信，建议人工确认' : '已采信'}）`
})

const recognitionBasisText = computed(() => {
  const label = ticket.value.subLabel
  if (!label || label === '—') {
    return `未取得自动识别结果，按报修人确认的“${categoryLabel.value}”类创建`
  }
  if (confidenceNumber.value == null) return `自动识别为“${label}”，未记录置信度`
  return `自动识别为“${label}”（置信度 ${confidenceNumber.value.toFixed(2)}）`
})

const dispatchBasisText = computed(() => {
  const rule = ticket.value.dispatchRule
  const at = ticket.value.dispatchAt
  const handler = ticket.value.handler
  const dept = ticket.value.handlerDept
  const hasHandler = handler && !['未分派', '待分派', '—'].includes(handler)
  const handlerText = hasHandler
    ? `${handler}${dept && !['待分派', '—'].includes(dept) ? `（${dept}）` : ''}`
    : ''
  if (!hasHandler) {
    // 已撤销的工单不会再派单，不能沿用“等待管理员派单”的文案
    if (ticket.value.status === 'CANCELLED') return '工单已撤销，未进入派单流程'
    const targetDept = ticket.value.targetDept
    return targetDept && targetDept !== '待分派'
      ? `目标部门 ${targetDept} 暂无可用处理人，等待管理员派单`
      : '等待处理人受理或管理员指派'
  }
  if (!rule) {
    if (ticket.value.dispatchType === 'MANUAL') {
      const timeText = at && at !== '—' ? `，${at}` : ''
      return `管理员已指派至 ${handlerText}${timeText}`
    }
    const acceptedAt = ticket.value.acceptedAt
    if (acceptedAt && acceptedAt !== '—') {
      return `处理人 ${handlerText} 自行受理，${acceptedAt}`
    }
    return `当前处理人为 ${handlerText}，未记录派单信息`
  }
  const timeText = at && at !== '—' ? `，${at}` : ''
  const mode = ticket.value.dispatchType === 'AUTO' ? '自动分派' : '分派'
  return `命中规则 ${rule}${timeText} ${mode}${handlerText ? `至 ${handlerText}` : ''}`
})

watch(() => route.params.id, loadTicket, { immediate: true })

const currentStatus = ref('PROCESSING')
const handlerName = ref('')
const timelineItems = ref([])
const actionLoading = ref(false)

const isAdmin = computed(() => userStore.role === 'ADMIN')
const isReporter = computed(() => userStore.role === 'REPORTER')
const isPoolTicket = computed(() => (
  currentStatus.value === 'PENDING'
  && !ticket.value.handlerId
  && ['', '未分派', '待分派', '—'].includes(ticket.value.handler || '')
))
const canHandle = computed(() => {
  if (userStore.role !== 'HANDLER') return false
  if (isPoolTicket.value) return true
  return ticket.value.handler === userStore.user?.name
})
const statusLabel = computed(() => {
  if (currentStatus.value === 'CANCELLED'
    && timelineItems.value.some((item) => String(item.title || '').includes('管理员关闭'))) {
    return '已关闭'
  }
  return TICKET_STATUS[currentStatus.value]?.label || '未知'
})
const urgencyLabel = computed(() => URGENCY[ticket.value.urgency]?.label || '一般')
const categoryLabel = computed(() => CATEGORY_MAJOR[ticket.value.category]?.label || '其他')

const statusTagClass = computed(() => {
  if (currentStatus.value === 'PENDING') return 'is-pending'
  if (currentStatus.value === 'DONE' || currentStatus.value === 'RATED') return 'is-done'
  if (currentStatus.value === 'CANCELLED') return 'is-muted'
  return 'is-processing'
})

const operationHint = computed(() => {
  if (currentStatus.value === 'DONE') return '工单已完成，等待报修人评价'
  if (currentStatus.value === 'RATED') return '流程已结束'
  if (currentStatus.value === 'CANCELLED') return '工单已撤销，流程结束'
  if (isPoolTicket.value && userStore.role === 'HANDLER') return '该工单待受理，可点击“受理”开始处理'
  if (canCancel.value) return '受理前可撤销工单，撤销后不计入完成率'
  if (isAdmin.value && canReassign.value) return '管理员可派单、改派或关闭工单；处理意见与完成照片由处理人填写'
  if (!canHandle.value) {
    if (userStore.role === 'HANDLER') {
      return '工单已分派给其他处理人，需管理员改派后才能受理'
    }
    return '当前角色仅可查看，处理操作不可用'
  }
  return '不可用操作已灰显，避免误触'
})

const isOwnTicket = computed(() => {
  if (userStore.role !== 'REPORTER') return false
  const reporter = ticket.value.reporter || ''
  return !reporter || reporter === (userStore.user?.name || '')
})
const canViewDeniedText = computed(() => (
  userStore.role === 'HANDLER'
    ? '该工单已分派给其他处理人，暂无权查看；请联系管理员改派'
    : '当前账号无权查看该工单'
))
const canView = computed(() => {
  if (!remoteTicket.value) return true
  if (isAdmin.value) return true
  if (userStore.role === 'REPORTER') return isOwnTicket.value
  if (userStore.role === 'HANDLER') {
    return isPoolTicket.value || ticket.value.handler === userStore.user?.name
  }
  return false
})
const canCancel = computed(() => isOwnTicket.value && ['PENDING', 'ASSIGNED'].includes(currentStatus.value))
const canRate = computed(() => isOwnTicket.value && currentStatus.value === 'DONE')
const canReassign = computed(() => isAdmin.value && !['DONE', 'RATED', 'CANCELLED'].includes(currentStatus.value))
const canClose = computed(() => isAdmin.value && ['PENDING', 'ASSIGNED', 'PROCESSING'].includes(currentStatus.value))
const canUploadProof = computed(() => canHandle.value && currentStatus.value === 'PROCESSING')
const handlerDisplay = computed(() => {
  if (isPoolTicket.value) return '未分派（待受理）'
  const handler = handlerName.value
  if (!handler || ['未分派', '待分派', '—'].includes(handler)) return '未分派'
  const dept = ticket.value.handlerDept
  return dept && !['待分派', '—'].includes(dept) ? `${handler}（${dept}）` : handler
})
const proofInputRef = ref(null)
const proofItems = ref([])
const proofError = ref('')
const storedProofImages = computed(() => ticket.value.proofImages || [])
const displayProofItems = computed(() => [
  ...proofItems.value.map((item, index) => ({ ...item, localIndex: index, removable: true })),
  ...storedProofImages.value.map((url) => ({ url, removable: false })),
])
const displayProofImages = computed(() => displayProofItems.value.map((item) => item.url))
const emptyProofCount = computed(() => Math.max(0, 3 - displayProofItems.value.length))
const showResultPanel = computed(() =>
  Boolean(ticket.value.resultOpinion) || ['DONE', 'RATED'].includes(currentStatus.value),
)

function openProofPicker() {
  if (!canUploadProof.value) {
    ElMessage.warning('当前状态或角色不能上传完成照片')
    return
  }
  if (displayProofItems.value.length >= 3) {
    ElMessage.warning('完成照片最多上传 3 张')
    return
  }
  proofInputRef.value?.click()
}

async function readProofFile(file) {
  return new Promise((resolve) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result || ''))
    reader.onerror = () => resolve('')
    reader.readAsDataURL(file)
  })
}

async function handleProofSelect(event) {
  const files = Array.from(event.target?.files || [])
  event.target.value = ''
  proofError.value = ''
  const remain = 3 - displayProofItems.value.length
  if (remain <= 0) {
    ElMessage.warning('完成照片最多上传 3 张')
    return
  }
  for (const file of files.slice(0, remain)) {
    if (!FILE_RULES.accept.includes(file.type) && !/\.(jpe?g|png)$/i.test(file.name)) {
      proofError.value = '仅支持 jpg / png 格式'
      continue
    }
    if (file.size > FILE_RULES.maxSize) {
      proofError.value = '单张完成照片不能超过 5MB'
      continue
    }
    const url = await readProofFile(file)
    if (!url) {
      proofError.value = '图片读取失败，请重新选择'
      continue
    }
    proofItems.value.push({ file, url, name: file.name })
  }
  if (files.length > remain) {
    proofError.value = '完成照片最多上传 3 张，超出部分未加入'
  }
}

function removeProof(localIndex) {
  proofItems.value.splice(localIndex, 1)
  proofError.value = ''
}

function syncRemoteTicket(patch) {
  const base = remoteTicket.value || ticket.value
  remoteTicket.value = { ...base, ...patch }
}

watch(
  () => route.params.id,
  () => {
    proofItems.value = []
    proofError.value = ''
  },
)

const resultDialog = ref(false)
const resultOpinion = ref('')
const returnDialog = ref(false)
const returnReason = ref('')
const dispatchDialog = ref(false)
const dispatchTarget = ref('')
const dispatchReason = ref('')
const FALLBACK_HANDLERS = [
  { account: 'wangqiang', userId: null, name: '王强', dept: '桌面运维组' },
  { account: 'liwei', userId: null, name: '李伟', dept: '网络组' },
  { account: 'zhangmin', userId: null, name: '张敏', dept: '后勤支持' },
]
const handlerOptions = ref([...FALLBACK_HANDLERS])

async function loadHandlerOptions() {
  try {
    const users = await fetchUsers()
    const options = users
      .filter((user) => user.role === 'HANDLER' && user.status === 'ENABLED')
      .map((user) => ({
        account: user.account,
        userId: user.userId,
        name: user.name,
        dept: user.dept,
      }))
    handlerOptions.value = options.length ? options : FALLBACK_HANDLERS
  } catch {
    handlerOptions.value = FALLBACK_HANDLERS
  }
}

const rateDialog = ref(false)
const rating = ref(5)
const rateOpinion = ref('')

function buildTimeline(item) {
  if (item.timeline?.length) return [...item.timeline]
  const createdAt = String(item.createdAt || '')
  const acceptedAt = String(item.acceptedAt || '')
  const completedAt = String(item.completedAt || '')
  const ratedAt = String(item.ratedAt || '')
  const done = ['DONE', 'RATED'].includes(item.status)
  const assigned = item.status === 'ASSIGNED'
    && item.handler
    && !['未分派', '待分派', '—'].includes(item.handler)
  const stamp = (value) => {
    const text = String(value || '').trim()
    if (!text || text === '—') return '—'
    return text.length > 10 ? text.slice(0, 16) : `${createdAt.slice(0, 10)} ${text}`
  }
  return [
    { title: '提交报修', time: stamp(createdAt), operator: item.reporter, detail: '工单已提交', state: 'done', tone: 'primary' },
    { title: '识别完成', time: stamp(createdAt), operator: `${item.subLabel} ${item.confidence}`, detail: 'Top-3 已入库', state: 'done', tone: 'primary' },
    { title: assigned ? '自动分派' : '进入待受理池', time: stamp(createdAt), operator: assigned ? `${item.handlerDept} / ${item.handler}` : `类别：${item.subLabel}`, detail: assigned ? '已分派到对应部门，等待处理人受理' : '目标部门暂无可用处理人，等待管理员派单', state: 'done', tone: 'primary' },
    { title: '受理', time: stamp(acceptedAt), operator: item.handler, detail: assigned ? '已分派 → 处理中' : '待受理 → 处理中', state: ['PENDING', 'ASSIGNED'].includes(item.status) ? 'pending' : 'done', tone: 'primary' },
    { title: '填写处理意见', time: done ? stamp(completedAt) : '—', operator: done ? item.handler : '必填，≤ 500 字', detail: done ? '处理中 → 已完成' : '提交后转已完成', state: done ? 'done' : 'pending', tone: 'success' },
    { title: '评价', time: item.status === 'RATED' ? stamp(ratedAt) : '—', operator: item.ratingOpinion || '报修人评分', detail: item.status === 'RATED' ? `评分 ${item.score || '—'} 星` : '7 日未评价自动置已评价', state: item.status === 'RATED' ? 'done' : 'pending', tone: 'success' },
  ]
}

watch(
  () => [ticket.value.id, ticket.value.status],
  ([, status]) => {
    currentStatus.value = status
    handlerName.value = ticket.value.handler
    timelineItems.value = buildTimeline(ticket.value)
  },
  { immediate: true },
)

function nowText() {
  return dayjs().format('HH:mm')
}

function addTimeline(title, detail, state = 'done') {
  timelineItems.value.push({
    title,
    time: nowText(),
    operator: userStore.user?.name || '系统',
    detail,
    state,
  })
}

async function handleAccept() {
  if (!canHandle.value) {
    ElMessage.warning('当前角色不能受理工单')
    return
  }
  if (!['PENDING', 'ASSIGNED'].includes(currentStatus.value)) return
  actionLoading.value = true
  try {
    const fromStatus = currentStatus.value
    const acceptedAt = dayjs().format('YYYY-MM-DD HH:mm')
    const handler = userStore.user?.name || handlerName.value
    await acceptTicket(ticket.value.id, fromStatus, handler)
    currentStatus.value = 'PROCESSING'
    handlerName.value = handler
    ticket.value.handler = handler
    ticket.value.handlerDept = userStore.user?.dept || ticket.value.handlerDept
    addTimeline('受理', `${fromStatus === 'ASSIGNED' ? '已分派' : '待受理'} → 处理中`)
    syncRemoteTicket({
      status: 'PROCESSING',
      acceptedAt,
      handler,
      handlerDept: ticket.value.handlerDept,
      timeline: [...timelineItems.value],
    })
    saveMockTicketPatch(ticket.value.id, { timeline: [...timelineItems.value] })
    ElMessage.success('已受理工单')
  } catch (error) {
    ElMessage.error(error?.message || '受理失败，请稍后重试')
  } finally {
    actionLoading.value = false
  }
}

function openResult() {
  if (!canUploadProof.value) {
    ElMessage.warning('当前状态或角色不能提交处理结果')
    return
  }
  resultOpinion.value = ''
  resultDialog.value = true
}

async function submitResult() {
  if (!resultOpinion.value.trim()) {
    ElMessage.warning('请填写处理意见')
    return
  }
  actionLoading.value = true
  try {
    const opinion = resultOpinion.value.trim()
    const proofFiles = proofItems.value.map((item) => item.file)
    const localProofImages = proofItems.value.map((item) => item.url)
    const result = await submitResultApi(ticket.value.id, opinion, proofFiles)
    const completedAt = result?.completedAt || dayjs().format('YYYY-MM-DD HH:mm')
    const proofImages = result?.proofImages?.length ? result.proofImages : localProofImages
    currentStatus.value = 'DONE'
    addTimeline('提交处理结果', '处理中 → 已完成')
    syncRemoteTicket({
      status: 'DONE',
      resultOpinion: opinion,
      proofImages,
      completedAt,
      timeline: [...timelineItems.value],
    })
    saveMockTicketPatch(ticket.value.id, {
      resultOpinion: opinion,
      proofImages,
      completedAt,
      timeline: [...timelineItems.value],
    })
    proofItems.value = []
    resultDialog.value = false
    ElMessage.success('处理结果已提交，等待报修人评价')
  } catch (error) {
    ElMessage.error(error?.message || '处理结果提交失败，请稍后重试')
  } finally {
    actionLoading.value = false
  }
}

function openReturn() {
  if (!canHandle.value) return
  if (Number(ticket.value.returnCount || 0) >= 2) {
    ElMessage.warning('退回次数已达上限，请联系管理员改派或关闭')
    return
  }
  returnReason.value = ''
  returnDialog.value = true
}

async function submitReturn() {
  if (!returnReason.value.trim()) {
    ElMessage.warning('请填写退回原因')
    return
  }
  if (Number(ticket.value.returnCount || 0) >= 2) {
    ElMessage.warning('退回次数已达上限')
    return
  }
  actionLoading.value = true
  try {
    const fromStatus = currentStatus.value
    const result = await returnTicket(ticket.value.id, returnReason.value.trim(), fromStatus)
    const returnCount = Number(result?.returnCount ?? Number(ticket.value.returnCount || 0) + 1)
    currentStatus.value = 'PENDING'
    addTimeline('退回报修人', `${fromStatus === 'ASSIGNED' ? '已分派' : '处理中'} → 待受理，累计 ${returnCount} 次`)
    syncRemoteTicket({
      status: 'PENDING',
      handler: '未分派',
      handlerId: null,
      handlerDept: '待分派',
      acceptedAt: '—',
      returnCount,
      timeline: [...timelineItems.value],
    })
    saveMockTicketPatch(ticket.value.id, { returnCount, timeline: [...timelineItems.value] })
    returnDialog.value = false
    ElMessage.success('工单已退回')
  } catch (error) {
    ElMessage.error(error?.message || '退回失败，请稍后重试')
  } finally {
    actionLoading.value = false
  }
}

async function openDispatch() {
  if (!canReassign.value) return
  await loadHandlerOptions()
  const current = handlerOptions.value.find((item) => item.name === ticket.value.handler)
  dispatchTarget.value = current?.account || handlerOptions.value[0]?.account || ''
  dispatchReason.value = ''
  dispatchDialog.value = true
}

async function submitDispatch() {
  if (!dispatchReason.value.trim()) {
    ElMessage.warning(isPoolTicket.value ? '请填写派单说明' : '请填写改派原因')
    return
  }
  const selected = handlerOptions.value.find((item) => item.account === dispatchTarget.value)
  if (!selected) {
    ElMessage.warning('请选择有效的处理人')
    return
  }
  if (!selected.userId) {
    ElMessage.warning('处理人信息加载失败，请刷新页面后重试')
    return
  }
  actionLoading.value = true
  try {
    const wasPool = isPoolTicket.value
    await dispatchTicketAction(ticket.value.id, {
      handlerId: selected.userId,
      handlerName: selected.name,
      handlerDept: selected.dept,
      assigneeType: 'USER',
      reason: dispatchReason.value.trim(),
      operator: userStore.user?.name || 'admin',
    })
    handlerName.value = selected.name
    currentStatus.value = 'ASSIGNED'
    ticket.value.handler = selected.name
    ticket.value.handlerDept = selected.dept
    addTimeline(wasPool ? '派单' : '改派', `管理员${wasPool ? '派单' : '改派'}至 ${selected.name}（${selected.dept}）`)
    syncRemoteTicket({
      status: 'ASSIGNED',
      handler: selected.name,
      handlerDept: selected.dept,
      timeline: [...timelineItems.value],
    })
    saveMockTicketPatch(ticket.value.id, { timeline: [...timelineItems.value] })
    dispatchDialog.value = false
    ElMessage.success(wasPool ? '工单已派单' : '工单已改派')
  } catch (error) {
    ElMessage.error(error?.message || '改派失败，请稍后重试')
  } finally {
    actionLoading.value = false
  }
}

async function handleCancel() {
  if (!canCancel.value) {
    ElMessage.warning('当前状态或角色不能撤销工单')
    return
  }
  try {
    await ElMessageBox.confirm(
      '撤销后工单进入已撤销终态，不计入完成率，记录仍保留可查。确认撤销？',
      '撤销工单',
      {
        type: 'warning',
        confirmButtonText: '确认撤销',
        cancelButtonText: '取消',
      },
    )
  } catch {
    return
  }
  actionLoading.value = true
  try {
    const fromStatus = currentStatus.value
    await cancelTicket(ticket.value.id, fromStatus)
    currentStatus.value = 'CANCELLED'
    addTimeline('撤销工单', `${fromStatus === 'ASSIGNED' ? '已分派' : '待受理'} → 已撤销`)
    syncRemoteTicket({
      status: 'CANCELLED',
      cancelledAt: dayjs().format('YYYY-MM-DD HH:mm'),
      timeline: [...timelineItems.value],
    })
    saveMockTicketPatch(ticket.value.id, { timeline: [...timelineItems.value] })
    ElMessage.success('工单已撤销')
  } catch (error) {
    ElMessage.error(error?.message || '撤销失败，请稍后重试')
  } finally {
    actionLoading.value = false
  }
}

async function handleClose() {
  if (!canClose.value) {
    ElMessage.warning('当前状态或角色不能关闭工单')
    return
  }
  let reason = ''
  try {
    const result = await ElMessageBox.prompt(
      '关闭后工单进入已撤销终态，不计入完成率，记录仍保留可查。请填写关闭原因：',
      '关闭工单',
      {
        type: 'warning',
        confirmButtonText: '确认关闭',
        cancelButtonText: '取消',
        inputPlaceholder: '请填写关闭原因，将写入操作日志',
        inputValidator: (value) => (String(value || '').trim() ? true : '请填写关闭原因'),
      },
    )
    reason = String(result?.value || '').trim()
  } catch {
    return
  }
  actionLoading.value = true
  try {
    const fromStatus = currentStatus.value
    await closeTicket(ticket.value.id, reason, fromStatus)
    currentStatus.value = 'CANCELLED'
    addTimeline('管理员关闭工单', `关闭原因：${reason}`)
    syncRemoteTicket({
      status: 'CANCELLED',
      cancelledAt: dayjs().format('YYYY-MM-DD HH:mm'),
      cancelReason: reason,
      timeline: [...timelineItems.value],
    })
    saveMockTicketPatch(ticket.value.id, { cancelReason: reason, timeline: [...timelineItems.value] })
    ElMessage.success('工单已关闭')
  } catch (error) {
    ElMessage.error(error?.message || '关闭失败，请稍后重试')
  } finally {
    actionLoading.value = false
  }
}

function openRate() {
  if (!canRate.value) {
    ElMessage.warning('仅报修人可评价本人工单')
    return
  }
  rateOpinion.value = ''
  rating.value = 5
  rateDialog.value = true
}

async function submitRate() {
  if (!canRate.value) {
    ElMessage.warning('仅报修人可评价本人工单')
    return
  }
  actionLoading.value = true
  try {
    const ratedAt = dayjs().format('YYYY-MM-DD HH:mm')
    await rateTicketAction(ticket.value.id, rating.value, rateOpinion.value.trim())
    currentStatus.value = 'RATED'
    addTimeline('评价', `评分 ${rating.value} 星${rateOpinion.value.trim() ? `：${rateOpinion.value.trim()}` : ''}`)
    syncRemoteTicket({
      status: 'RATED',
      score: rating.value,
      ratingOpinion: rateOpinion.value.trim(),
      ratedAt,
      timeline: [...timelineItems.value],
    })
    saveMockTicketPatch(ticket.value.id, {
      score: rating.value,
      ratingOpinion: rateOpinion.value.trim(),
      ratedAt,
      timeline: [...timelineItems.value],
    })
    rateDialog.value = false
    ElMessage.success('评价已提交')
  } catch (error) {
    ElMessage.error(error?.message || '评价提交失败，请稍后重试')
  } finally {
    actionLoading.value = false
  }
}
</script>

<template>
  <section v-loading="loading" class="app-page detail-page">
    <div v-if="loadError" class="panel error-banner">
      <span>{{ loadError }}</span>
      <button class="error-retry" type="button" @click="loadTicket">重试</button>
    </div>
    <div v-if="!loading && !canView" class="panel error-banner">
      <span>{{ canViewDeniedText }}</span>
    </div>

    <div v-if="canView" class="panel summary-panel">
      <div class="summary-main">
        <h2 class="ticket-number">{{ ticket.id }}</h2>
        <span class="state-tag" :class="statusTagClass">{{ statusLabel }}</span>
        <span class="urgency-state">优先级：{{ urgencyLabel }}</span>
        <span class="summary-category">
          {{ ticket.subLabel }}（大类：{{ categoryLabel }}）
        </span>
        <span class="summary-sla">SLA 截止 {{ ticket.slaDeadline }}</span>
        <span class="summary-sla">{{ ticket.slaRemaining }}</span>
      </div>
      <p v-if="ticket.relatedTicketId" class="dispatch-basis">
        疑似重复：已关联工单 {{ ticket.relatedTicketId }}
      </p>
    </div>

    <div v-if="canView" class="detail-grid">
      <div class="detail-left">
        <section class="panel info-panel">
          <h2 class="panel-title">基本信息</h2>
          <div class="info-grid">
            <div class="info-item">
              <span class="info-label">报修人</span>
              <span class="info-value">{{ ticket.reporter }}（{{ ticket.reporterDept }}）</span>
            </div>
            <div class="info-item">
              <span class="info-label">设备类型</span>
              <span class="info-value">{{ ticket.deviceType }}</span>
            </div>
            <div class="info-item">
              <span class="info-label">细标签</span>
              <span class="info-value">{{ ticket.subLabel }}</span>
            </div>
            <div class="info-item">
              <span class="info-label">大类</span>
              <span class="info-value">{{ categoryLabel }}</span>
            </div>
            <div class="info-item">
              <span class="info-label">优先级</span>
              <span class="info-value">{{ urgencyLabel }}</span>
            </div>
            <div class="info-item">
              <span class="info-label">当前处理人</span>
              <span class="info-value">{{ handlerDisplay }}</span>
            </div>
            <div class="info-item">
              <span class="info-label">创建时间</span>
              <span class="info-value">{{ ticket.createdAt }}</span>
            </div>
            <div class="info-item">
              <span class="info-label">受理时间</span>
              <span class="info-value">{{ ticket.acceptedAt }}</span>
            </div>
            <div class="info-item">
              <span class="info-label">退回次数</span>
              <span class="info-value">{{ ticket.returnCount }} / 2</span>
            </div>
            <div class="info-item">
              <span class="info-label">识别置信度</span>
              <span class="info-value">
                {{ confidenceText }}
                <span v-if="ticket.recognitionPending" class="recognition-flag">识别待确认</span>
              </span>
            </div>
          </div>
          <div v-if="!isReporter && (ticket.recognitionModel || ticket.recognitionTop3?.length)" class="recognition-block">
            <p>
              <span class="recognition-label">识别模型：</span>{{ ticket.recognitionModel || '—' }}
              <template v-if="ticket.recognitionDecision"> · 判定 {{ ticket.recognitionDecision }}</template>
            </p>
            <p v-if="ticket.recognitionTop3?.length">
              <span class="recognition-label">Top-3：</span>
              <span
                v-for="(item, index) in ticket.recognitionTop3"
                :key="`${item.label}-${index}`"
                class="top3-item"
              >
                {{ index + 1 }}. {{ item.label }} {{ Number(item.confidence ?? 0).toFixed(2) }}
              </span>
            </p>
          </div>

          <div v-if="isReporter && (canCancel || canRate)" class="reporter-actions">
            <p class="reporter-action-hint">
              {{ canCancel ? '受理前可撤销工单，撤销后不计入完成率' : '工单已完成，请为本次服务评价' }}
            </p>
            <div class="reporter-action-buttons">
              <el-button v-if="canCancel" size="small" @click="handleCancel">撤销工单</el-button>
              <el-button v-if="canRate" size="small" type="primary" @click="openRate">评价工单</el-button>
            </div>
          </div>
        </section>

        <section v-if="!isReporter" class="panel basis-panel">
          <h2 class="panel-title">判定与派单依据</h2>
          <div class="basis-list">
            <div class="basis-item">
              <span class="basis-label">类型</span>
              <span class="basis-text">{{ recognitionBasisText }}</span>
            </div>
            <div class="basis-item">
              <span class="basis-label">优先级</span>
              <span class="basis-text">{{ urgencyLabel }}</span>
            </div>
            <div class="basis-item">
              <span class="basis-label">派单</span>
              <span class="basis-text">{{ dispatchBasisText }}</span>
            </div>
          </div>
        </section>

        <section class="panel scene-panel">
          <h2 class="panel-title">故障现场（报修人上传）</h2>
          <div class="scene-body">
            <div v-if="sceneImage" class="scene-thumb">
              <el-image
                :src="sceneImage"
                :preview-src-list="scenePreview"
                fit="cover"
                class="scene-image"
              />
              <p class="scene-hint">点击查看原图</p>
            </div>
            <div v-else class="scene-thumb scene-thumb-empty">
              <span>报修人未上传现场截图</span>
            </div>
            <div class="scene-text">
              <p class="scene-description">故障描述：“{{ ticket.description }}”</p>
              <p class="scene-meta">
                描述字数 {{ ticket.description.length }} / 50 ·
                {{ sceneImage ? '截图已保存，处理人可查看' : '仅文字描述，可联系报修人补充截图' }}
              </p>
            </div>
          </div>
        </section>

        <section class="panel proof-panel">
          <h2 class="panel-title">完成凭证（处理人上传，≤ 3 张）</h2>
          <div v-if="displayProofItems.length || canUploadProof" class="proof-grid">
            <div
              v-for="(item, index) in displayProofItems"
              :key="`${item.url}-${index}`"
              class="proof-box is-filled proof-image-box"
            >
              <el-image
                :src="item.url"
                :preview-src-list="displayProofImages"
                :initial-index="index"
                fit="cover"
                class="proof-image"
              />
              <button
                v-if="item.removable"
                class="proof-remove"
                type="button"
                aria-label="删除完成照片"
                @click.stop="removeProof(item.localIndex)"
              >
                ×
              </button>
            </div>
            <div
              v-for="slot in (canUploadProof ? emptyProofCount : 0)"
              :key="`empty-${slot}`"
              class="proof-box is-clickable"
              role="button"
              tabindex="0"
              @click="openProofPicker"
              @keydown.enter.prevent="openProofPicker"
              @keydown.space.prevent="openProofPicker"
            >
              <span class="proof-plus">＋</span>
              <span class="proof-sub">上传照片</span>
            </div>
          </div>
          <p v-if="!displayProofItems.length && !canUploadProof" class="proof-empty">
            处理人尚未上传完成照片
          </p>
          <p v-if="proofError" class="proof-error">{{ proofError }}</p>
          <p v-if="canUploadProof" class="proof-note">
            jpg / png，单张 ≤ 5 MB，最多 3 张；提交处理结果时一并保存
          </p>
          <input
            ref="proofInputRef"
            class="proof-file-input"
            type="file"
            accept="image/jpeg,image/png"
            multiple
            @change="handleProofSelect"
          />
        </section>

        <section v-if="showResultPanel" class="panel result-panel">
          <h2 class="panel-title">处理结果（处理人反馈）</h2>
          <p class="result-opinion">
            <span class="result-label">处理意见：</span>
            {{ ticket.resultOpinion || '—' }}
          </p>
          <p class="result-meta">
            完成人：{{ ticket.handler || '—' }} · 完成时间：{{ ticket.completedAt || '—' }}
          </p>
          <p v-if="ticket.status === 'RATED'" class="result-meta">
            报修人评价：{{ ticket.score || '—' }} 星<template v-if="ticket.ratingOpinion"> · {{ ticket.ratingOpinion }}</template>
          </p>
        </section>
      </div>

      <div class="detail-right">
        <section class="panel timeline-panel">
          <h2 class="panel-title">流转时间线<span class="timeline-note">状态变更逐条记录</span></h2>
          <ul class="timeline-list">
            <li
              v-for="(item, index) in timelineItems"
              :key="`${item.title}-${index}`"
              class="timeline-item"
              :class="['is-' + (item.tone || 'primary'), { 'is-pending': item.state === 'pending' }]"
            >
              <span class="timeline-dot"></span>
              <div class="timeline-content">
                <div class="timeline-head">
                  <p class="timeline-title">{{ item.title }}</p>
                  <time class="timeline-time">{{ item.time }}</time>
                </div>
                <p v-if="item.operator || item.detail" class="timeline-meta">
                  <span v-if="item.operator" class="timeline-operator">{{ item.operator }}</span>
                  <span v-if="item.detail" class="timeline-detail">{{ item.detail }}</span>
                </p>
              </div>
            </li>
          </ul>
        </section>

        <section v-if="!isReporter" class="panel operation-panel">
          <h2 class="panel-title">操作区</h2>
          <div class="operation-grid">
            <el-button
              class="operation-button"
              :disabled="!canHandle || !['PENDING', 'ASSIGNED'].includes(currentStatus)"
              @click="handleAccept"
            >
              受理
            </el-button>
            <el-button
              class="operation-button is-primary"
              type="primary"
              :disabled="!canUploadProof"
              @click="openResult"
            >
              提交处理结果
            </el-button>
            <el-button
              class="operation-button"
              :disabled="!canHandle || !['ASSIGNED', 'PROCESSING'].includes(currentStatus) || Number(ticket.returnCount || 0) >= 2"
              @click="openReturn"
            >
              退回{{ Number(ticket.returnCount || 0) >= 2 ? '（已达上限）' : '' }}
            </el-button>
            <el-button
              class="operation-button"
              :disabled="!canReassign"
              @click="openDispatch"
            >
              {{ isPoolTicket ? '派单（管理员）' : '改派（管理员）' }}
            </el-button>
            <el-button
              v-if="isAdmin"
              class="operation-button is-danger"
              :disabled="!canClose"
              @click="handleClose"
            >
              关闭工单
            </el-button>
          </div>
          <p class="operation-hint">{{ operationHint }}</p>
        </section>
      </div>
    </div>

    <el-dialog v-model="resultDialog" title="提交处理结果" width="480px" append-to-body>
      <el-input
        v-model="resultOpinion"
        type="textarea"
        :rows="5"
        maxlength="500"
        show-word-limit
        resize="none"
        placeholder="请填写处理过程与结果，不超过 500 字"
      />
      <p class="result-dialog-tip">
        完成照片：{{ displayProofItems.length }} / 3 张。
        可关闭弹窗后在左侧“完成凭证”区上传，提交时一并保存。
      </p>
      <template #footer>
        <el-button @click="resultDialog = false">取消</el-button>
        <el-button
          type="primary"
          :loading="actionLoading"
          :disabled="!resultOpinion.trim()"
          @click="submitResult"
        >
          提交
        </el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="returnDialog" title="退回报修人" width="440px" append-to-body>
      <el-input
        v-model="returnReason"
        type="textarea"
        :rows="4"
        maxlength="200"
        show-word-limit
        resize="none"
        placeholder="请填写退回原因，便于报修人补充信息"
      />
      <template #footer>
        <el-button @click="returnDialog = false">取消</el-button>
        <el-button type="primary" @click="submitReturn">确认退回</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="dispatchDialog" :title="isPoolTicket ? '派单' : '改派工单'" width="440px" append-to-body>
      <el-form label-position="top">
        <el-form-item :label="isPoolTicket ? '派单给' : '改派给'">
          <el-select v-model="dispatchTarget" style="width: 100%">
            <el-option
              v-for="handler in handlerOptions"
              :key="handler.account"
              :label="`${handler.name}（${handler.dept}）`"
              :value="handler.account"
            />
          </el-select>
        </el-form-item>
        <el-form-item :label="isPoolTicket ? '派单说明' : '改派原因'">
          <el-input
            v-model="dispatchReason"
            type="textarea"
            :rows="3"
            maxlength="200"
            show-word-limit
            resize="none"
            :placeholder="isPoolTicket ? '请填写派单说明' : '请填写改派原因'"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dispatchDialog = false">取消</el-button>
        <el-button type="primary" @click="submitDispatch">{{ isPoolTicket ? '确认派单' : '确认改派' }}</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="rateDialog" title="评价工单" width="420px" append-to-body>
      <div class="rate-body">
        <el-rate v-model="rating" size="large" />
        <el-input
          v-model="rateOpinion"
          type="textarea"
          :rows="3"
          maxlength="100"
          show-word-limit
          resize="none"
          placeholder="补充评价（选填）"
        />
      </div>
      <template #footer>
        <el-button @click="rateDialog = false">取消</el-button>
        <el-button type="primary" @click="submitRate">提交评价</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.detail-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.error-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 18px;
  border-color: #e7b4b4;
  background: #fff6f6;
  color: var(--app-danger);
  font-size: 14px;
}

.error-retry {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--app-navy);
  cursor: pointer;
  font-family: var(--el-font-family);
  font-size: 14px;
  text-decoration: underline;
}

.summary-panel {
  position: relative;
  padding: 24px 28px 20px;
  border: 1px solid rgba(255, 255, 255, 0.08);
  background:
    radial-gradient(ellipse at 90% 0%, rgba(42, 91, 215, 0.34), transparent 44%),
    radial-gradient(ellipse at 2% 100%, rgba(15, 168, 162, 0.16), transparent 36%),
    linear-gradient(135deg, #0b1730 0%, #102a51 58%, #163c68 100%);
  box-shadow: 0 26px 54px -32px rgba(7, 18, 38, 0.55);
  color: #fff;
  overflow: hidden;
  isolation: isolate;
}

.summary-panel::after {
  position: absolute;
  top: -120px;
  right: -60px;
  z-index: -1;
  width: 300px;
  height: 300px;
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 50%;
  box-shadow: inset 0 0 0 54px rgba(255, 255, 255, 0.018);
  content: '';
  pointer-events: none;
}

.summary-panel:hover {
  border-color: rgba(255, 255, 255, 0.12);
  box-shadow: 0 30px 60px -32px rgba(7, 18, 38, 0.62);
}

.summary-main {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px 16px;
}

.ticket-number {
  color: #fff;
  font-size: 25px;
  font-weight: 700;
  letter-spacing: 0.01em;
}

.state-tag {
  display: inline-flex;
  align-items: center;
  height: 28px;
  padding: 0 11px;
  border: 1px solid rgba(255, 255, 255, 0.18);
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.10);
  color: #fff;
  font-size: 12px;
  font-weight: 600;
  backdrop-filter: blur(6px);
}

.state-tag.is-pending {
  border-color: rgba(245, 181, 74, 0.30);
  background: rgba(245, 158, 11, 0.18);
  color: #ffd78f;
}

.state-tag.is-processing {
  border-color: rgba(126, 166, 255, 0.30);
  background: rgba(42, 91, 215, 0.24);
  color: #d6e2ff;
}

.state-tag.is-done {
  border-color: rgba(74, 222, 168, 0.28);
  background: rgba(16, 185, 129, 0.18);
  color: #b7f2dc;
}

.state-tag.is-muted {
  border-color: rgba(255, 255, 255, 0.12);
  background: rgba(255, 255, 255, 0.07);
  color: rgba(255, 255, 255, 0.60);
}

.urgency-state {
  display: inline-flex;
  align-items: center;
  height: 28px;
  padding: 0 11px;
  border: 1px solid rgba(255, 162, 168, 0.24);
  border-radius: 999px;
  background: rgba(227, 77, 89, 0.16);
  color: #ffd0d4;
  font-size: 12px;
  font-weight: 600;
}

.summary-category {
  color: rgba(255, 255, 255, 0.84);
  font-size: 14px;
}

.summary-sla {
  color: rgba(255, 255, 255, 0.58);
  font-size: 13px;
}

.dispatch-basis {
  margin-top: 16px;
  padding-top: 12px;
  border-top: 1px solid rgba(255, 255, 255, 0.09);
  color: rgba(255, 255, 255, 0.52);
  font-size: 12px;
}

.detail-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.45fr) minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

.detail-left,
.detail-right {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.info-panel,
.scene-panel,
.proof-panel,
.timeline-panel,
.operation-panel {
  padding: 20px 22px 22px;
}

.timeline-note {
  margin-left: 8px;
  color: var(--app-text-secondary);
  font-size: 11px;
  font-weight: 400;
  letter-spacing: 0;
}

.reporter-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  margin-top: 18px;
  padding-top: 14px;
  border-top: 1px dashed rgba(23, 45, 83, 0.12);
}

.reporter-action-hint {
  color: var(--app-text-secondary);
  font-size: 12px;
  line-height: 1.6;
}

.reporter-action-buttons {
  display: flex;
  flex: 0 0 auto;
  gap: 8px;
}

.info-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  column-gap: 28px;
}

.info-item {
  display: flex;
  align-items: baseline;
  min-height: 38px;
  gap: 12px;
}

.info-label {
  flex: 0 0 96px;
  color: var(--app-text-secondary);
  font-size: 13px;
}

.info-value {
  color: var(--app-text);
  font-size: 13px;
}

.basis-panel {
  padding: 20px 22px 22px;
}

.basis-list {
  display: grid;
  gap: 12px;
  margin-top: 6px;
}

.basis-item {
  display: grid;
  grid-template-columns: 58px minmax(0, 1fr);
  align-items: start;
  gap: 12px;
}

.basis-label {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 24px;
  padding: 0 10px;
  border-radius: 7px;
  background: #f0f5ff;
  color: #2a5bd7;
  font-size: 12px;
  font-weight: 600;
  line-height: 24px;
  white-space: nowrap;
}

.basis-text {
  color: var(--app-text);
  font-size: 13.5px;
  line-height: 1.7;
}

.recognition-flag {
  display: inline-block;
  margin-left: 6px;
  padding: 1px 8px;
  border: 1px solid rgba(217, 119, 6, 0.24);
  border-radius: 999px;
  background: #fffaf0;
  color: #98631a;
  font-size: 11px;
  font-weight: 600;
  line-height: 18px;
  vertical-align: 1px;
}

.recognition-block {
  margin-top: 14px;
  padding: 12px 14px;
  border: 1px solid var(--app-card-border-light);
  border-radius: 12px;
  background: #f9fbff;
  color: var(--app-text-secondary);
  font-size: 13px;
  line-height: 1.7;
}

.recognition-label {
  color: var(--app-text-secondary);
}

.top3-item {
  display: inline-block;
  margin-right: 12px;
}

.scene-body {
  display: flex;
  gap: 20px;
  align-items: flex-start;
}

.scene-thumb {
  flex: 0 0 230px;
}

.scene-thumb-empty {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 230px;
  height: 150px;
  border: 1px dashed var(--app-card-border);
  border-radius: 12px;
  background: #f8fafc;
  color: var(--app-text-secondary);
  font-size: 13px;
  text-align: center;
  padding: 0 16px;
}

.scene-image {
  width: 230px;
  height: 150px;
  border: 1px solid var(--app-card-border);
  border-radius: 12px;
  background: #f4f7fb;
  box-shadow: var(--app-shadow-soft);
  cursor: zoom-in;
}

.scene-hint {
  margin-top: 6px;
  color: var(--app-text-secondary);
  font-size: 12px;
  text-align: center;
}

.scene-text {
  flex: 1;
  min-width: 0;
}

.scene-description {
  color: var(--app-text);
  font-size: 15px;
  line-height: 1.9;
}

.scene-meta {
  margin-top: 10px;
  color: var(--app-text-secondary);
  font-size: 13px;
  line-height: 1.7;
}

.proof-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
}

.proof-box {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 120px;
  border: 1.5px dashed rgba(42, 91, 215, 0.22);
  border-radius: 14px;
  background: #f9fbff;
  color: var(--app-text-secondary);
  font-size: 13px;
  text-align: center;
  transition: border-color 0.18s ease, background 0.18s ease;
}

.proof-box:hover {
  border-color: rgba(42, 91, 215, 0.4);
  background: #f4f8ff;
}

.proof-box.is-filled {
  border-style: solid;
  border-color: var(--app-card-border);
  background: #f4f7fc;
  color: var(--app-text);
}

.proof-main {
  font-size: 15px;
}

.proof-sub {
  margin-top: 2px;
  font-size: 13px;
}

.proof-plus {
  margin-bottom: 2px;
  color: var(--app-text);
  font-size: 24px;
  line-height: 1;
}

.proof-box.is-clickable {
  cursor: pointer;
  transition: border-color 0.2s ease, background 0.2s ease;
}

.proof-box.is-clickable:hover,
.proof-box.is-clickable:focus-visible {
  border-color: rgba(42, 91, 215, 0.48);
  background: #f4f8ff;
  outline: none;
}

.proof-image-box {
  position: relative;
  overflow: hidden;
  padding: 0;
}

.proof-image {
  width: 100%;
  height: 100%;
}

.proof-remove {
  position: absolute;
  top: 6px;
  right: 6px;
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  padding: 0;
  border: 1px solid rgba(255, 255, 255, 0.85);
  border-radius: 50%;
  background: rgba(31, 56, 100, 0.78);
  color: #fff;
  cursor: pointer;
  font-size: 16px;
  line-height: 1;
}

.proof-remove:hover {
  background: var(--app-accent-strong);
}

.proof-file-input {
  display: none;
}

.proof-empty,
.proof-note,
.proof-error,
.result-dialog-tip {
  margin-top: 8px;
  color: var(--app-text-secondary);
  font-size: 13px;
  line-height: 1.7;
}

.proof-error {
  color: var(--app-danger);
}

.result-panel {
  padding: 20px 22px 22px;
}

.result-opinion {
  color: var(--app-text);
  font-size: 14px;
  line-height: 1.9;
}

.result-label {
  color: var(--app-text-secondary);
}

.result-meta {
  margin-top: 6px;
  color: var(--app-text-secondary);
  font-size: 13px;
  line-height: 1.7;
}

.cancel-button {
  grid-column: 1 / -1;
  border-color: #d9b7b7;
  color: #9c4f4f;
}

.timeline-list {
  padding-top: 4px;
}

.timeline-item {
  position: relative;
  padding: 0 0 22px 26px;
}

.timeline-item::before {
  position: absolute;
  top: 12px;
  bottom: -2px;
  left: 5px;
  width: 1px;
  background: rgba(42, 91, 215, 0.14);
  content: '';
}

.timeline-item:last-child::before {
  display: none;
}

.timeline-dot {
  position: absolute;
  top: 4px;
  left: 0;
  width: 11px;
  height: 11px;
  border-radius: 50%;
  background: var(--app-gradient-primary);
  box-shadow: 0 0 0 3px rgba(42, 91, 215, 0.10);
}

.timeline-item.is-success .timeline-dot {
  background: linear-gradient(135deg, #2ea97a, #4cc38a);
  box-shadow: 0 0 0 3px rgba(46, 169, 122, 0.12);
}

.timeline-item.is-warning .timeline-dot {
  background: linear-gradient(135deg, #df982b, #efb650);
  box-shadow: 0 0 0 3px rgba(223, 152, 43, 0.14);
}

.timeline-item.is-muted .timeline-dot {
  background: #9aa7b8;
  box-shadow: 0 0 0 3px rgba(154, 167, 184, 0.16);
}

.timeline-item.is-pending .timeline-dot {
  border: 1px solid #9fb3d3;
  background: #fff;
  box-shadow: none;
}

.timeline-content {
  min-width: 0;
}

.timeline-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
}

.timeline-title {
  min-width: 0;
  color: var(--app-text);
  font-size: 15px;
  font-weight: 600;
  line-height: 1.4;
}

.timeline-time {
  flex: none;
  color: var(--app-text-secondary);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.timeline-item.is-pending .timeline-title {
  color: var(--app-text-secondary);
  font-weight: 500;
}

.timeline-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 4px;
  color: var(--app-text-secondary);
  font-size: 12.5px;
  line-height: 1.6;
}

.timeline-operator {
  color: #41506b;
  font-weight: 500;
}

.timeline-detail {
  color: var(--app-text-secondary);
}

.timeline-meta span + span::before {
  margin-right: 6px;
  color: #c4ccd9;
  content: '·';
}

.operation-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.operation-button {
  width: 100%;
  height: 42px;
  margin-left: 0;
  border-color: var(--app-card-border);
  background: #fff;
  color: var(--app-text);
}

.operation-button.is-primary {
  border-color: transparent;
  background: var(--app-gradient-primary);
  box-shadow: 0 10px 22px -16px rgba(42, 91, 215, 0.68);
  color: #fff;
}

.operation-button.is-danger {
  border-color: #e2bcbc;
  background: #fff8f8;
  color: #9c4f4f;
}

.operation-button.is-disabled,
.operation-button:disabled {
  border-color: #d7dfe9;
  background: #f3f5f9;
  color: #a3adbd;
  cursor: not-allowed;
}

.operation-button.is-primary.is-disabled,
.operation-button.is-primary:disabled {
  border-color: #dfe5ee;
  background: #e7ebf2;
  box-shadow: none;
  color: #98a3b4;
}

.rate-button {
  width: 100%;
  height: 42px;
  margin-top: 10px;
  margin-left: 0;
  border-color: transparent;
  background: var(--app-gradient-primary);
  box-shadow: 0 10px 22px -16px rgba(42, 91, 215, 0.68);
}

.operation-hint {
  margin-top: 10px;
  color: var(--app-text-secondary);
  font-size: 13px;
  text-align: center;
}

.rate-body {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

@media (max-width: 1100px) {
  .detail-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .detail-right {
    order: 2;
  }
}

@media (max-width: 760px) {
  .summary-main {
    gap: 8px 10px;
  }

  .ticket-number {
    font-size: 20px;
  }

  .info-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .scene-body {
    flex-direction: column;
  }

  .scene-thumb {
    flex-basis: auto;
    width: 100%;
  }

  .scene-image {
    width: 100%;
    height: 190px;
  }

  .proof-grid {
    gap: 10px;
  }

  .proof-box {
    height: 96px;
    font-size: 13px;
  }
}
</style>
