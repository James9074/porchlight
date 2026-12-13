import { svelte } from '@sveltejs/vite-plugin-svelte';
import { defineConfig } from 'vitest/config';
import { alias } from './vite.config';

export default defineConfig({
  plugins: [svelte({ configFile: false })],
  resolve: { alias },
  test: {
    include: ['packages/**/*.test.ts', 'apps/**/*.test.ts', 'fixtures/**/*.test.ts'],
    exclude: ['**/node_modules/**', '**/dist*/**'],
    testTimeout: 30_000,
  },
});
