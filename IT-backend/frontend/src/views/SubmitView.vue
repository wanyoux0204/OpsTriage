<script setup>
import { computed, ref, watch } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import ImageUpload from '@/components/ImageUpload.vue'
import { useUserStore } from '@/stores/user'
import { CATEGORY_MAJOR, CONFIDENCE_THRESHOLD } from '@/constants/ticket'
import { createTicketFlow, detectDuplicateTicket, recognizeImage } from '@/services/ticket'
import { USE_MOCK_CV } from '@/services/mode'

const router = useRouter()
const userStore = useUserStore()

const file = ref(null)
const description = ref('')
const confirmedCategory = ref('网络异常')
const submitting = ref(false)
const recognizing = ref(false)
const recognitionError = ref('')
const successVisible = ref(false)
const createdTicket = ref('')
const createdStatus = ref('PENDING')
const createdHandler = ref('')
const createdDept = ref('')
const urgencyInfo = ref(null)
const duplicateConfirmed = ref(false)

const categoryOptions = [
  '系统蓝屏或崩溃',
  '系统或软件报错弹窗',
  '网络异常',
  '打印机故障',
  '磁盘空间不足',
  '账号与权限异常',
  '硬件异常',
  '其他或非故障图片',
  '环境设施',
]
const categoryMap = {
  系统蓝屏或崩溃: 'DEVICE',
  系统或软件报错弹窗: 'DEVICE',
  网络异常: 'NETWORK',
  打印机故障: 'DEVICE',
  磁盘空间不足: 'DEVICE',
  账号与权限异常: 'OTHER',
  硬件异常: 'DEVICE',
  其他或非故障图片: 'OTHER',
  环境设施: 'ENVIRONMENT',
}

