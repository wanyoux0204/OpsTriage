<script setup>
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import dayjs from 'dayjs'
import { fetchLogs, fetchLogOptions, appendOperationLog, fetchUsers } from '@/services/admin'
import { logActionLabel, logObjectLabel, logValueLabel } from '@/services/ticket'
import { useUserStore } from '@/stores/user'

const userStore = useUserStore()
const logs = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const operatorOptions = ref([])
const loading = ref(false)
const loadError = ref('')

/** 日期范围 → 后端要的 ISO 时间；结束日取当天 23:59:59，避免漏掉当天记录 */
function isoRangeOf(range) {
  if (!Array.isArray(range) || range.length !== 2 || !range[0] || !range[1]) {
    return { from: undefined, to: undefined }
  }
  return {
    from: `${range[0]}T00:00:00`,
    to: `${range[1]}T23:59:59`,
  }
}

async function loadLogs() {
  loading.value = true
  loadError.value = ''
  const { from, to } = isoRangeOf(query.value.dateRange)
  try {
    const result = await fetchLogs({
      page: page.value,
      size: pageSize.value,
      operator: query.value.operator || undefined,
      objectType: query.value.objectType || undefined,
      action: query.value.action || undefined,
      from,
      to,
    })
    // 后端给的是拆开的 objectType/objectId/before/after，表格要的是拼好的对象与变更串
    logs.value = result.records.map((row) => ({
      ...row,
      time: formatTime(row.time),
      // 自动分派等系统行为没有 operatorId，后端返回 null，这里显示成“系统”而不是空白
      operator: row.operator || '系统',
      actionText: logActionLabel(row.action),
      object: [logObjectLabel(row.objectType), row.objectId].filter(Boolean).join(' ') || '—',
      change: `${logValueLabel(row.before)} → ${logValueLabel(row.after)}`,
    }))
    total.value = result.total
  } catch (error) {
    logs.value = []
    total.value = 0
    loadError.value = error?.message || '操作日志加载失败，请稍后重试'
  } finally {
    loading.value = false
  }
}

function changePage(next) {
  page.value = next
  loadLogs()
}

/** 后端给的是带时区的 ISO 串，表格里统一显示成本地“年-月-日 时:分:秒” */
function formatTime(value) {
  return value ? dayjs(value).format('YYYY-MM-DD HH:mm:ss') : '—'
}

const draft = ref({
  operator: '',
  objectType: '',
  action: '',
  dateRange: [],
})

const query = ref({
  operator: '',
  objectType: '',
  action: '',
  dateRange: [],
})

const operators = ref([])
const actions = ref([])
const objectTypes = ref([])

/** 操作人下拉用管理员可见的用户列表，而不是当前页出现过的名字 */
async function loadOperators() {
  try {
    operators.value = (await fetchUsers()).map((user) => ({
      id: user.userId,
      name: user.name || user.account,
    }))
  } catch {
    operators.value = []
  }
}

/** 操作类型/对象类型的候选值取库里的真实值，避免写死的枚举和写入值不一致 */
async function loadOptions() {
  try {
    const options = await fetchLogOptions()
    // fetchLogOptions 已经归一成一维字符串数组
    actions.value = options.actions || []
    objectTypes.value = options.objectTypes || []
  } catch {
    actions.value = []
    objectTypes.value = []
  }
}

function applyQuery() {
  page.value = 1
  query.value = {
    operator: draft.value.operator,
    objectType: draft.value.objectType,
    action: draft.value.action,
    dateRange: draft.value.dateRange || [],
  }
  loadLogs()
}

function resetQuery() {
  draft.value = { operator: '', objectType: '', action: '', dateRange: [] }
  query.value = { operator: '', objectType: '', action: '', dateRange: [] }
  page.value = 1
  loadLogs()
}

function escapeCsv(value) {
  return `"${String(value ?? '').replace(/"/g, '""')}"`
}

/** 按当前筛选翻页取全量（后端单页上限 200，导出上限 1000 条） */
async function collectForExport() {
  const { from, to } = isoRangeOf(query.value.dateRange)
  const rows = []
  for (let p = 1; p <= 5; p += 1) {
    const result = await fetchLogs({
      page: p,
      size: 200,
      operator: query.value.operator || undefined,
      objectType: query.value.objectType || undefined,
      action: query.value.action || undefined,
      from,
      to,
    })
    rows.push(...result.records)
    if (rows.length >= result.total || result.records.length === 0) break
  }
  return rows.slice(0, 1000)
}

