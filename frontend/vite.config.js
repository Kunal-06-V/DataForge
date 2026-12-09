import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwind from '@tailwindcss/vite'

export default defineConfig({
  plugins: [react(), tailwind()],
  server: {
    proxy: {
      '/api': process.env.DATAFORGE_DEV_API || 'http://127.0.0.1:8000',
      '/health': process.env.DATAFORGE_DEV_API || 'http://127.0.0.1:8000',
    },
  },
  test: { environment: 'jsdom', include: ['tests/**/*.test.jsx'] },
})