const demoRecognition = {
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

const recognition = ref(USE_MOCK_CV ? { ...demoRecognition } : null)
const recognitionConfidence = computed(() => Number(recognition.value?.confidence ?? 0))
const activeThreshold = computed(() => {
  const value = Number(recognition.value?.threshold ?? CONFIDENCE_THRESHOLD)
  return Number.isFinite(value) ? value : CONFIDENCE_THRESHOLD
})
const displayConfidence = computed(() =>
  recognition.value ? recognitionConfidence.value.toFixed(2) : '—',
)
const categoryLabel = computed(() =>
  recognition.value ? CATEGORY_MAJOR[recognition.value.category]?.label || '其他' : '待识别',
)
const top3 = computed(() => recognition.value?.top3 || [])
const isNonFault = computed(() => Boolean(recognition.value?.isNonfault))
const canSubmit = computed(
  () => Boolean(file.value) && description.value.trim().length > 0 && !recognizing.value,
)

async function runRecognition(image) {
  recognizing.value = true
  recognitionError.value = ''
  try {
    const result = await recognizeImage(image)
    recognition.value = result
    confirmedCategory.value = categoryOptions.includes(result.labelText)
      ? result.labelText
      : result.categoryOption || '其他或非故障图片'
  } catch (error) {
    recognition.value = null
    recognitionError.value = error?.message || '识别服务暂时不可用，请手动选择类别'
  } finally {
    recognizing.value = false
  }
}

watch(file, (image) => {
  if (!image) {
    recognition.value = USE_MOCK_CV ? { ...demoRecognition } : null
    recognitionError.value = ''
    return
  }
  runRecognition(image)
})

function resetForm() {
  file.value = null
  description.value = ''
  confirmedCategory.value = '网络异常'
  urgencyInfo.value = null
  duplicateConfirmed.value = false
  recognitionError.value = ''
}

async function submitForm() {
  if (!file.value) {
    ElMessage.warning('请先上传故障截图')
    return
  }
  if (!description.value.trim()) {
    ElMessage.warning('请填写故障描述')
    return
  }

  submitting.value = true
  try {
    const duplicate = await detectDuplicateTicket({
      description: description.value.trim(),
      category: categoryMap[confirmedCategory.value] || 'OTHER',
      user: userStore.user,
    })
    if (duplicate) {
      try {
        await ElMessageBox.confirm(
          `发现 24 小时内相似工单 ${duplicate.id}（${duplicate.summary}），可能为重复报修。仍要提交吗？`,
          '疑似重复工单',
          {
            type: 'warning',
            confirmButtonText: '仍要提交',
            cancelButtonText: '返回修改',
          },
        )
      } catch {
        submitting.value = false
        return
      }
    }

    const result = await createTicketFlow({
      file: file.value,
      description: description.value.trim(),
      category: categoryMap[confirmedCategory.value] || 'OTHER',
      user: userStore.user,
      relatedTicketId: duplicate?.id || '',
      confirmDuplicate: duplicateConfirmed.value,
    })
    createdTicket.value = result.ticket.id
    createdStatus.value = result.ticket.status || 'PENDING'
    createdHandler.value = result.ticket.handler || ''
    createdDept.value = result.ticket.handlerDept || ''
    urgencyInfo.value = result.urgency
    successVisible.value = true
  } catch (error) {
    if (error?.code === 1003 && !duplicateConfirmed.value) {
      try {
        await ElMessageBox.confirm(
          `${error.message || '发现疑似重复工单'}。仍要提交吗？`,
          '疑似重复工单',
          {
            type: 'warning',
            confirmButtonText: '仍要提交',
            cancelButtonText: '返回修改',
          },
        )
        duplicateConfirmed.value = true
        submitting.value = false
        return submitForm()
      } catch {
        submitting.value = false
        return
      }
    }
    ElMessage.error(error?.message || '提交失败，请稍后重试')
  } finally {
    submitting.value = false
  }
}

function continueSubmit() {
  successVisible.value = false
  resetForm()
}

function goDetail() {
  successVisible.value = false
  router.push(`/tickets/${createdTicket.value}`)
}
</script>

<template>
  <section class="app-page submit-page">
    <div class="breadcrumb">
      <RouterLink to="/tickets">← 返回工单列表</RouterLink>
    </div>

    <div class="submit-grid">
      <div class="panel form-panel">
        <section class="form-section">
          <h2 class="form-title">
            <span>①</span>
            <span>故障截图</span>
            <em>（必传，1 张）</em>
          </h2>
          <ImageUpload v-model="file" />
        </section>

        <section class="form-section">
          <h2 class="form-title">
            <span>②</span>
            <span>故障描述</span>
            <em>（必填，不超过 50 字）</em>
          </h2>
          <el-input
            v-model="description"
            type="textarea"
            :rows="4"
            maxlength="50"
            show-word-limit
            resize="none"
            placeholder="例如：整组电脑无法访问共享盘，弹窗提示证书错误，四人同时受影响"
          />
        </section>

        <section class="form-section is-last">
          <h2 class="form-title">
            <span>③</span>
            <span>识别结果</span>
            <em>（系统给出，可改选）</em>
          </h2>

          <div class="result-box">
            <div class="result-main">
              <p class="result-category">
                {{ recognition?.labelText || '待识别' }}
                <span>（大类：{{ categoryLabel }}）</span>
              </p>
              <p class="result-meta">
                <span>置信度 <strong>{{ displayConfidence }}</strong></span>
                <span>模型 <strong>{{ recognition?.model || '—' }}</strong></span>
              </p>
            </div>
            <div class="result-select-wrap">
              <span class="result-select-label">确认类别</span>
              <el-select v-model="confirmedCategory" class="result-select">
                <el-option
                  v-for="item in categoryOptions"
                  :key="item"
                  :label="item"
                  :value="item"
                />
              </el-select>
            </div>
          </div>

          <div v-if="recognizing" class="rule-banner result-banner">
            正在请求 CV 识别，最多等待 3 秒……
          </div>
          <div v-else-if="recognitionError" class="rule-banner result-banner">
            <strong>识别不可用：</strong>{{ recognitionError }}，请手动选择类别后提交。
            <button class="inline-retry" type="button" @click="runRecognition(file)">重试</button>
          </div>

          <p class="top3">
            Top-3：
            <template v-if="top3.length">
              <span v-for="(item, index) in top3" :key="`${item.label}-${index}`">
                {{ index + 1 }} {{ item.label }} {{ item.confidence.toFixed(2) }}
              </span>
            </template>
            <span v-else>上传截图后展示</span>
          </p>
          <div v-if="isNonFault" class="rule-banner result-banner">
            <strong>非故障截图：</strong>该图更像与故障无关的截图，将归入“其他”大类，不计入识别准确率。
          </div>
          <div
            v-else-if="recognition && recognitionConfidence < activeThreshold"
            class="rule-banner result-banner"
          >
            <strong>建议人工确认：</strong>识别置信度低于 {{ activeThreshold.toFixed(2) }}，请在右侧改选类别后继续提交
          </div>
          <p v-else-if="recognition" class="confidence-note">
            识别置信度不低于 {{ activeThreshold.toFixed(2) }}，可直接提交；如类别不符，可在右侧改选。
          </p>
          <p v-else class="confidence-note">
            识别服务不可用时仍可提交，系统会按你确认的类别建单。
          </p>
        </section>

        <div class="form-actions">
          <el-button
            type="primary"
            size="large"
            :disabled="!canSubmit"
            :loading="submitting"
            @click="submitForm"
          >
            提交报修
          </el-button>
          <el-button size="large" @click="resetForm">重置</el-button>
        </div>
      </div>

      <aside class="panel notice-panel">
        <h2 class="panel-title">报修须知</h2>

        <div class="notice-group">
          <h3 class="notice-title">提交之后</h3>
          <ul class="notice-list">
            <li>系统自动识别故障类别，并按类别分派到对应部门的处理人</li>
            <li>目标部门暂无可用处理人时进入待受理池，由管理员派单</li>
            <li>处理人接单后状态变为“处理中”，可在工单列表查看进度</li>
            <li>处理完成后可在工单详情确认结果并评价</li>
          </ul>
        </div>

        <div class="notice-group">
          <h3 class="notice-title">服务时限</h3>
          <ul class="notice-list">
            <li><span class="notice-key">严重</span>60 分钟内处理</li>
            <li><span class="notice-key">一般</span>4 小时内处理</li>
            <li><span class="notice-key">轻微</span>24 小时内处理</li>
          </ul>
          <p class="notice-note">自提交时间起算，具体以工单上的 SLA 截止时间为准。</p>
        </div>

        <div class="notice-group">
          <h3 class="notice-title">填写建议</h3>
          <ul class="notice-list">
            <li>截图尽量包含完整报错窗口或异常界面</li>
            <li>描述写清故障现象和影响范围（仅自己 / 多人）</li>
            <li>同一问题请勿重复提交，补充信息可在原工单里跟进</li>
          </ul>
        </div>

        <div class="notice-group">
          <h3 class="notice-title">温馨提示</h3>
          <ul class="notice-list">
            <li>附件支持 jpg / png，单张不超过 5MB</li>
            <li>提交后请留意处理人的电话或消息</li>
          </ul>
        </div>
      </aside>
    </div>

    <el-dialog
      v-model="successVisible"
      title="提交成功"
      width="420px"
      append-to-body
      :close-on-click-modal="false"
    >
      <div class="success-body">
        <p>工单号：<strong>{{ createdTicket }}</strong></p>
        <p>
          当前状态：<strong>{{ createdStatus === 'ASSIGNED' ? '已分派' : '待受理' }}</strong>
        </p>
        <p v-if="createdStatus === 'ASSIGNED'">
          处理人：<strong>{{ createdDept }} · {{ createdHandler }}</strong>
        </p>
        <p class="muted small">
          {{ createdStatus === 'ASSIGNED'
            ? '工单已按故障类别分派到对应部门，等待处理人受理。'
            : '对应部门暂无可用处理人，工单已进入待受理池，管理员可派单。' }}
        </p>
      </div>
      <template #footer>
        <el-button @click="continueSubmit">继续报修</el-button>
        <el-button type="primary" @click="goDetail">查看工单</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.submit-page {
  padding-top: 0;
}

.breadcrumb {
  display: flex;
  align-items: center;
  height: 46px;
  color: var(--app-text-secondary);
  font-size: 13px;
}

.breadcrumb a {
  display: inline-flex;
  align-items: center;
  padding: 5px 11px;
  border: 1px solid var(--app-card-border);
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.74);
  color: var(--app-text-secondary);
  font-size: 12px;
  transition: color 0.18s ease, border-color 0.18s ease, background 0.18s ease;
}

