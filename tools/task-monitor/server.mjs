import {createServer} from 'node:http';
import {readFile} from 'node:fs/promises';
import {fileURLToPath, pathToFileURL} from 'node:url';
import {extname, resolve} from 'node:path';
import {TraceStore, validId} from './traces.mjs';

const publicRoot = fileURLToPath(new URL('./public/', import.meta.url));
const types = {'.html':'text/html; charset=utf-8','.css':'text/css; charset=utf-8','.mjs':'text/javascript; charset=utf-8',
  '.json':'application/json; charset=utf-8','.jsonl':'text/plain; charset=utf-8','.txt':'text/plain; charset=utf-8',
  '.log':'text/plain; charset=utf-8','.xml':'text/plain; charset=utf-8','.jpg':'image/jpeg','.jpeg':'image/jpeg','.png':'image/png'};

export function createMonitor({root = fileURLToPath(new URL('../../', import.meta.url)), game = 'dream-magic-house'} = {}) {
  const store = new TraceStore(root, game);
  return createServer(async (req, res) => {
    res.setHeader('Cache-Control', 'no-store');
    res.setHeader('X-Content-Type-Options', 'nosniff');
    const send = (code, value, type = 'application/json; charset=utf-8') => {
      res.writeHead(code, {'Content-Type':type});
      res.end(req.method === 'HEAD' ? undefined : (typeof value === 'object' && !Buffer.isBuffer(value) ? JSON.stringify(value) : value));
    };
    if (!['GET','HEAD'].includes(req.method)) { res.setHeader('Allow','GET, HEAD'); return send(405,{error:'仅提供只读访问'}); }
    try {
      const url = new URL(req.url, 'http://localhost');
      const path = decodeURIComponent(url.pathname);
      if (path === '/api/sessions' || /^\/api\/sessions\/[^/]+$/.test(path)) {
        const data = await store.snapshot();
        if (path === '/api/sessions') return send(200, {...data, sessions:data.sessions.map(({steps, files, state, events, ...summary}) => summary)});
        const session = data.sessions.find(s => s.id === path.split('/').at(-1));
        return session ? send(200, session) : send(404,{error:'会话不存在'});
      }
      if (path.startsWith('/trace/')) {
        const [, , sid, ...parts] = path.split('/');
        const file = await store.traceFile(sid, parts.join('/'));
        if (!file) return send(404, {error:'文件不存在'});
        // Trace HTML/SVG are data, never executable documents on the monitor origin.
        const extension = extname(file);
        const type = ['.html','.mjs','.css'].includes(extension) ? 'text/plain; charset=utf-8' : types[extension] || 'text/plain; charset=utf-8';
        if (type.startsWith('text/')) res.setHeader('Content-Security-Policy', "default-src 'none'; sandbox");
        return send(200, await readFile(file), type);
      }
      const staticFile = {'/':'index.html','/index.html':'index.html','/app.mjs':'app.mjs','/style.css':'style.css'}[path];
      if (staticFile) return send(200, await readFile(resolve(publicRoot, staticFile)), types[extname(staticFile)]);
      return send(404, {error:'页面不存在'});
    } catch (error) {
      if (error instanceof URIError || error.code === 'ENOENT') return send(404,{error:'文件不存在'});
      console.error(error);
      return send(500,{error:'读取本地轨迹失败，请查看服务终端'});
    }
  });
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  const port = Number(process.argv[2] || 4173);
  const game = process.argv[3] || 'dream-magic-house';
  if (!Number.isInteger(port) || port < 1 || port > 65535 || !validId(game)) throw new Error('用法：node tools/task-monitor/server.mjs [端口] [游戏 ID]');
  const server = createMonitor({game});
  server.on('error', error => { console.error(error.code === 'EADDRINUSE' ? `端口 ${port} 已占用，请指定其他端口。` : error.message); process.exitCode = 1; });
  server.listen(port, '0.0.0.0', () => console.log(`任务监看：监听 0.0.0.0:${port}；本机访问 http://127.0.0.1:${port}（${game}，只读，每秒同步）`));
}
