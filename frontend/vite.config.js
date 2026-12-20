import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const __dirname = path.dirname(fileURLToPath(import.meta.url))

export default defineConfig({
  plugins: [vue()],
  base: './',
  build: {
    outDir: path.resolve(__dirname, '../netpivot/web'),
    emptyOutDir: true,
    chunkSizeWarningLimit: 3000,
    rollupOptions: {
      output: {
        manualChunks: {
          'vue-vendor': ['vue', 'vue-router'],
          'element-plus': ['element-plus', '@element-plus/icons-vue'],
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
