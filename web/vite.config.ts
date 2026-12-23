import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  base: './', // works on any static host, also in a sub-folder
  plugins: [react(), tailwindcss()],
})
