import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig(() => {
  const proxy = {
    '/api': {
      target: process.env.CF_API_TARGET || 'http://localhost:8000',
      changeOrigin: false,
      ws: true,
    },
  }
  return {
    plugins: [react()],
    // 서버의 CSP(default-src 'self')는 data: 글꼴을 막는다. 작은 글꼴 조각도 파일로 내보낸다.
    build: { assetsInlineLimit: (file: string) => (/\.woff2?$/.test(file) ? false : undefined) },
    server: { port: 5173, proxy },
    preview: { proxy },
  }
})
