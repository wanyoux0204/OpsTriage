import dayjs from 'dayjs'

export function formatDateTime(value) {
  if (!value) return '—'
  const date = dayjs(value)
  return date.isValid() ? date.format('YYYY-MM-DD HH:mm') : '—'
}

export function formatDate(value) {
  if (!value) return '—'
  const date = dayjs(value)
  return date.isValid() ? date.format('YYYY-MM-DD') : '—'
}

export function formatFileSize(bytes) {
  if (bytes === null || bytes === undefined) return '—'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`
}

export function formatSlaRemaining(deadline) {
  if (!deadline) return '—'
  const diffMinutes = dayjs(deadline).diff(dayjs(), 'minute')
  if (diffMinutes < 0) return `已超时 ${Math.abs(diffMinutes)} 分钟`
  const hours = Math.floor(diffMinutes / 60)
  const minutes = diffMinutes % 60
  return hours > 0 ? `剩余 ${hours} 小时 ${minutes} 分` : `剩余 ${minutes} 分钟`
}

export function truncate(text, maxLength = 30) {
  if (!text) return '—'
  return text.length > maxLength ? `${text.slice(0, maxLength)}…` : text
}
