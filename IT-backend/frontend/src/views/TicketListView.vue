<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import dayjs from 'dayjs'
import {
  CATEGORY_MAJOR,
  CATEGORY_MAJOR_OPTIONS,
  PAGE_SIZE,
  TICKET_STATUS,
  TICKET_STATUS_OPTIONS,
  URGENCY,
  URGENCY_OPTIONS,
} from '@/constants/ticket'
import { fetchTickets } from '@/services/ticket'
import { useUserStore } from '@/stores/user'

const router = useRouter()
const userStore = useUserStore()

const draft = ref({
  status: '',
  category: '',
  urgency: '',
  dateRange: [],
})

const query = ref({
  status: '',
  category: '',
  urgency: '',
  dateRange: [],
})

const currentPage = ref(1)
const tickets = ref([])
const total = ref(0)
const loading = ref(false)
const loadError = ref('')

const pageCount = computed(() => Math.max(1, Math.ceil(total.value / PAGE_SIZE.default)))

const scopeHint = computed(() => {
  if (userStore.role === 'ADMIN') return '数据范围：全部部门工单'
  if (userStore.role === 'REPORTER') return '数据范围：仅本人提交的工单'
  return '数据范围：本部门待受理工单 + 本人处理的工单'
})

async function loadTickets() {
  loading.value = true
  loadError.value = ''
  try {
    const result = await fetchTickets({
      page: currentPage.value,
      size: PAGE_SIZE.default,
      status: query.value.status,
      category: query.value.category,
      urgency: query.value.urgency,
      dateRange: query.value.dateRange,
      viewer: {
        role: userStore.role,
        name: userStore.user?.name,
        dept: userStore.user?.dept,
      },
    })
    tickets.value = result.records
    total.value = result.total
  } catch (error) {
    tickets.value = []
    total.value = 0
    loadError.value = error?.message || '工单列表加载失败，请稍后重试'
  } finally {
    loading.value = false
  }
}

function applyQuery() {
  query.value = {
    status: draft.value.status,
    category: draft.value.category,
    urgency: draft.value.urgency,
    dateRange: draft.value.dateRange || [],
  }
  currentPage.value = 1
  loadTickets()
}

function resetQuery() {
  draft.value = { status: '', category: '', urgency: '', dateRange: [] }
  query.value = { status: '', category: '', urgency: '', dateRange: [] }
  currentPage.value = 1
  loadTickets()
}

function goPage(page) {
  if (page === currentPage.value) return
  currentPage.value = page
  loadTickets()
}

function goDetail(ticket) {
  router.push(`/tickets/${ticket.id}`)
}

function statusClass(status) {
  if (status === 'PENDING') return 'is-pending'
  if (status === 'PROCESSING' || status === 'ASSIGNED') return 'is-processing'
  if (status === 'DONE') return 'is-done'
  return 'is-muted'
}

function isOverdue(ticket) {
  if (!['PENDING', 'ASSIGNED', 'PROCESSING'].includes(ticket.status)) return false
  if (String(ticket.slaRemaining || '').includes('超时')) return true
  const match = String(ticket.slaDeadline || '').match(/^(\d{4}-\d{2}-\d{2} \d{2}:\d{2})/)
  if (!match) return false
  return dayjs(match[1], 'YYYY-MM-DD HH:mm').isBefore(dayjs())
}

onMounted(loadTickets)
</script>

