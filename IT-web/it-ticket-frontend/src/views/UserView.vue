<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { DEPARTMENTS, ROLE, ROLE_OPTIONS } from '@/constants/ticket'
import { ROLE_MATRIX } from '@/mock/admin'
import {
  createUserRecord,
  deleteUserRecord,
  fetchUsers,
  updateUserRecord,
} from '@/services/admin'

const users = ref([])
const keyword = ref('')
const showDeleted = ref(false)
const loading = ref(false)
const loadError = ref('')

async function loadUsers() {
  loading.value = true
  loadError.value = ''
  try {
    users.value = await fetchUsers({ includeDeleted: showDeleted.value })
  } catch (error) {
    users.value = []
    loadError.value = error?.message || '用户列表加载失败，请稍后重试'
  } finally {
    loading.value = false
  }
}

watch(showDeleted, loadUsers)

const STATUS_TEXT = { ENABLED: '启用', DISABLED: '停用', DELETED: '已删除' }

function statusText(status) {
  return STATUS_TEXT[status] || status
}

function statusClass(status) {
  if (status === 'ENABLED') return 'is-enabled'
  if (status === 'DELETED') return 'is-deleted'
  return 'is-disabled'
}

const filteredUsers = computed(() => {
  const value = keyword.value.trim().toLowerCase()
  if (!value) return users.value
  return users.value.filter(
    (user) =>
      user.account.toLowerCase().includes(value) ||
      user.name.toLowerCase().includes(value) ||
      user.employeeId.toLowerCase().includes(value),
  )
})

const pendingUser = ref(null)
const pendingMode = ref('停用')
const reason = ref('')

function roleLabel(role) {
  return ROLE[role]?.label || role
}

function startConfirm(user, mode) {
  pendingUser.value = user
  pendingMode.value = mode
  reason.value = ''
}

function startDelete(user) {
  if (user.account === 'admin') {
    ElMessage.warning('系统管理员账号不能删除，可先移交权限')
    return
  }
  pendingUser.value = user
  pendingMode.value = '删除'
  reason.value = ''
}

function cancelConfirm() {
  pendingUser.value = null
  reason.value = ''
}

async function confirmAction() {
  if (!pendingUser.value || !reason.value.trim()) return
  if (pendingMode.value === '删除') {
    try {
      await deleteUserRecord({
        account: pendingUser.value.account,
        reason: reason.value.trim(),
      })
      pendingUser.value = null
      reason.value = ''
      await loadUsers()
      ElMessage.success('账号已删除，历史工单与日志保留')
    } catch (error) {
      ElMessage.error(error?.message || '删除用户失败，请稍后重试')
    }
    return
  }
  const targetStatus = pendingMode.value === '停用' ? 'DISABLED' : 'ENABLED'
  try {
    await updateUserRecord({
      userId: pendingUser.value.userId,
      account: pendingUser.value.account,
      role: pendingUser.value.role,
      status: targetStatus,
      reason: reason.value.trim(),
    })
    pendingUser.value.status = targetStatus
    ElMessage.success(`账号已${pendingMode.value}`)
    pendingUser.value = null
    reason.value = ''
  } catch (error) {
    ElMessage.error(error?.message || `${pendingMode.value}失败，请稍后重试`)
  }
}

async function changeRole(user, role) {
  const previous = user.role
  user.role = role
  try {
    await updateUserRecord({
      userId: user.userId,
      account: user.account,
      role,
      status: user.status,
    })
    ElMessage.success(`已将 ${user.account} 的角色改为${roleLabel(role)}`)
  } catch (error) {
    user.role = previous
    ElMessage.error(error?.message || '角色修改失败，请稍后重试')
  }
}

const addDialog = ref(false)
const newUser = ref({
  account: '',
  name: '',
  employeeId: '',
  dept: '',
  role: 'REPORTER',
})

function openAddDialog() {
  newUser.value = {
    account: '',
    name: '',
    employeeId: '',
    dept: '',
    role: 'REPORTER',
  }
  addDialog.value = true
}

async function addUser() {
  if (!newUser.value.account.trim() || !newUser.value.name.trim() || !newUser.value.dept) {
    ElMessage.warning('请填写账号、姓名并选择部门')
    return
  }
  const user = {
    account: newUser.value.account.trim(),
    name: newUser.value.name.trim(),
    employeeId: newUser.value.employeeId.trim() || '—',
    dept: newUser.value.dept,
    role: newUser.value.role,
    status: 'ENABLED',
  }
  try {
    const created = await createUserRecord(user)
    users.value.push(created || user)
    addDialog.value = false
    ElMessage.success('用户已新增')
  } catch (error) {
    ElMessage.error(error?.message || '新增用户失败，请稍后重试')
  }
}

onMounted(loadUsers)
</script>

