import dayjs from 'dayjs'
import { CONFIG_GROUPS, MOCK_LOGS, MOCK_USERS } from '@/mock/admin'
import { deleteConfig, getConfig, updateConfig } from '@/api/config'
import { getOperationLogs, getOperationLogOptions } from '@/api/log'
import { createUser, deleteUser, getUsers, updateUser } from '@/api/user'
import { USE_MOCK, mockDelay } from './mode'

const ADMIN_STATE_KEY = 'it_ticket_admin_mock_state'

function readAdminState() {
  try {
    return JSON.parse(sessionStorage.getItem(ADMIN_STATE_KEY) || '{}')
  } catch {
    return {}
  }
}

function writeAdminState(patch) {
  try {
    const state = { ...readAdminState(), ...patch }
    sessionStorage.setItem(ADMIN_STATE_KEY, JSON.stringify(state))
  } catch {
    // sessionStorage 不可用时只影响演示数据回看，不阻断页面操作
  }
}

function appendMockLog({ operator = 'admin', action, object, before = '—', after = '—', ip = '10.20.30.02' }) {
  const state = readAdminState()
  const logs = state.logs || []
  const log = {
    time: dayjs().format('YYYY-MM-DD HH:mm:ss'),
    operator,
    action,
    object,
    before,
    after,
    change: `${before} → ${after}`,
    ip,
  }
  writeAdminState({ logs: [log, ...logs] })
  return log
}

export function appendOperationLog(entry) {
  if (!USE_MOCK) return null
  return appendMockLog(entry)
}

function cloneGroups(groups) {
  return (groups || []).map((group) => ({
    ...group,
    items: (group.items || []).map((item) => ({ ...item })),
  }))
}

function cloneUsers(users) {
  return (users || []).map((user) => ({ ...user }))
}

/**
 * 页面用 ENABLED/DISABLED 表达账号状态，后端数据库用 ACTIVE/DISABLED。
 * 只在这一层做转换，页面逻辑不需要感知后端字段。
 */
function toApiStatus(status) {
  if (!status) return status
  return status === 'ENABLED' ? 'ACTIVE' : status
}

function fromApiStatus(status) {
  return status === 'ACTIVE' ? 'ENABLED' : status
}

function inferConfigType(key, rawType) {
  if (rawType) return rawType
  if (/CV_CONFIDENCE|CONFIDENCE_THRESHOLD/i.test(key)) return 'confidence'
  if (/THRESHOLD|CONFIDENCE|RATIO/i.test(key)) return 'ratio'
  if (/TIMEOUT|SECONDS|COUNT|MAX|MIN|LIMIT/i.test(key)) return 'integer'
  return 'text'
}

function normalizeConfigItem(item, groupKey) {
  const key = item.key || item.configKey || item.name || ''
  return {
    key,
    value: String(item.value ?? item.configValue ?? ''),
    scope: item.scope || item.effectiveScope || '仅对新工单',
    modifier: item.modifier || item.updatedBy || '系统',
    type: inferConfigType(key, item.type),
    group: item.group || item.groupKey || groupKey || 'threshold',
  }
}

function normalizeConfigGroups(payload) {
  const groups = payload?.groups
  if (Array.isArray(groups)) return cloneGroups(groups)

  const items = payload?.items || payload?.records || (Array.isArray(payload) ? payload : [])
  if (!Array.isArray(items) || items.length === 0) return []

  // 后端如果直接返回分组结构，原样保留。
  if (items[0]?.items) return cloneGroups(items)

  const groupMap = new Map()
  items.map((item) => normalizeConfigItem(item)).forEach((item) => {
    const key = item.group
    if (!groupMap.has(key)) {
      groupMap.set(key, {
        key,
        label: key === 'threshold' ? '识别阈值' : key === 'dispatch' ? '分派规则' : key === 'sla' ? 'SLA 时限' : '关键词表',
        items: [],
      })
    }
    groupMap.get(key).items.push(item)
  })
  return [...groupMap.values()]
}

