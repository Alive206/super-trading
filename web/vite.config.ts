import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// 开发时将 API 请求转发到远端 traefik。
const proxy = { '/v1': 'http://10.8.8.45:8880' }

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: {
    port: 6666,
    strictPort: true,
    proxy,
  },
  preview: {
    proxy,
  },
})