<template>
  <section v-loading="loading" class="app-page user-page">
    <div v-if="loadError" class="panel error-banner">
      <span>{{ loadError }}</span>
      <button class="error-retry" type="button" @click="loadUsers">重试</button>
    </div>
    <div class="toolbar-row">
      <div class="panel toolbar-panel">
        <h2 class="toolbar-title">
          用户表
          <em>（按工号或姓名检索，支持部门与角色筛选）</em>
        </h2>
        <div class="toolbar-tools">
          <el-input
            v-model="keyword"
            class="search-input"
            placeholder="输入工号或姓名"
            clearable
          />
          <el-checkbox v-model="showDeleted" class="show-deleted">
            显示已删除账号
          </el-checkbox>
        </div>
      </div>
      <el-button type="primary" class="add-user-button" @click="openAddDialog">
        ＋ 新增用户
      </el-button>
    </div>

    <div class="user-grid">
      <div class="panel user-table-panel">
        <div class="table-scroll">
          <table class="data-table user-table">
            <thead>
              <tr>
                <th class="col-account">账号</th>
                <th class="col-name">姓名 / 工号</th>
                <th class="col-dept">部门</th>
                <th class="col-role">角色</th>
                <th class="col-status">状态</th>
                <th class="col-action">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="user in filteredUsers" :key="user.account">
                <td>{{ user.account }}</td>
                <td>
                  <span class="user-name">{{ user.name }}</span>
                  <span class="user-employee"> / {{ user.employeeId }}</span>
                </td>
                <td>{{ user.dept }}</td>
                <td>
                  <el-select
                    :model-value="user.role"
                    class="role-select"
                    size="small"
                    :disabled="user.status === 'DELETED'"
                    @update:model-value="(value) => changeRole(user, value)"
                  >
                    <el-option
                      v-for="item in ROLE_OPTIONS"
                      :key="item.value"
                      :label="item.label"
                      :value="item.value"
                    />
                  </el-select>
                </td>
                <td>
                  <span class="status-tag" :class="statusClass(user.status)">
                    {{ statusText(user.status) }}
                  </span>
                </td>
                <td>
                  <button
                    v-if="user.status === 'DELETED'"
                    class="text-action"
                    type="button"
                    @click="startConfirm(user, '恢复')"
                  >
                    恢复
                  </button>
                  <template v-else>
                    <button
                      class="text-action"
                      type="button"
                      @click="startConfirm(user, user.status === 'ENABLED' ? '停用' : '启用')"
                    >
                      {{ user.status === 'ENABLED' ? '停用' : '启用' }}
                    </button>
                    <button
                      class="text-action is-danger"
                      type="button"
                      @click="startDelete(user)"
                    >
                      删除
                    </button>
                  </template>
                </td>
              </tr>

              <tr v-if="filteredUsers.length === 0">
                <td class="empty-cell" colspan="6">没有匹配的用户</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <aside class="panel confirm-panel">
        <h2 class="panel-title">敏感操作二次确认</h2>

        <template v-if="pendingUser">
          <p class="confirm-title">
            确认{{ pendingMode }}账号 {{ pendingUser.account }}（工号 {{ pendingUser.employeeId }}）？
          </p>
          <p class="confirm-desc">
            {{ pendingMode === '停用'
              ? '停用后该账号登录立即失效，已受理未完成的工单转交值班队列处理，历史记录保留可查。'
              : pendingMode === '删除'
                ? '删除后账号从用户表移除并无法登录；历史工单、处理记录与操作日志仍保留。建议优先使用停用。'
                : pendingMode === '恢复'
                  ? '恢复后账号从已删除状态回到启用，可重新登录；历史工单与操作日志继续保留。'
                  : '启用后该账号可重新登录，权限按当前角色生效。' }}
          </p>

          <label class="reason-label">原因（必填，写入操作日志）</label>
          <el-input
            v-model="reason"
            type="textarea"
            :rows="4"
            maxlength="100"
            show-word-limit
            resize="none"
            :placeholder="pendingMode === '停用'
              ? '例如：离职交接，账号由行政部门申请停用'
              : pendingMode === '删除'
                ? '例如：人员离职且账号不再保留，已确认无待办工单'
                : '例如：返岗恢复账号'"
          />

          <div class="confirm-actions">
            <el-button
              type="primary"
              :disabled="!reason.trim()"
              @click="confirmAction"
            >
              确认{{ pendingMode }}
            </el-button>
            <el-button @click="cancelConfirm">取消</el-button>
          </div>
        </template>

        <div v-else class="confirm-empty">
          从左侧用户表选择需要停用、启用、恢复或删除的账号，在此完成二次确认。
        </div>
      </aside>
    </div>

    <section class="panel matrix-panel">
      <h2 class="panel-title">角色权限</h2>
      <table class="data-table matrix-table">
        <thead>
          <tr>
            <th>功能</th>
            <th>报修人</th>
            <th>处理人</th>
            <th>管理员</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in ROLE_MATRIX" :key="row.feature">
            <td>{{ row.feature }}</td>
            <td>{{ row.reporter }}</td>
            <td>{{ row.handler }}</td>
            <td>{{ row.admin }}</td>
          </tr>
        </tbody>
      </table>
    </section>

    <el-dialog v-model="addDialog" title="新增用户" width="460px" append-to-body>
      <el-form label-position="top">
        <el-form-item label="账号">
          <el-input v-model="newUser.account" placeholder="登录账号" />
        </el-form-item>
        <el-form-item label="姓名">
          <el-input v-model="newUser.name" placeholder="姓名" />
        </el-form-item>
        <el-form-item label="工号">
          <el-input v-model="newUser.employeeId" placeholder="例如 E3001" />
        </el-form-item>
        <el-form-item label="部门">
          <el-select
            v-model="newUser.dept"
            filterable
            style="width: 100%"
            placeholder="请选择部门"
          >
            <el-option
              v-for="dept in DEPARTMENTS"
              :key="dept"
              :label="dept"
              :value="dept"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="角色">
          <el-select v-model="newUser.role" style="width: 100%">
            <el-option
              v-for="item in ROLE_OPTIONS"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="addDialog = false">取消</el-button>
        <el-button type="primary" @click="addUser">保存</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.user-page {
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

.toolbar-row {
  display: flex;
  align-items: stretch;
  gap: 16px;
}

.toolbar-panel {
  display: flex;
  flex: 1;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 18px 22px;
}

.toolbar-title {
  color: var(--app-heading);
  font-family: var(--el-font-family);
  font-size: 17px;
  font-weight: 700;
}

.toolbar-title em {
  font-family: var(--el-font-family);
  font-size: 12px;
  font-style: normal;
  font-weight: 400;
  color: var(--app-text-secondary);
}

.search-input {
  width: 280px;
}

.toolbar-tools {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}

.show-deleted {
  white-space: nowrap;
}

.add-user-button {
  flex: 0 0 auto;
  min-width: 156px;
  height: auto;
  border-color: transparent;
  background: var(--app-gradient-primary);
  box-shadow: 0 12px 26px -18px rgba(42, 91, 215, 0.72);
  font-size: 14px;
}

.user-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.55fr) minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

