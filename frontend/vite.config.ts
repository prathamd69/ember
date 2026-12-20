import {defineConfig} from 'vitest/config'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
export default defineConfig({plugins:[react(),tailwindcss()],test:{env:{VITE_API_BASE_URL:'http://mock.test',VITE_USE_MOCKS:'true'}}})
