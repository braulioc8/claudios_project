import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'
import { execSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'

// Build version = git describe (docs/process/versionado.md). Nobody types a version by hand.
function version(): string {
  try {
    return execSync('git describe --tags --always', { stdio: ['ignore', 'pipe', 'ignore'] }).toString().trim()
  } catch {
    return 'dev'
  }
}

export default defineConfig({
  plugins: [react()],
  define: { __APP_VERSION__: JSON.stringify(version()) },
  resolve: { alias: { '@contract': fileURLToPath(new URL('../../contract', import.meta.url)) } },
  server: { fs: { allow: ['../..'] } },
  test: { environment: 'node', include: ['src/**/*.test.ts'] },
})
