<script setup>
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import dayjs from 'dayjs'
import {
  addConfigItem,
  deleteConfigItem,
  fetchConfigGroups,
  saveConfigItem,
} from '@/services/admin'

const groups = ref([])
const activeKey = ref('threshold')
const selectedKey = ref('')
const editForm = ref({ key: '', value: '', scope: '', type: '' })
const loading = ref(false)
const loadError = ref('')

async function loadConfig() {
  loading.value = true
  loadError.value = ''
  try {
    groups.value = await fetchConfigGroups()
    if (!groups.value.some((group) => group.key === activeKey.value)) {
      activeKey.value = groups.value[0]?.key || 'threshold'
    }
    selectItem(activeGroup.value?.items[0])
  } catch (error) {
    groups.value = []
    loadError.value = error?.message || '配置加载失败，请稍后重试'
  } finally {
    loading.value = false
  }
}

const activeGroup = computed(() =>
  groups.value.find((group) => group.key === activeKey.value),
)

const originalItem = computed(() =>
  activeGroup.value?.items.find((item) => item.key === selectedKey.value),
)

const validation = computed(() => {
  const value = String(editForm.value.value ?? '').trim()
  if (!value) {
    return { valid: false, message: '配置值不能为空' }
  }

  if (editForm.value.type === 'confidence') {
    const number = Number(value)
    if (Number.isNaN(number) || number < 0.3 || number > 0.9) {
      return {
        valid: false,
        message: `校验未通过：置信度须在 0.30–0.90 之间，当前值 ${value} 不在允许范围内，保存被拒绝并保留原值 ${originalItem.value?.value}`,
      }
    }
  }

  if (editForm.value.type === 'integer') {
    const number = Number(value)
    if (!/^\d+$/.test(value) || number <= 0) {
      return {
        valid: false,
        message: `校验未通过：该项须为正整数，当前值 ${value} 不在允许范围内`,
      }
    }
  }

  if (editForm.value.type === 'ratio') {
    const number = Number(value)
    if (Number.isNaN(number) || number < 0 || number > 1) {
      return {
        valid: false,
        message: `校验未通过：阈值须在 0–1 之间，当前值 ${value} 不在允许范围内`,
      }
    }
  }

  return { valid: true, message: '' }
})

function selectItem(item) {
  if (!item) {
    selectedKey.value = ''
    editForm.value = { key: '', value: '', scope: '', type: '' }
    return
  }
  selectedKey.value = item.key
  editForm.value = {
    key: item.key,
    value: item.value,
    scope: item.scope,
    type: item.type,
  }
}

function switchGroup(key) {
  activeKey.value = key
  selectItem(activeGroup.value?.items[0])
}

async function saveConfig() {
  if (!selectedKey.value || !validation.value.valid || !originalItem.value) return
  try {
    await saveConfigItem({ key: selectedKey.value, value: editForm.value.value })
    originalItem.value.value = editForm.value.value
    originalItem.value.modifier = `admin ${dayjs().format('MM-DD')}`
    ElMessage.success('配置已保存，仅对新工单生效')
  } catch (error) {
    ElMessage.error(error?.message || '配置保存失败，请稍后重试')
  }
}

function cancelEdit() {
  if (originalItem.value) {
    selectItem(originalItem.value)
  }
}

