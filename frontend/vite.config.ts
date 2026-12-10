import vue from '@vitejs/plugin-vue'
import { defineConfig, type Plugin } from 'vitest/config'
import { safePwa } from './pwa/build'

function disableUnsignedScenePlates(): Plugin {
  const stub = '\0scene-plate-files-disabled'
  return {
    name: 'disable-unsigned-scene-plates',
    enforce: 'pre',
    resolveId(source) {
      if (source.includes('scene-plate-files')) return stub
    },
    load(id) {
      if (id === stub) return 'export function plate(){ return null }'
    },
  }
}

export default defineConfig(({ command }) => ({
  plugins: [
    vue(),
    safePwa(),
    command === 'build' && process.env.VITE_SCENE_CANDIDATES !== '1'
      ? disableUnsignedScenePlates()
      : null,
  ],
  test: {
    environment: 'jsdom',
    setupFiles: ['tests/setup.ts'],
    clearMocks: true,
    restoreMocks: true,
  },
}))
