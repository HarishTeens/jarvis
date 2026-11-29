import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'

// Excalidraw lists a CDN as the backup source of every font. This app makes no outside
// request, so the backup points at this server too. The build fails if the text moves.
const FALLBACK =
  /`https:\/\/esm\.sh\/\$\{[\w$]+\.PKG_NAME\?`\$\{[\w$]+\.PKG_NAME\}@\$\{[\w$]+\.PKG_VERSION\}`:"@excalidraw\/excalidraw"\}\/dist\/prod\/`/g

function noFontCdn(): Plugin {
  let replaced = 0
  return {
    name: 'no-font-cdn',
    apply: 'build',
    transform(code) {
      if (!code.includes('ASSETS_FALLBACK_URL')) return
      const next = code.replace(FALLBACK, () => (replaced++, '`${location.origin}/assets/`'))
      return next === code ? undefined : { code: next, map: null }
    },
    buildEnd() {
      if (!replaced) this.error('the font CDN fallback of Excalidraw was not found')
    },
  }
}

export default defineConfig({
  plugins: [react(), noFontCdn()],
  define: { 'process.env.IS_PREACT': JSON.stringify('false') },
  build: { outDir: '../src/voice_relay/workspace/static', emptyOutDir: true },
})
