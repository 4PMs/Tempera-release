import { createRequire } from 'node:module';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const frontend = path.resolve(process.argv[2]);
const requireFrontend = createRequire(path.join(frontend, 'package.json'));
const { createServer } = await import(pathToFileURL(requireFrontend.resolve('vite')));
process.chdir(frontend);

// Preserve the browser-facing Host so the API can validate write requests.
const proxy = { target: 'http://127.0.0.1:8081', changeOrigin: false };
const server = await createServer({
  root: frontend,
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: { '/api': proxy },
  },
});
await server.listen();
server.printUrls();
