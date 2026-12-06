<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { FILE_RULES } from '@/constants/ticket'
import { formatFileSize } from '@/utils/format'

const props = defineProps({
  modelValue: { type: Object, default: null },
  maxSize: { type: Number, default: FILE_RULES.maxSize },
  disabled: { type: Boolean, default: false },
})

const emit = defineEmits(['update:modelValue', 'change', 'remove'])

const inputRef = ref(null)
const cameraInputRef = ref(null)
const previewUrl = ref('')
const dragging = ref(false)
const errorText = ref('')
const currentFile = ref(null)

const fileMeta = computed(() => {
  const file = props.modelValue
  if (!file) return null
  return {
    name: file.name,
    size: formatFileSize(file.size),
  }
})

function isAccepted(file) {
  return FILE_RULES.accept.includes(file.type) || /\.(jpe?g|png)$/i.test(file.name)
}

function revokePreview() {
  if (previewUrl.value) {
    URL.revokeObjectURL(previewUrl.value)
    previewUrl.value = ''
  }
}

function setFile(file) {
  revokePreview()
  currentFile.value = file || null
  if (file) {
    previewUrl.value = URL.createObjectURL(file)
  }
}

watch(
  () => props.modelValue,
  (file) => {
    if (file === currentFile.value) return
    setFile(file)
    errorText.value = ''
  },
  { immediate: true },
)

function openPicker() {
  if (props.disabled) return
  inputRef.value?.click()
}

function openCamera() {
  if (props.disabled) return
  cameraInputRef.value?.click()
}

function validate(file) {
  if (!isAccepted(file)) {
    errorText.value = '仅支持 jpg / png 格式'
    return false
  }
  if (file.size > props.maxSize) {
    errorText.value = `图片超过 ${Math.round(props.maxSize / 1024 / 1024)}MB，请重新选择`
    return false
  }
  errorText.value = ''
  return true
}

function handleFile(file) {
  if (!file || props.disabled) return
  if (!validate(file)) return
  setFile(file)
  emit('update:modelValue', file)
  emit('change', file)
}

function handleInputChange(event) {
  const file = event.target.files?.[0]
  handleFile(file)
  event.target.value = ''
}

function onDragOver() {
  if (props.disabled) return
  dragging.value = true
}

function onDragLeave() {
  dragging.value = false
}

function onDrop(event) {
  dragging.value = false
  if (props.disabled) return
  handleFile(event.dataTransfer?.files?.[0])
}

function clear() {
  if (props.disabled) return
  setFile(null)
  errorText.value = ''
  emit('update:modelValue', null)
  emit('change', null)
  emit('remove')
}

onBeforeUnmount(revokePreview)
</script>

<template>
  <div class="image-upload" :class="{ 'is-disabled': disabled }">
    <div class="upload-grid">
      <div class="preview-box" :class="{ 'is-empty': !previewUrl }">
        <img v-if="previewUrl" :src="previewUrl" alt="故障截图预览" />
        <div v-else class="preview-empty">
          <p class="preview-empty-title">故障截图预览</p>
          <p class="preview-empty-sub">（可删除）</p>
        </div>
        <button
          v-if="previewUrl"
          class="preview-remove"
          type="button"
          aria-label="删除已选图片"
          @click="clear"
        >
          ×
        </button>
      </div>

      <div
        class="drop-box"
        :class="{ 'is-dragging': dragging }"
        role="button"
        :tabindex="disabled ? -1 : 0"
        @click="openPicker"
        @keydown.enter.prevent="openPicker"
        @keydown.space.prevent="openPicker"
        @dragover.prevent="onDragOver"
        @dragleave.prevent="onDragLeave"
        @drop.prevent="onDrop"
      >
        <p class="drop-title">
          <span class="drop-title-desktop">＋ 拖拽或点击上传</span>
          <span class="drop-title-mobile">＋ 拍照或从相册选择</span>
        </p>
        <p class="drop-format">jpg / png，单张 ≤ 5 MB</p>
        <div class="drop-actions">
          <button class="mobile-upload-button" type="button" @click.stop="openCamera">
            拍照上传
          </button>
          <button
            class="mobile-upload-button is-secondary"
            type="button"
            @click.stop="openPicker"
          >
            从相册选择
          </button>
        </div>
      </div>
    </div>

    <input
      ref="inputRef"
      class="file-input"
      type="file"
      accept="image/jpeg,image/png"
      @change="handleInputChange"
    />
    <input
      ref="cameraInputRef"
      class="file-input"
      type="file"
      accept="image/jpeg,image/png"
      capture="environment"
      @change="handleInputChange"
    />

    <p v-if="errorText" class="upload-note is-error">{{ errorText }}</p>
    <p v-else-if="fileMeta" class="upload-note">
      已选择：{{ fileMeta.name }} · {{ fileMeta.size }}
    </p>
    <p v-else class="upload-note">未上传照片：提交按钮不可用</p>
  </div>
</template>

<style scoped>
.image-upload {
  width: 100%;
}

.file-input {
  display: none;
}

