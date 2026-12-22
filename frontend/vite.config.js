import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    watch: {
      // Docker on macOS does not forward file-change events into the container,
      // so the dev server must poll. Enabled by docker-compose.yml only.
      usePolling: process.env.VITE_USE_POLLING === 'true',
      interval: 300,
    },
  },
})
