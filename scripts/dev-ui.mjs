import { readFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const frontend = path.resolve(process.argv[2]);
const extensions = fileURLToPath(new URL('../apps/console/extensions/', import.meta.url));
const requireFrontend = createRequire(path.join(frontend, 'package.json'));
const { createServer } = await import(pathToFileURL(requireFrontend.resolve('vite')));
process.chdir(frontend);

const productScreens = {
  name: 'tempera-product-screens',
  transformIndexHtml() {
    return [{ tag: 'script', attrs: { src: '/product/link.js' }, injectTo: 'body' }];
  },
  configureServer(server) {
    server.watcher.add(extensions);
    server.watcher.on('all', (event, file) => {
      if (path.resolve(file).startsWith(extensions) && ['add', 'change', 'unlink'].includes(event)) {
        server.ws.send({ type: 'full-reload' });
      }
    });
    server.middlewares.use(async (req, res, next) => {
      if (!['/product/', '/product/index.html'].includes(req.url?.split('?')[0])) return next();
      try {
        const html = await readFile(path.join(extensions, 'index.html'), 'utf8');
        res.setHeader('Content-Type', 'text/html; charset=utf-8');
        res.setHeader('Cache-Control', 'no-store');
        res.end(html.replace('</head>', '<script type="module" src="/@vite/client"></script></head>'));
      } catch (error) {
        next(error);
      }
    });
  },
};

// Preserve the browser-facing Host so the API can validate write requests.
const proxy = { target: 'http://127.0.0.1:8081', changeOrigin: false };
const server = await createServer({
  root: frontend,
  plugins: [productScreens],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: { '/api': proxy, '/product': proxy },
  },
});
await server.listen();
server.printUrls();
