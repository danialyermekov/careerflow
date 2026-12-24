import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Chunk names stay what the pages are called, so a file in the network panel or in build/static/js says what it is.
const LANGUAGE = /\/src\/locales\/(en|ru|kk)\/index\.js$/
const chunkName = ({ facadeModuleId }) => {
  const id = (facadeModuleId || '').replaceAll('\\', '/')
  return `static/js/${LANGUAGE.test(id) ? `lang-${id.match(LANGUAGE)[1]}` : '[name]'}.[hash].js`
}

export default defineConfig({
  plugins: [react()],
  envPrefix: 'REACT_APP_', // the names set in Render, CI and .env files
  server: { port: 3000, strictPort: true }, // the port the backend allows (CORS_ORIGINS)
  // One name for a class in the browser's build and in the pages rendered by scripts/prerender.mjs.
  css: { modules: { generateScopedName: '[name]_[local]__[hash:base64:5]' } },
  build: {
    outDir: 'build',
    manifest: 'asset-manifest.json',
    // Phones up to about five years old. Vite's own default starts at Safari 16.4 and Chrome 111.
    target: ['chrome80', 'edge80', 'firefox78', 'safari14'],
    cssTarget: ['chrome88', 'edge88', 'firefox78', 'safari14'], // the first ones with :is(); older ones would get a wrong copy of it
    assetsInlineLimit: (file, content) => !file.endsWith('.woff2') && content.length < 10000, // a font is fetched only when a page has its letters
    rolldownOptions: {
      input: { main: 'index.html' },
      output: {
        entryFileNames: 'static/js/main.[hash].js',
        chunkFileNames: chunkName,
        assetFileNames: ({ names }) => names[0]?.endsWith('.css') ? 'static/css/[name].[hash][extname]' : 'static/media/[name].[hash][extname]',
      },
    },
  },
  test: {
    environment: 'jsdom',
    environmentOptions: { jsdom: { url: 'http://localhost/' } },
    globals: true,
    include: ['src/**/*.test.{js,jsx}'], // scripts/*.test.cjs run on node --test
    mockReset: true, // no test sees the mocked answers of the one before
    setupFiles: 'src/setupTests.js',
    css: { modules: { classNameStrategy: 'non-scoped' } }, // tests find elements by the class names in the source
  },
})