export async function fetchConfigGroups() {
  if (USE_MOCK) {
    await mockDelay()
    const state = readAdminState()
    return cloneGroups(state.configGroups || CONFIG_GROUPS)
  }
  return normalizeConfigGroups(await getConfig())
}

export async function saveConfigItem({ key, value }) {
  if (USE_MOCK) {
    await mockDelay(120)
    const state = readAdminState()
    const groups = cloneGroups(state.configGroups || CONFIG_GROUPS)
    for (const group of groups) {
      const item = group.items.find((entry) => entry.key === key)
      if (!item) continue
      const before = item.value
      item.value = value
      item.modifier = `admin ${dayjs().format('MM-DD')}`
      writeAdminState({ configGroups: groups })
      appendMockLog({
        action: 'CONFIG',
        object: `CONFIG ${key}`,
        before,
        after: value,
      })
      return { ok: true }
    }
    throw new Error(`配置项 ${key} 不存在`)
  }
  return updateConfig({ key, value })
}

export async function addConfigItem(item) {
  if (USE_MOCK) {
    await mockDelay(120)
    const state = readAdminState()
    const groups = cloneGroups(state.configGroups || CONFIG_GROUPS)
    const group = groups.find((entry) => entry.key === item.group) || groups.find((entry) => entry.key === 'keywords')
    if (!group) throw new Error('配置分组不存在')
    group.items.push({ ...item, group: group.key })
    writeAdminState({ configGroups: groups })
    appendMockLog({
      action: 'CONFIG',
      object: `CONFIG ${item.key}`,
      before: '—',
      after: item.value,
    })
    return { ok: true }
  }
  return updateConfig({ key: item.key, value: item.value, scope: item.scope })
}

export async function deleteConfigItem(key) {
  if (USE_MOCK) {
    await mockDelay(120)
    const state = readAdminState()
    const groups = cloneGroups(state.configGroups || CONFIG_GROUPS)
    for (const group of groups) {
      const index = group.items.findIndex((item) => item.key === key)
      if (index === -1) continue
      const removed = group.items[index]
      group.items.splice(index, 1)
      writeAdminState({ configGroups: groups })
      appendMockLog({
        action: 'CONFIG',
        object: `CONFIG ${key}`,
        before: removed.value,
        after: '已删除',
      })
      return { ok: true }
    }
    throw new Error(`配置项 ${key} 不存在`)
  }
  return deleteConfig(key)
}

function normalizeLogs(payload) {
  const records = payload?.records || payload?.items || (Array.isArray(payload) ? payload : [])
  return records.map((log) => ({
    ...log,
    time: log.time || log.createdAt || '',
    operator: log.operator || log.operatorName || '',
    action: log.action || log.actionType || '',
    object: log.object || log.objectType || '',
    before: log.before ?? log.beforeValue ?? '—',
    after: log.after ?? log.afterValue ?? '—',
    change: log.change || `${log.before ?? log.beforeValue ?? '—'} → ${log.after ?? log.afterValue ?? '—'}`,
    ip: log.ip || log.ipAddress || '—',
  }))
}

export async function fetchLogs(params = {}) {
  if (USE_MOCK) {
    await mockDelay()
    const state = readAdminState()
    const records = [...(state.logs || []), ...MOCK_LOGS]
      .map((item) => ({ ...item }))
      .sort((a, b) => b.time.localeCompare(a.time))
    return { records, total: records.length }
  }
  const payload = await getOperationLogs(params)
  const records = normalizeLogs(payload)
  return { records, total: Number(payload?.total ?? records.length) }
}

export async function fetchLogOptions() {
  if (USE_MOCK) {
    await mockDelay(60)
    return {
      actions: [...new Set(MOCK_LOGS.map((item) => item.action))].sort(),
      objectTypes: [...new Set(MOCK_LOGS.map((item) => String(item.object || '').split(' ')[0]))]
        .filter(Boolean)
        .sort(),
    }
  }
  const payload = await getOperationLogOptions()
  const toValues = (list) => (list || []).map((item) => (item && item.value != null ? item.value : item))
  return { actions: toValues(payload?.actions), objectTypes: toValues(payload?.objectTypes) }
}