<template>
  <section class="app-page list-page">
    <div class="panel filter-panel">
      <h2 class="panel-title">筛选</h2>

      <div class="filter-row">
        <el-select v-model="draft.status" class="filter-select" placeholder="状态：全部" clearable>
          <el-option
            v-for="item in TICKET_STATUS_OPTIONS"
            :key="item.value"
            :label="`状态：${item.label}`"
            :value="item.value"
          />
        </el-select>

        <el-select
          v-model="draft.category"
          class="filter-select"
          placeholder="类别：全部"
          clearable
        >
          <el-option
            v-for="item in CATEGORY_MAJOR_OPTIONS"
            :key="item.value"
            :label="`类别：${item.label}`"
            :value="item.value"
          />
        </el-select>

        <el-select
          v-model="draft.urgency"
          class="filter-select"
          placeholder="优先级：全部"
          clearable
        >
          <el-option
            v-for="item in URGENCY_OPTIONS"
            :key="item.value"
            :label="`优先级：${item.label}`"
            :value="item.value"
          />
        </el-select>

        <el-date-picker
          v-model="draft.dateRange"
          class="filter-date"
          type="daterange"
          value-format="YYYY-MM-DD"
          start-placeholder="创建时间"
          end-placeholder="结束时间"
          range-separator="~"
        />

        <el-button type="primary" @click="applyQuery">查询</el-button>
        <el-button @click="resetQuery">重置</el-button>
        <span class="total-text">共 {{ total }} 条</span>
      </div>
      <p class="scope-hint">{{ scopeHint }}</p>
    </div>

    <div v-if="loadError" class="panel error-banner">
      <span>{{ loadError }}</span>
      <button class="empty-reset" type="button" @click="loadTickets">重试</button>
    </div>

    <div v-loading="loading" class="panel table-panel">
      <div class="table-scroll">
        <table class="data-table ticket-table">
          <thead>
            <tr>
              <th class="col-id">工单号</th>
              <th>描述摘要</th>
              <th class="col-category">大类</th>
              <th class="col-urgency">优先级</th>
              <th class="col-status">状态</th>
              <th class="col-handler">处理人</th>
              <th class="col-time">创建时间</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="ticket in tickets"
              :key="ticket.id"
              class="is-clickable"
              :class="{ 'is-high': ticket.urgency === 'HIGH', 'is-overdue': isOverdue(ticket) }"
              @click="goDetail(ticket)"
            >
              <td class="ticket-id">{{ ticket.id }}</td>
              <td>{{ ticket.summary }}</td>
              <td>{{ CATEGORY_MAJOR[ticket.category]?.label }}</td>
              <td>
                <span
                  class="urgency-tag"
                  :class="{ 'is-high': ticket.urgency === 'HIGH' }"
                >
                  {{ URGENCY[ticket.urgency]?.label }}
                </span>
              </td>
              <td>
                <span class="status-text" :class="statusClass(ticket.status)">
                  {{ TICKET_STATUS[ticket.status]?.label }}
                </span>
                <span v-if="isOverdue(ticket)" class="overdue-tag">已超时</span>
              </td>
              <td>{{ ticket.handler }}</td>
              <td class="time-cell">{{ ticket.createdAt }}</td>
            </tr>

            <tr v-if="tickets.length === 0">
              <td class="empty-cell" colspan="7">
                <span>暂无符合条件的工单</span>
                <button class="empty-reset" type="button" @click="resetQuery">
                  清空筛选
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <div v-loading="loading" class="ticket-mobile-list">
      <article
        v-for="ticket in tickets"
        :key="ticket.id"
        class="ticket-mobile-card"
        :class="{ 'is-high': ticket.urgency === 'HIGH' }"
        role="button"
        tabindex="0"
        @click="goDetail(ticket)"
        @keydown.enter.prevent="goDetail(ticket)"
      >
        <div class="mobile-card-head">
          <span class="mobile-ticket-id">{{ ticket.id }}</span>
          <span
            class="urgency-tag"
            :class="{ 'is-high': ticket.urgency === 'HIGH' }"
          >
            {{ URGENCY[ticket.urgency]?.label }}
          </span>
        </div>
        <p class="mobile-summary">{{ ticket.summary }}</p>
        <div class="mobile-meta">
          <span>{{ CATEGORY_MAJOR[ticket.category]?.label }}</span>
          <span class="status-text" :class="statusClass(ticket.status)">
            {{ TICKET_STATUS[ticket.status]?.label }}
          </span>
          <span v-if="isOverdue(ticket)" class="overdue-tag">已超时</span>
          <span>{{ ticket.handler }}</span>
        </div>
        <p class="mobile-time">{{ ticket.createdAt }}</p>
      </article>

      <div v-if="tickets.length === 0" class="panel mobile-empty">
        <span>暂无符合条件的工单</span>
        <button class="empty-reset" type="button" @click="resetQuery">清空筛选</button>
      </div>
    </div>

    <div class="panel pager">
      <span class="pager-info">
        每页 10 条 · 共 {{ pageCount }} 页
      </span>
      <div class="pager-buttons">
        <button
          v-for="page in pageCount"
          :key="page"
          class="pager-button"
          :class="{ 'is-active': page === currentPage }"
          type="button"
          @click="goPage(page)"
        >
          {{ page }}
        </button>
      </div>
    </div>
  </section>
</template>

