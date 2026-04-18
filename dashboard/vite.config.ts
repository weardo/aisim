import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import path from 'node:path';

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, 'src'),
    },
  },
  optimizeDeps: {
    include: ['elkjs'],
    esbuildOptions: {
      plugins: [
        {
          name: 'ignore-optional-web-worker',
          setup(build) {
            build.onResolve({ filter: /^web-worker$/ }, () => ({
              path: 'web-worker',
              namespace: 'empty-shim',
            }));
            build.onLoad({ filter: /.*/, namespace: 'empty-shim' }, () => ({
              contents: 'module.exports = {}',
              loader: 'js',
            }));
          },
        },
      ],
    },
  },
  server: {
    port: 5173,
    proxy: {
      '/api': { target: 'http://localhost:8000', changeOrigin: true },
    },
  },
  // @ts-expect-error vitest augments vite UserConfig with `test` at runtime
  test: {
    globals: true,
    environment: 'jsdom',
    setupFiles: ['./tests/setup.ts'],
    exclude: ['**/node_modules/**', '**/dist/**', 'tests/e2e/**'],
    coverage: { reporter: ['text', 'html'], exclude: ['tests/**', '**/*.test.*'] },
  },
});
