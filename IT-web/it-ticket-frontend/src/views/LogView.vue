<script setup>
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import dayjs from 'dayjs'
import { fetchLogs, appendOperationLog } from '@/services/admin'
import { useUserStore } from '@/stores/user'

const userStore = useUserStore()
const logs = ref([])
const loading = ref(false)
const loadError = ref('')

async function loadLogs() {
  loading.value = true
  loadError.value = ''
  try {
    logs.value = await fetchLogs({
      operator: query.value.operator,
      objectType: query.value.objectType,
      action: query.value.action,
      from: query.value.dateRange?.[0],
      to: query.value.dateRange?.[1],
    })
  } catch (error) {
    logs.value = []
    loadError.value = error?.message || '操作日志加载失败，请稍后重试'
  } finally {
    loading.value = false
  }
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

const operators = computed(() => [...new Set(logs.value.map((item) => item.operator))])
const actions = ['DISPATCH', 'NOTIFY', 'TRANSITION', 'CONFIG', 'SUBMIT', 'USER', 'EXPORT']
const objectTypes = ['TICKET', 'CONFIG', 'USER', 'LOG']

function objectTypeOf(log) {
  return log.object.split(' ')[0]
}

const filteredLogs = computed(() =>
  logs.value.filter((log) => {
    if (query.value.operator && log.operator !== query.value.operator) return false
    if (query.value.objectType && objectTypeOf(log) !== query.value.objectType) return false
    if (query.value.action && log.action !== query.value.action) return false

    if (query.value.dateRange?.length === 2) {
      const day = log.time.slice(0, 10)
      if (day < query.value.dateRange[0] || day > query.value.dateRange[1]) return false
    }
    return true
  }),
)

function applyQuery() {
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
  loadLogs()
}

function escapeCsv(value) {
  return `"${String(value ?? '').replace(/"/g, '""')}"`
}

function exportCsv() {
  const rows = filteredLogs.value
  if (rows.length === 0) {
    ElMessage.warning('当前筛选结果为空，无法导出')
    return
  }
  if (rows.length > 1000) {
    ElMessage.warning('单次导出上限 1000 条，请缩小时间范围')
    return
  }

  const header = ['时间', '操作人', '操作类型', '对象', '变更前 → 变更后', '来源 IP']
  const content = [header, ...rows.map((row) => [
    row.time,
    row.operator,
    row.action,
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
    object: `LOG 当日 ${rows.length} 条`,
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
}

onMounted(loadLogs)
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
            v-for="name in operators"
            :key="name"
            :label="`操作人：${name}`"
            :value="name"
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
            :label="`对象类型：${type}`"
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
            :label="`操作类型：${action}`"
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
            <tr v-for="(log, index) in filteredLogs" :key="`${log.time}-${index}`">
              <td>{{ log.time }}</td>
              <td>{{ log.operator }}</td>
              <td>
                <span class="action-code" :class="{ 'is-export': log.action === 'EXPORT' }">
                  {{ log.action }}
                </span>
              </td>
              <td>{{ log.object }}</td>
              <td>{{ log.change }}</td>
              <td>{{ log.ip }}</td>
            </tr>

            <tr v-if="filteredLogs.length === 0">
              <td class="empty-cell" colspan="6">
                当前筛选条件下没有日志，调整条件后重新查询
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <div class="panel stat-panel">
      共 {{ filteredLogs.length }} 条 · 每页 20 条 · 导出上限 1000 条，超出时提示缩小时间范围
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
