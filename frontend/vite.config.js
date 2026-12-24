import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import AutoImport from 'unplugin-auto-import/vite'
import Components from 'unplugin-vue-components/vite'
import { ElementPlusResolver } from 'unplugin-vue-components/resolvers'
import * as ElementPlusIcons from '@element-plus/icons-vue'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const ICON_NAMES = new Set(Object.keys(ElementPlusIcons))

// 模板中的静态图标按需引入；动态菜单图标由 src/icons.js 显式映射。
function ElementPlusIconResolver() {
  return {
    type: 'component',
    resolve(name) {
      if (ICON_NAMES.has(name)) return { name, from: '@element-plus/icons-vue' }
      return undefined
    },
  }
}

export default defineConfig({
  plugins: [
    vue(),
    AutoImport({ resolvers: [ElementPlusResolver()], dts: false }),
    Components({ resolvers: [ElementPlusIconResolver(), ElementPlusResolver({ importStyle: 'css' })], dts: false }),
  ],
  base: './',
  build: {
    outDir: path.resolve(__dirname, '../netpivot/web'),
    emptyOutDir: true,
    chunkSizeWarningLimit: 3000,
    rollupOptions: {
      output: {
        manualChunks: {
          'vue-vendor': ['vue', 'vue-router'],
          'element-plus': ['@element-plus/icons-vue'],
          'cytoscape': ['cytoscape', 'cytoscape-dagre', 'cytoscape-svg'],
          'x6-topology': [
            '@antv/x6',
            '@antv/x6-plugin-history',
            '@antv/x6-plugin-snapline',
            '@antv/x6-plugin-minimap',
            '@antv/x6-plugin-export',
            '@dagrejs/dagre',
          ],
        },
      },
    },
  },
  server: {
    port: 5173,
    proxy: {
      '/api': process.env.NETPIVOT_API || 'http://127.0.0.1:8800',
      '/wecom': process.env.NETPIVOT_API || 'http://127.0.0.1:8800',
    },
  },
})
