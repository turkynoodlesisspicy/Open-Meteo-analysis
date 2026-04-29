import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// https://vite.dev/config/
export default defineConfig({
  plugins: [vue()],



// 加上下面这三行代码 👇
  server: {
    allowedHosts: true // 意思是：允许所有通过内网穿透进来的外部域名访问
  }
})