import request from '@/utils/request'

/**
 * 上传附件
 * @param {File} file 文件
 * @param {'FAULT_SCREENSHOT'|'COMPLETION_PHOTO'} attachType 附件类型
 * 返回 fileId、signedUrl、size
 */
export function uploadFile(file, attachType = 'FAULT_SCREENSHOT') {
  const formData = new FormData()
  formData.append('file', file)
  formData.append('attachType', attachType)
  return request.post('/file/upload', formData)
}