.breadcrumb a:hover {
  border-color: rgba(42, 91, 215, 0.22);
  background: #fff;
  color: var(--app-accent-strong);
}

.submit-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 360px;
  gap: 18px;
  align-items: start;
}

.form-panel {
  padding: 26px 28px 30px;
}

.form-section {
  margin-bottom: 22px;
  padding-bottom: 22px;
  border-bottom: 1px solid var(--app-card-border-light);
}

.form-section.is-last {
  margin-bottom: 0;
  padding-bottom: 0;
  border-bottom: none;
}

.form-title {
  display: flex;
  align-items: center;
  gap: 9px;
  margin-bottom: 16px;
  color: var(--app-heading);
  font-family: var(--el-font-family);
  font-size: 18px;
  font-weight: 700;
}

.form-title > span:first-child {
  display: grid;
  flex: 0 0 auto;
  place-items: center;
  width: 30px;
  height: 30px;
  border: 1px solid rgba(42, 91, 215, 0.12);
  border-radius: 10px;
  background: linear-gradient(135deg, #eef4ff, #f8fbff);
  color: var(--app-accent);
  font-family: var(--el-font-family);
  font-size: 16px;
  font-weight: 600;
}

.form-title em {
  font-family: var(--el-font-family);
  font-size: 12px;
  font-style: normal;
  font-weight: 400;
  color: var(--app-text-secondary);
}

.field-hint {
  margin-top: 7px;
  color: var(--app-text-secondary);
  font-size: 13px;
  line-height: 1.65;
}

.form-section :deep(.el-textarea__inner) {
  min-height: 112px;
  padding: 13px 15px 28px;
  border: 1px solid rgba(42, 91, 215, 0.12);
  border-radius: 12px;
  background: #fbfcfe;
  font-family: var(--el-font-family);
  font-size: 14px;
  line-height: 1.8;
  box-shadow: none;
}

.form-section :deep(.el-input__count) {
  right: 12px;
  bottom: 8px;
  background: transparent;
  color: var(--app-text-secondary);
  font-size: 13px;
}

.result-box {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  padding: 16px 18px;
  border: 1px solid rgba(42, 91, 215, 0.14);
  border-radius: 14px;
  background:
    radial-gradient(ellipse at 0% 0%, rgba(42, 91, 215, 0.08), transparent 46%),
    linear-gradient(180deg, #f8faff, #f3f7fd);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.8);
}

.result-category {
  color: var(--app-text);
  font-size: 17px;
  font-weight: 600;
  line-height: 1.4;
}

.result-category span {
  color: var(--app-text);
  font-size: 15px;
  font-weight: 400;
}

.result-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 24px;
  margin-top: 4px;
  color: var(--app-text-secondary);
  font-size: 14px;
}

.result-meta strong {
  color: var(--app-text);
  font-weight: 600;
}

.result-select-wrap {
  display: flex;
  align-items: center;
  gap: 8px;
}

.result-select-label {
  color: var(--app-text);
  font-size: 14px;
  white-space: nowrap;
}

.result-select {
  width: 156px;
}

.top3 {
  margin-top: 8px;
  color: var(--app-text);
  font-size: 14px;
  line-height: 1.7;
}

.top3 span + span::before {
  content: ' · ';
  color: var(--app-text-secondary);
}

.inline-retry {
  margin-left: 6px;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--app-navy);
  cursor: pointer;
  font-family: var(--el-font-family);
  font-size: 13px;
  text-decoration: underline;
}

