import vue from '@vitejs/plugin-vue'
import { defineConfig, type Plugin } from 'vitest/config'
import { safePwa } from './pwa/build'

function disableCandidateModule(moduleName: string, exports: string): Plugin {
  const stub = '\0' + moduleName + '-disabled'
  return {
    name: 'disable-' + moduleName,
    enforce: 'pre',
    resolveId(source) {
      if (source === './' + moduleName) return stub
    },
    load(id) {
      if (id === stub) return exports
    },
  }
}

export default defineConfig(({ command }) => ({
  plugins: [
    vue(),
    safePwa(),
    command === 'build' && process.env.VITE_SCENE_CANDIDATES !== '1'
      ? disableCandidateModule('scene-plate-files', 'export function plate(){ return null }')
      : null,
    process.env.VITE_CINEMATIC_CANDIDATES !== '1'
      ? disableCandidateModule(
          'cinematic-candidates',
          'export function cinematicCandidate(){ return null }',
        )
      : null,
  ],
  test: {
    environment: 'jsdom',
    setupFiles: ['tests/setup.ts'],
    clearMocks: true,
    restoreMocks: true,
  },
}))