.upload-grid {
  display: grid;
  grid-template-columns: 240px minmax(0, 1fr);
  gap: 18px;
}

.preview-box {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  height: 238px;
  overflow: hidden;
  border: 1px solid rgba(42, 91, 215, 0.16);
  border-radius: 16px;
  background: linear-gradient(180deg, #f8faff 0%, #f2f6fc 100%);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.8);
}

.preview-box.is-empty {
  background-color: #f7f9fd;
  background-image:
    linear-gradient(to top right, transparent calc(50% - 1px), rgba(154, 174, 208, 0.45) 50%, transparent calc(50% + 1px)),
    linear-gradient(to bottom right, transparent calc(50% - 1px), rgba(154, 174, 208, 0.45) 50%, transparent calc(50% + 1px));
}

.preview-box img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: contain;
}

.preview-empty {
  position: relative;
  z-index: 1;
  padding: 14px 18px;
  border: 1px solid rgba(42, 91, 215, 0.08);
  border-radius: 12px;
  background: rgba(250, 252, 255, 0.88);
  color: var(--app-text-secondary);
  text-align: center;
  backdrop-filter: blur(5px);
}

.preview-empty-title {
  color: var(--app-text);
  font-size: 14px;
  font-weight: 600;
}

.preview-empty-sub {
  margin-top: 2px;
  font-size: 12px;
}

.preview-remove {
  position: absolute;
  top: 10px;
  right: 10px;
  display: grid;
  place-items: center;
  width: 28px;
  height: 28px;
  padding: 0;
  border: 1px solid rgba(255, 255, 255, 0.82);
  border-radius: 50%;
  background: rgba(11, 23, 48, 0.72);
  color: #fff;
  cursor: pointer;
  font-size: 18px;
  line-height: 1;
  backdrop-filter: blur(4px);
  transition: background 0.18s ease, transform 0.18s ease;
}

.preview-remove:hover {
  background: var(--app-accent-strong);
  transform: scale(1.05);
}

.drop-box {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 238px;
  padding: 24px;
  border: 1.5px dashed rgba(42, 91, 215, 0.28);
  border-radius: 16px;
  background:
    radial-gradient(ellipse at 50% 0%, rgba(42, 91, 215, 0.07), transparent 62%),
    #f9fbff;
  cursor: pointer;
  text-align: center;
  transition:
    border-color 0.2s ease,
    background 0.2s ease,
    transform 0.2s ease,
    box-shadow 0.2s ease;
}

.drop-box:hover,
.drop-box.is-dragging {
  border-color: rgba(42, 91, 215, 0.55);
  background:
    radial-gradient(ellipse at 50% 0%, rgba(42, 91, 215, 0.11), transparent 62%),
    #f4f8ff;
  box-shadow: 0 12px 28px -24px rgba(42, 91, 215, 0.45);
  transform: translateY(-1px);
}

.drop-box:focus-visible {
  outline: 2px solid rgba(42, 91, 215, 0.28);
  outline-offset: 3px;
}

.drop-title {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  color: var(--app-text);
  font-size: 15px;
  font-weight: 600;
  line-height: 1.8;
}

.drop-title::before {
  display: grid;
  place-items: center;
  width: 46px;
  height: 46px;
  border: 1px solid rgba(42, 91, 215, 0.12);
  border-radius: 14px;
  background: linear-gradient(135deg, #eef4ff, #f6fbff);
  box-shadow: 0 8px 18px -14px rgba(42, 91, 215, 0.5);
  color: var(--app-accent);
  content: '↑';
  font-size: 20px;
  font-weight: 700;
}

.drop-title-mobile,
.drop-actions {
  display: none;
}

.drop-actions {
  justify-content: center;
  gap: 8px;
  margin-top: 14px;
}

.mobile-upload-button {
  padding: 8px 14px;
  border: 1px solid transparent;
  border-radius: 10px;
  background: var(--app-gradient-primary);
  color: #fff;
  cursor: pointer;
  font-family: var(--el-font-family);
  font-size: 13px;
  font-weight: 600;
  box-shadow: 0 8px 18px -14px rgba(42, 91, 215, 0.65);
}

.mobile-upload-button.is-secondary {
  border-color: var(--app-card-border);
  background: #fff;
  box-shadow: none;
  color: var(--app-navy);
}

.drop-format {
  margin-top: 2px;
  color: var(--app-text-secondary);
  font-size: 13px;
  line-height: 1.8;
}

.upload-note {
  margin-top: 9px;
  color: var(--app-text-secondary);
  font-size: 12px;
  line-height: 1.6;
}

.upload-note.is-error {
  color: var(--app-danger);
}

.is-disabled .drop-box {
  cursor: not-allowed;
  opacity: 0.6;
}

@media (max-width: 700px) {
  .upload-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .preview-box,
  .drop-box {
    height: 204px;
  }

  .drop-title-desktop {
    display: none;
  }

  .drop-title-mobile,
  .drop-actions {
    display: flex;
    flex-wrap: wrap;
  }
}
</style>