function normalizeUsers(payload) {
  const records = payload?.records || payload?.items || (Array.isArray(payload) ? payload : [])
  return records.map((user) => ({
    ...user,
    userId: user.userId ?? user.id,
    account: user.account || user.username || '',
    name: user.name || user.realName || '',
    employeeId: user.employeeId || user.employeeNo || '—',
    dept: user.dept || user.department || '—',
    role: user.role || 'REPORTER',
    status: fromApiStatus(user.status) || 'ENABLED',
  }))
}

export async function fetchUsers(params = {}) {
  if (USE_MOCK) {
    await mockDelay()
    const state = readAdminState()
    return cloneUsers(state.users || MOCK_USERS)
  }
  return normalizeUsers(await getUsers(params))
}

export async function updateUserRecord(payload) {
  if (USE_MOCK) {
    await mockDelay(120)
    const state = readAdminState()
    const users = cloneUsers(state.users || MOCK_USERS)
    const target = users.find((user) => user.account === (payload.account || payload.userId))
    if (!target) throw new Error('用户不存在')
    const before = `${target.role} / ${target.status}`
    if (payload.role) target.role = payload.role
    if (payload.status) target.status = payload.status
    writeAdminState({ users })
    appendMockLog({
      action: 'USER',
      object: `USER ${target.account}`,
      before,
      after: `${target.role} / ${target.status}`,
    })
    return { ok: true }
  }
  // 后端按数字主键更新，状态字段在这里做 ENABLED -> ACTIVE 转换
  await updateUser({
    userId: payload.userId,
    role: payload.role,
    dept: payload.dept,
    status: toApiStatus(payload.status),
  })
  return { ok: true, status: payload.status }
}

export async function deleteUserRecord({ account, userId, reason = '' }) {
  if (USE_MOCK) {
    await mockDelay(120)
    const state = readAdminState()
    const users = cloneUsers(state.users || MOCK_USERS)
    const targetAccount = account || userId
    const index = users.findIndex((user) => user.account === targetAccount)
    if (index === -1) throw new Error('用户不存在')
    const target = users[index]
    const before = `${target.role} / ${target.status}`
    users.splice(index, 1)
    writeAdminState({ users })
    appendMockLog({
      action: 'USER',
      object: `USER ${targetAccount}`,
      before,
      after: `已删除${reason ? `（${reason}）` : ''}`,
    })
    return { ok: true }
  }
  return deleteUser(account || userId, reason)
}

export async function createUserRecord(payload) {
  if (USE_MOCK) {
    await mockDelay(120)
    const state = readAdminState()
    const users = cloneUsers(state.users || MOCK_USERS)
    if (users.some((user) => user.account === payload.account)) {
      throw new Error('账号已存在')
    }
    users.push({ ...payload })
    writeAdminState({ users })
    appendMockLog({
      action: 'USER',
      object: `USER ${payload.account}`,
      before: '—',
      after: `${payload.role} / ${payload.status}`,
    })
    return { ...payload }
  }
  // 后端字段是 realName / employeeNo，状态用 ACTIVE；这里做一次映射并按表格字段返回
  const data = await createUser({
    account: payload.account,
    realName: payload.realName || payload.name,
    employeeNo: payload.employeeNo || payload.employeeId,
    dept: payload.dept,
    role: payload.role,
    status: toApiStatus(payload.status || 'ENABLED'),
  })
  return {
    userId: data?.userId,
    account: data?.account || payload.account,
    name: data?.realName || payload.name,
    employeeId: data?.employeeNo || payload.employeeId || '—',
    dept: data?.dept || payload.dept,
    role: data?.role || payload.role,
    status: fromApiStatus(data?.status) || payload.status || 'ENABLED',
  }
}