async function removeConfig(item) {
  try {
    await ElMessageBox.confirm(
      `确认删除配置项 ${item.key}？删除后写入操作日志，不能恢复。`,
      '删除配置项',
      { type: 'warning', confirmButtonText: '确认删除', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  try {
    await deleteConfigItem(item.key)
    const group = activeGroup.value
    if (group) {
      group.items = group.items.filter((entry) => entry.key !== item.key)
    }
    if (selectedKey.value === item.key) {
      selectItem(group?.items[0])
    }
    ElMessage.success('配置项已删除')
  } catch (error) {
    ElMessage.error(error?.message || '删除配置失败，请稍后重试')
  }
}

const addDialog = ref(false)
const newConfig = ref({ key: '', value: '', scope: '仅对新工单' })

function openAddDialog() {
  newConfig.value = { key: '', value: '', scope: '仅对新工单' }
  addDialog.value = true
}

async function addConfig() {
  if (!newConfig.value.key.trim() || !newConfig.value.value.trim()) {
    ElMessage.warning('请填写配置键和配置值')
    return
  }
  const item = {
    key: newConfig.value.key.trim(),
    value: newConfig.value.value.trim(),
    scope: newConfig.value.scope,
    modifier: `admin ${dayjs().format('MM-DD')}`,
    type: 'text',
    group: activeGroup.value?.key || 'keywords',
  }
  try {
    await addConfigItem(item)
    activeGroup.value.items.push(item)
    selectItem(item)
    addDialog.value = false
    ElMessage.success('配置项已新增')
  } catch (error) {
    ElMessage.error(error?.message || '新增配置失败，请稍后重试')
  }
}

onMounted(loadConfig)
</script>

<template>
  <section v-loading="loading" class="app-page config-page">
    <div v-if="loadError" class="panel error-banner">
      <span>{{ loadError }}</span>
      <button class="error-retry" type="button" @click="loadConfig">重试</button>
    </div>
    <div class="config-toolbar">
      <div class="config-tabs">
        <button
          v-for="group in groups"
          :key="group.key"
          class="config-tab"
          :class="{ 'is-active': group.key === activeKey }"
          type="button"
          @click="switchGroup(group.key)"
        >
          {{ group.label }}
        </button>
      </div>
      <el-button class="add-button" @click="openAddDialog">＋ 新增配置项</el-button>
    </div>

    <div class="config-grid">
      <div class="panel config-table-panel">
        <div class="config-table-scroll">
          <table class="data-table config-table">
            <thead>
              <tr>
                <th>配置键</th>
                <th class="col-value">配置值</th>
                <th class="col-scope">生效范围</th>
                <th class="col-modifier">修改人 / 时间</th>
                <th class="col-action">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="item in activeGroup?.items"
                :key="item.key"
                :class="{ 'is-active-row': item.key === selectedKey }"
              >
                <td class="config-key">{{ item.key }}</td>
                <td>{{ item.value }}</td>
                <td>{{ item.scope }}</td>
                <td>{{ item.modifier }}</td>
                <td>
                  <button class="text-action" type="button" @click="selectItem(item)">
                    编辑
                  </button>
                  <button class="text-action is-danger" type="button" @click="removeConfig(item)">
                    删除
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <aside class="panel edit-panel">
        <h2 class="panel-title">编辑配置项</h2>

        <template v-if="selectedKey">
          <div class="edit-field">
            <label>配置键</label>
            <el-input :model-value="editForm.key" readonly />
          </div>

          <div class="edit-field">
            <label>配置值</label>
            <el-input
              v-model="editForm.value"
              class="config-value-input"
              :class="{ 'is-invalid': !validation.valid }"
            />
          </div>

          <p v-if="!validation.valid" class="config-error">{{ validation.message }}</p>

          <div class="edit-field">
            <label>生效范围</label>
            <el-input :model-value="editForm.scope" readonly />
          </div>

          <div class="edit-actions">
            <el-button type="primary" :disabled="!validation.valid" @click="saveConfig">
              保存
            </el-button>
            <el-button @click="cancelEdit">取消</el-button>
          </div>
        </template>

        <div v-else class="edit-empty">从左侧配置表选择一项后进行编辑</div>
      </aside>
    </div>

    <section class="panel constraints-panel">
      <h2 class="panel-title">配置项分组与约束</h2>
      <ul class="constraint-list">
        <li>
          <strong>识别阈值组：</strong>
          置信度阈值（0.30–0.90，初值 0.60）；低于阈值时提交页切换为人工改选态。
        </li>
        <li>
          <strong>分派规则组：</strong>
          设备 / 网络 / 环境 / 其他四类映射到处理组，缺失映射时落值班队列，不阻塞提交。
        </li>
        <li>
          <strong>SLA 时限组：</strong>
          高 60 / 中 240 / 低 1440 分钟，属建议取值，须 IT 主管确认后作为验收依据。
        </li>
        <li>
          <strong>关键词表组：</strong>
          优先级判定词表可增删，修改后仅对新建工单生效，改造前后样本用于回归比对。
        </li>
      </ul>
    </section>

    <el-dialog v-model="addDialog" title="新增配置项" width="440px" append-to-body>
      <el-form label-position="top">
        <el-form-item label="配置键">
          <el-input v-model="newConfig.key" placeholder="例如 KEYWORD_DEVICE" />
        </el-form-item>
        <el-form-item label="配置值">
          <el-input v-model="newConfig.value" placeholder="请输入配置值" />
        </el-form-item>
        <el-form-item label="生效范围">
          <el-input v-model="newConfig.scope" readonly />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="addDialog = false">取消</el-button>
        <el-button type="primary" @click="addConfig">保存</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.config-page {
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

.config-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.config-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.config-tab {
  min-width: 124px;
  height: 40px;
  padding: 0 16px;
  border: 1px solid var(--app-card-border);
  border-radius: 12px;
  background: #fff;
  color: var(--app-text);
  cursor: pointer;
  font-family: var(--el-font-family);
  font-size: 14px;
  font-weight: 600;
  transition: border-color 0.18s ease, background 0.18s ease, color 0.18s ease, box-shadow 0.18s ease;
}

.config-tab:hover {
  border-color: rgba(42, 91, 215, 0.28);
  background: #f8faff;
  color: var(--app-accent-strong);
}

.config-tab.is-active {
  border-color: transparent;
  background: var(--app-gradient-primary);
  box-shadow: 0 10px 22px -16px rgba(42, 91, 215, 0.7);
  color: #fff;
}

.add-button {
  height: 38px;
  border-color: var(--app-navy);
  background: #fff;
  color: var(--app-navy);
}

.config-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.55fr) minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

.config-table-panel {
  padding: 0;
  overflow: hidden;
}

.config-table-scroll {
  overflow-x: auto;
}

.config-table {
  min-width: 720px;
}

.config-table th {
  height: 52px;
  font-size: 13px;
}

.config-table td {
  height: 52px;
  font-size: 13px;
}

.config-table tbody tr.is-active-row td {
  background: #f5f9ff;
}

.config-key {
  color: var(--app-text);
  font-weight: 600;
}

.col-value {
  width: 130px;
}

.col-scope {
  width: 120px;
}

.col-modifier {
  width: 130px;
}

.col-action {
  width: 100px;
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

.edit-panel {
  padding: 20px 22px 24px;
}

.edit-field {
  margin-bottom: 16px;
}

.edit-field label {
  display: block;
  margin-bottom: 7px;
  color: var(--app-text);
  font-size: 13px;
  font-weight: 600;
}

.config-value-input.is-invalid :deep(.el-input__wrapper) {
  box-shadow: 0 0 0 1px var(--app-danger) inset;
}

.config-error {
  margin: -4px 0 14px;
  color: var(--app-danger);
  font-size: 13px;
  line-height: 1.7;
}

.edit-actions {
  display: flex;
  gap: 10px;
  margin-top: 18px;
}

.edit-actions .el-button {
  flex: 1;
  height: 40px;
}

.edit-empty {
  padding: 40px 12px;
  color: var(--app-text-secondary);
  font-size: 13px;
  text-align: center;
}

.constraints-panel {
  padding: 20px 22px 22px;
}

.constraint-list {
  display: flex;
  flex-direction: column;
  gap: 11px;
}

.constraint-list li {
  position: relative;
  padding-left: 16px;
  color: var(--app-text);
  font-size: 13px;
  line-height: 1.8;
}

.constraint-list li::before {
  position: absolute;
  top: 9px;
  left: 0;
  width: 3px;
  height: 11px;
  border-radius: 999px;
  background: linear-gradient(180deg, var(--app-accent), rgba(42, 91, 215, 0.16));
  content: '';
}

.constraint-list strong {
  color: var(--app-text);
  font-weight: 600;
}

@media (max-width: 1100px) {
  .config-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}

@media (max-width: 640px) {
  .config-tabs {
    width: 100%;
  }

  .config-tab {
    min-width: 0;
    flex: 1;
  }

  .add-button {
    width: 100%;
  }
}
</style>