<style scoped>
.list-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.filter-panel {
  padding: 18px 22px 20px;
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

.filter-panel .panel-title {
  margin-bottom: 14px;
  font-size: 17px;
}

.total-text {
  margin-left: 4px;
  color: var(--app-text);
  font-size: 14px;
  white-space: nowrap;
}

.scope-hint {
  margin: 12px 0 0;
  color: var(--app-text-secondary);
  font-size: 12px;
  line-height: 1.6;
}

.table-panel {
  padding: 0;
  overflow: hidden;
}

.ticket-mobile-list {
  display: none;
}

.table-scroll {
  overflow-x: auto;
}

.ticket-table {
  min-width: 980px;
}

.ticket-table th {
  height: 54px;
  font-size: 13px;
}

.ticket-table td {
  height: 60px;
}

.col-id {
  width: 180px;
}

.col-category {
  width: 90px;
}

.col-urgency {
  width: 95px;
}

.col-status {
  width: 110px;
}

.col-handler {
  width: 110px;
}

.col-time {
  width: 165px;
}

.ticket-id {
  color: var(--app-text);
  font-size: 14px;
  font-weight: 600;
  letter-spacing: 0.01em;
}

.time-cell {
  color: var(--app-text);
}

.empty-cell {
  padding: 50px 14px;
  color: var(--app-text-secondary);
  text-align: center;
}

.empty-reset {
  margin-left: 12px;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--app-accent-strong);
  cursor: pointer;
  font-family: var(--el-font-family);
  font-size: 13px;
  font-weight: 600;
  text-decoration: underline;
}

.pager {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 22px;
}

.pager-info {
  color: var(--app-text-secondary);
  font-size: 13px;
}

.pager-buttons {
  display: flex;
  gap: 6px;
}

.pager-button {
  min-width: 36px;
  height: 34px;
  padding: 0 10px;
  border: 1px solid var(--app-card-border);
  border-radius: 10px;
  background: #fff;
  color: var(--app-text);
  cursor: pointer;
  font-family: var(--el-font-family);
  font-size: 13px;
  font-weight: 600;
  transition: border-color 0.18s ease, background 0.18s ease, color 0.18s ease, box-shadow 0.18s ease;
}

.pager-button:hover {
  border-color: rgba(42, 91, 215, 0.28);
  background: #f8faff;
  color: var(--app-accent-strong);
}

.pager-button.is-active {
  border-color: transparent;
  background: var(--app-gradient-primary);
  box-shadow: 0 8px 18px -13px rgba(42, 91, 215, 0.7);
  color: #fff;
}

@media (max-width: 900px) {
  .filter-select {
    width: calc(50% - 5px);
  }

  .filter-date {
    width: 100%;
  }

  .total-text {
    width: 100%;
    margin-left: 0;
  }
}

@media (max-width: 640px) {
  .table-panel {
    display: none;
  }

  .ticket-mobile-list {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }

  .ticket-mobile-card {
    padding: 16px;
    border: 1px solid var(--app-card-border);
    border-left: 3px solid rgba(42, 91, 215, 0.28);
    border-radius: 14px;
    background: #fff;
    box-shadow: var(--app-shadow-soft);
    cursor: pointer;
    transition: border-color 0.18s ease, box-shadow 0.18s ease, transform 0.18s ease;
  }

  .ticket-mobile-card:hover {
    border-color: rgba(42, 91, 215, 0.25);
    box-shadow: 0 16px 32px -26px rgba(15, 35, 75, 0.38);
    transform: translateY(-1px);
  }

  .ticket-mobile-card.is-high {
    border-left-color: var(--app-danger);
  }

  .mobile-card-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
  }

  .mobile-ticket-id {
    color: var(--app-text);
    font-size: 14px;
    font-weight: 600;
    word-break: break-all;
  }

  .mobile-summary {
    margin: 8px 0;
    color: var(--app-text);
    font-size: 15px;
    line-height: 1.55;
  }

  .mobile-meta {
    display: flex;
    flex-wrap: wrap;
    gap: 6px 12px;
    color: var(--app-text-secondary);
    font-size: 13px;
  }

  .mobile-time {
    margin-top: 8px;
    color: var(--app-text-secondary);
    font-size: 12px;
  }

  .mobile-empty {
    padding: 30px 16px;
    color: var(--app-text-secondary);
    text-align: center;
  }

  .filter-select {
    width: 100%;
  }

  .filter-panel .panel-title em {
    display: none;
  }

  .filter-row :deep(.el-button) {
    flex: 1;
    margin-left: 0;
  }

  .pager {
    align-items: flex-start;
    flex-direction: column;
  }

  .pager-buttons {
    flex-wrap: wrap;
  }
}
</style>
