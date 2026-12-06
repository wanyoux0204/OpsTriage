import { fileURLToPath, URL } from 'node:url'

import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// https://vite.dev/config/
export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: {
    port: 5173,
    proxy: {
      // 开发期：浏览器只访问同源 /api，由 Vite 转发到各服务，避免跨域
      // CV 服务的地址必须由代理转发，不能在前端代码里写死 http://cv-service:8001
      '/api/cv': {
        target: 'http://127.0.0.1:8001',
        changeOrigin: true,
      },
      '/api/nlp': {
        target: 'http://127.0.0.1:8002',
        changeOrigin: true,
      },
      '/api': {
        target: 'http://127.0.0.1:8080',
        changeOrigin: true,
      },
    },
  },
})
