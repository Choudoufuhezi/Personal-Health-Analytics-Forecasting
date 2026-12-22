import react from '@vitejs/plugin-react'
import tailwind from '@tailwindcss/vite'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react(), tailwind()],
  server: {
    host: '127.0.0.1',
    fs: { allow: ['.', '../../design-system/trajectory'] },
    proxy: {
      '/api/v1/': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: false,
      },
    },
  },
})