.user-table-panel {
  padding: 0;
  overflow: hidden;
}

.table-scroll {
  overflow-x: auto;
}

.user-table {
  min-width: 760px;
}

.user-table th {
  height: 52px;
  font-size: 13px;
}

.user-table td {
  height: 60px;
}

.col-account {
  width: 130px;
}

.col-name {
  width: 150px;
}

.col-dept {
  width: 110px;
}

.col-role {
  width: 130px;
}

.col-status {
  width: 90px;
}

.col-action {
  width: 120px;
}

.user-name {
  color: var(--app-text);
}

.user-employee {
  color: var(--app-text);
}

.role-select {
  width: 120px;
}

.status-tag {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 48px;
  height: 24px;
  padding: 0 10px;
  border: 1px solid rgba(23, 45, 83, 0.12);
  border-radius: 999px;
  background: #f6f8fc;
  font-size: 12px;
  font-weight: 600;
}

.status-tag.is-enabled {
  border-color: rgba(15, 153, 110, 0.18);
  background: #effaf5;
  color: var(--app-success);
}

.status-tag.is-disabled {
  border-color: rgba(100, 116, 139, 0.14);
  background: #f3f5f9;
  color: var(--app-text-secondary);
}

.status-tag.is-deleted {
  border-color: rgba(180, 35, 24, 0.18);
  background: #fef3f2;
  color: #b42318;
}

.text-action {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--app-accent-strong);
  cursor: pointer;
  font-family: var(--el-font-family);
  font-size: 13px;
  font-weight: 600;
}

.text-action + .text-action {
  margin-left: 12px;
}

.text-action.is-danger {
  color: var(--app-danger);
}

.text-action:hover {
  text-decoration: underline;
}

.empty-cell {
  padding: 46px 14px;
  color: var(--app-text-secondary);
  text-align: center;
}

.confirm-panel {
  min-height: 280px;
  padding: 18px 22px 22px;
}

.confirm-title {
  color: var(--app-text);
  font-size: 15px;
  font-weight: 600;
  line-height: 1.7;
}

.confirm-desc {
  margin-top: 8px;
  color: var(--app-text-secondary);
  font-size: 13px;
  line-height: 1.7;
}

.reason-label {
  display: block;
  margin: 16px 0 6px;
  color: var(--app-text);
  font-size: 13px;
  font-weight: 600;
}

.confirm-actions {
  display: flex;
  gap: 10px;
  margin-top: 16px;
}

.confirm-actions .el-button {
  flex: 1;
  height: 40px;
  margin-left: 0;
}

.confirm-empty {
  padding: 54px 16px;
  color: var(--app-text-secondary);
  font-size: 13px;
  line-height: 1.8;
  text-align: center;
}

.matrix-panel {
  padding: 20px 22px 22px;
}

.matrix-table th {
  height: 44px;
  font-size: 13px;
}

.matrix-table td {
  height: 42px;
}

@media (max-width: 1100px) {
  .user-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .toolbar-row {
    flex-direction: column;
  }

  .add-user-button {
    width: 100%;
    height: 44px;
  }
}

@media (max-width: 640px) {
  .search-input {
    width: 100%;
  }

  .toolbar-tools {
    width: 100%;
  }
}
</style>