.result-banner {
  margin-top: 10px;
  font-size: 13px;
}

.confidence-note {
  margin-top: 8px;
  color: var(--app-text-secondary);
  font-size: 13px;
  line-height: 1.7;
}

.form-actions {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 14px;
  margin-top: 24px;
}

.form-actions .el-button {
  min-width: 100px;
  height: 44px;
  font-size: 16px;
}

.form-actions .el-button--primary {
  min-width: 160px;
  border-color: transparent;
  background: var(--app-gradient-primary);
  box-shadow: 0 12px 26px -16px rgba(42, 91, 215, 0.72);
}

.form-actions .el-button--primary.is-disabled,
.form-actions .el-button--primary:disabled {
  background: #dfe5ee;
  border-color: #dfe5ee;
  box-shadow: none;
  color: #8b97a8;
  cursor: not-allowed;
}

.notice-panel {
  display: flex;
  flex-direction: column;
  gap: 18px;
  padding: 20px 22px 24px;
}

.notice-group {
  display: flex;
  flex-direction: column;
}

.notice-title {
  position: relative;
  margin: 0;
  padding-left: 10px;
  color: var(--app-text);
  font-size: 13px;
  font-weight: 700;
  line-height: 1.5;
}

.notice-title::before {
  position: absolute;
  top: 50%;
  left: 0;
  width: 3px;
  height: 12px;
  border-radius: 999px;
  background: linear-gradient(180deg, var(--app-accent), rgba(42, 91, 215, 0.18));
  transform: translateY(-50%);
  content: '';
}

.notice-list {
  display: flex;
  flex-direction: column;
  gap: 7px;
  margin: 9px 0 0;
  padding: 0;
  list-style: none;
}

.notice-list li {
  position: relative;
  padding-left: 13px;
  color: var(--app-text-secondary);
  font-size: 13px;
  line-height: 1.75;
}

.notice-list li::before {
  position: absolute;
  top: 8px;
  left: 0;
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: rgba(42, 91, 215, 0.35);
  content: '';
}

.notice-key {
  display: inline-block;
  min-width: 40px;
  margin-right: 6px;
  color: var(--app-text);
  font-weight: 600;
}

.notice-note {
  margin-top: 9px;
  color: var(--app-text-secondary);
  font-size: 12px;
  line-height: 1.7;
}

.success-body p {
  margin-bottom: 10px;
  font-size: 15px;
}

.success-body strong {
  color: var(--app-accent-strong);
}

@media (max-width: 1100px) {
  .submit-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .notice-panel {
    order: 2;
  }
}

@media (max-width: 640px) {
  .form-panel {
    padding: 16px;
  }

  .form-title {
    font-size: 17px;
  }

  .result-select-wrap {
    width: 100%;
  }

  .result-select {
    flex: 1;
    width: auto;
  }

  .form-actions {
    align-items: stretch;
    flex-direction: column;
  }

  .form-actions .el-button {
    width: 100%;
    margin-left: 0;
  }
}
</style>
