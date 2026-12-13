import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { svelte } from '@sveltejs/vite-plugin-svelte';
import { defineConfig, type Plugin } from 'vite';

const UI = path.dirname(fileURLToPath(import.meta.url)), ROOT = path.join(UI, 'apps/porchlight');
const TITLE = 'Porchlight', GROUND = { light: '#F2F0F5', dark: '#16121B' };
export const alias = {
  '@fm/data': path.join(UI, 'packages/data/src/index.ts'),
  '@fm/kit': path.join(UI, 'packages/kit/src/index.ts'),
};

/** The page around the app: theme before first paint, and a word and a way out if it does not load. */
function shell(): Plugin {
  const fill = (s: string) => s.replaceAll('{{title}}', TITLE).replaceAll('{{light}}', GROUND.light).replaceAll('{{dark}}', GROUND.dark);
  return {
    name: 'shell',
    transformIndexHtml: {
      order: 'pre',
      handler: (html) => html.replace('<!--shell-->', () => fill(readFileSync(path.join(UI, 'shell.html'), 'utf8'))),
    },
  };
}

/**
 * Fonts as files. tools/font.py writes subset faces into CSS as data URIs; this turns each into a real file, so Vite hashes it,
 * it is cached on its own and it does not delay the stylesheet. CSS that already names a file is left alone.
 */
function fontFiles(): Plugin {
  const dir = path.join(UI, 'node_modules/.cache/fonts');
  return {
    name: 'font-files',
    enforce: 'pre',
    transform(code, id) {
      const file = id.split('?')[0]!;
      if (!file.endsWith('.css') || !code.includes('data:font/woff2;base64,')) return null;
      mkdirSync(dir, { recursive: true });
      const out = code.replace(/url\((['"]?)data:font\/woff2;base64,([A-Za-z0-9+/=]+)\1\)/g, (_, __, b64: string) => {
        const bytes = Buffer.from(b64, 'base64');
        const to = path.join(dir, `face-${createHash('sha256').update(bytes).digest('hex').slice(0, 12)}.woff2`);
        if (!existsSync(to)) writeFileSync(to, bytes);
        return `url('${path.relative(path.dirname(file), to).split(path.sep).join('/')}')`;
      });
      return { code: out, map: null };
    },
    // The faces block text, so start them with the stylesheet. The tiny ones (a few borrowed signs) can wait.
    transformIndexHtml: {
      order: 'post',
      handler: (_html, ctx) => Object.values(ctx.bundle ?? {})
        .filter((f) => f.type === 'asset' && f.fileName.endsWith('.woff2') && f.source.length > 8000)
        .map((f) => ({ tag: 'link', attrs: { rel: 'preload', href: `/${f.fileName}`, as: 'font', type: 'font/woff2', crossorigin: '' }, injectTo: 'head' as const })),
    },
  };
}

/** Mode "fixture" is the demo: made-up data, no server. It is built beside the real one, never over it. */
export default defineConfig(({ mode }) => {
  const api = process.env.PORCHLIGHT_API ?? 'http://127.0.0.1:8000';
  return {
    root: ROOT,
    base: '/',
    publicDir: path.join(ROOT, 'public'),
    plugins: [shell(), fontFiles(), svelte({ configFile: false, onwarn: () => { /* `npm run check` lists them */ } })],
    resolve: { alias },
    server: { port: 5174, proxy: mode === 'fixture' ? undefined : { '/api': { target: api }, '/auth': { target: api } } },
    build: {
      outDir: path.join(UI, mode === 'fixture' ? 'dist-demo' : 'dist'),
      emptyOutDir: true,
      target: 'es2022',
      chunkSizeWarningLimit: 900,
      rollupOptions: {
        output: {
          // What changes at different times is cached separately.
          manualChunks: (id) => (id.includes('/node_modules/') ? 'vendor' : id.includes('/packages/data/src/') ? 'data' : undefined),
        },
      },
    },
  };
});
