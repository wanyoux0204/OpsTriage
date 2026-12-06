import { fileURLToPath, URL } from 'node:url'

import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// https://vite.dev/config/
export default defineConfig({
  plugins: [vue()],
  // 合并后由 Spring Boot 的 classpath:/static 提供页面，统一部署在同一端口
  base: '/',
  build: {
    // 直接产出到后端资源目录：mvn package 会自动打进 jar，无需额外拷贝
    outDir: fileURLToPath(new URL('../src/main/resources/static', import.meta.url)),
    emptyOutDir: true,
    assetsDir: 'assets',
  },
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