async function exportCsv() {
  let rows = []
  try {
    rows = await collectForExport()
  } catch (error) {
    ElMessage.error(error?.message || '导出失败，请稍后重试')
    return
  }
  if (rows.length === 0) {
    ElMessage.warning('当前筛选结果为空，无法导出')
    return
  }

  const header = ['时间', '操作人', '操作类型', '对象', '变更前 → 变更后', '来源 IP']
  const content = [header, ...rows.map((row) => [
    row.time,
    row.operator,
    row.actionText || logActionLabel(row.action),
    row.object,
    row.change,
    row.ip,
  ])]
    .map((row) => row.map(escapeCsv).join(','))
    .join('\r\n')

  const blob = new Blob([`\ufeff${content}`], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `操作日志_${dayjs().format('YYYYMMDD_HHmm')}.csv`
  link.click()
  URL.revokeObjectURL(url)

  logs.value.unshift({
    time: dayjs().format('YYYY-MM-DD HH:mm:ss'),
    operator: userStore.user?.name || 'admin',
    action: 'EXPORT',
    actionText: logActionLabel('EXPORT'),
    object: `日志 当日 ${rows.length} 条`,
    change: '— → 导出动作自身入库',
    ip: '10.20.30.02',
  })
  appendOperationLog({
    operator: userStore.user?.name || 'admin',
    action: 'EXPORT',
    object: `LOG 当日 ${rows.length} 条`,
    before: '—',
    after: '导出动作自身入库',
  })
  ElMessage.success('CSV 已导出，导出动作已写入日志')
  loadLogs()
}

onMounted(() => {
  loadOperators()
  loadOptions()
  loadLogs()
})
</script>

<template>
  <section v-loading="loading" class="app-page log-page">
    <div v-if="loadError" class="panel error-banner">
      <span>{{ loadError }}</span>
      <button class="error-retry" type="button" @click="loadLogs">重试</button>
    </div>
    <div class="panel filter-panel">
      <h2 class="panel-title">筛选</h2>

      <div class="filter-row">
        <el-select
          v-model="draft.operator"
          class="filter-select"
          placeholder="操作人：全部"
          clearable
        >
          <el-option
            v-for="operator in operators"
            :key="operator.id"
            :label="`操作人：${operator.name}`"
            :value="operator.id"
          />
        </el-select>

        <el-select
          v-model="draft.objectType"
          class="filter-select"
          placeholder="对象类型：全部"
          clearable
        >
          <el-option
            v-for="type in objectTypes"
            :key="type"
            :label="`对象类型：${logObjectLabel(type)}`"
            :value="type"
          />
        </el-select>

        <el-select
          v-model="draft.action"
          class="filter-select"
          placeholder="操作类型：全部"
          clearable
        >
          <el-option
            v-for="action in actions"
            :key="action"
            :label="`操作类型：${logActionLabel(action)}`"
            :value="action"
          />
        </el-select>

        <el-date-picker
          v-model="draft.dateRange"
          class="filter-date"
          type="daterange"
          value-format="YYYY-MM-DD"
          start-placeholder="时间"
          end-placeholder="结束时间"
          range-separator="~"
        />

        <el-button type="primary" @click="applyQuery">查询</el-button>
        <el-button @click="resetQuery">重置</el-button>
        <el-button class="export-button" @click="exportCsv">导出 CSV</el-button>
      </div>
    </div>

    <div class="panel table-panel">
      <div class="table-scroll">
        <table class="data-table log-table">
          <thead>
            <tr>
              <th class="col-time">时间</th>
              <th class="col-operator">操作人</th>
              <th class="col-action">操作类型</th>
              <th class="col-object">对象</th>
              <th>变更前 → 变更后</th>
              <th class="col-ip">来源 IP</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(log, index) in logs" :key="`${log.time}-${index}`">
              <td>{{ formatTime(log.time) }}</td>
              <td>{{ log.operator }}</td>
              <td>
                <span class="action-code" :class="{ 'is-export': log.action === 'EXPORT' }">
                  {{ log.actionText || logActionLabel(log.action) }}
                </span>
              </td>
              <td>{{ log.object }}</td>
              <td>{{ log.change }}</td>
              <td>{{ log.ip }}</td>
            </tr>

            <tr v-if="logs.length === 0">
              <td class="empty-cell" colspan="6">
                当前筛选条件下没有日志，调整条件后重新查询
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <div class="panel stat-panel">
      <span>共 {{ total }} 条 · 每页 {{ pageSize }} 条 · 导出上限 1000 条</span>
      <el-pagination
        v-if="total > pageSize"
        class="log-pager"
        layout="prev, pager, next"
        :current-page="page"
        :page-size="pageSize"
        :total="total"
        background
        small
        @current-change="changePage"
      />
    </div>
  </section>
</template>

<style scoped>
.log-page {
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

.filter-panel {
  padding: 18px 22px 20px;
}

.filter-panel .panel-title {
  margin-bottom: 14px;
  font-size: 17px;
}

.export-button {
  border-color: var(--app-card-border);
  background: #fff;
  color: var(--app-accent-strong);
}

.table-panel {
  padding: 0;
  overflow: hidden;
}

.table-scroll {
  overflow-x: auto;
}

.log-table {
  min-width: 1020px;
}

.log-table th {
  height: 52px;
  font-size: 13px;
}

.log-table td {
  height: 58px;
}

.col-time {
  width: 170px;
}

.col-operator {
  width: 100px;
}

.col-action {
  width: 125px;
}

.col-object {
  width: 200px;
}

.col-ip {
  width: 135px;
}

.action-code {
  color: var(--app-accent-strong);
  font-family: var(--el-font-family);
  font-size: 13px;
  font-weight: 600;
}

.action-code.is-export {
  color: #2f6fb0;
  font-weight: 700;
}

.empty-cell {
  padding: 50px 14px;
  color: var(--app-text-secondary);
  text-align: center;
}

.stat-panel {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 14px 20px;
  color: var(--app-text-secondary);
  font-size: 13px;
}

@media (max-width: 900px) {
  .filter-select {
    width: calc(50% - 5px);
  }

  .filter-date {
    width: 100%;
  }
}
</style>
