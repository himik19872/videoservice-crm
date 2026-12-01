const express = require('express');
const http = require('http');
const path = require('path');

const app = express();
const PORT = process.env.PORT || 3000;
const API_HOST = process.env.API_HOST || 'localhost';
const API_PORT = process.env.API_PORT || 8000;

app.use((req, res, next) => {
  res.header('Access-Control-Allow-Origin', '*');
  res.header('Access-Control-Allow-Headers', 'Content-Type, Authorization');
  res.header('Access-Control-Allow-Methods', 'GET, POST, PUT, PATCH, DELETE, OPTIONS');
  if (req.method === 'OPTIONS') return res.sendStatus(200);
  next();
});

// === HTTP proxy (ручной, не обрезает префикс) ===
function proxyRequest(req, res) {
  const clientHost = req.headers.host || '';
  // Реальный IP клиента: nginx кладёт его в X-Forwarded-For.
  // Раньше здесь стояло req.socket.remoteAddress — это адрес самого nginx,
  // из-за чего в журнале аудита были внутренние IP.
  const remoteAddr = req.socket.remoteAddress || '';
  const incomingXff = (req.headers['x-forwarded-for'] || '').toString();
  const realClientIp = (incomingXff.split(',')[0] || '').trim() || remoteAddr;
  const forwardedFor = incomingXff
    ? (remoteAddr ? `${incomingXff}, ${remoteAddr}` : incomingXff)
    : remoteAddr;

  const options = {
    hostname: API_HOST, port: API_PORT, path: req.originalUrl,
    method: req.method,
    headers: {
      ...req.headers,
      // Прокидываем реальный адрес клиента, чтобы Django (build_absolute_uri)
      // формировал ссылки на файлы по тому хосту, с которого зашли,
      // а не по внутреннему localhost:8000.
      host: clientHost,
      'x-forwarded-host': clientHost,
      'x-forwarded-proto': req.headers['x-forwarded-proto'] || 'http',
      'x-forwarded-for': forwardedFor,
      'x-real-ip': (req.headers['x-real-ip'] || realClientIp),
    },
    timeout: 300000,
  };

  let responded = false;
  const respond = (code, body) => {
    if (responded) return;
    responded = true;
    res.status(code).json(body);
  };

  const proxyReq = http.request(options, (proxyRes) => {
    if (responded) return;
    responded = true;
    res.writeHead(proxyRes.statusCode, proxyRes.headers);
    proxyRes.pipe(res);
  });

  proxyReq.on('error', (e) => {
    console.error('Proxy error:', e.message);
    respond(502, { error: 'Backend unavailable: ' + e.message });
  });

  proxyReq.on('timeout', () => {
    proxyReq.destroy();
    respond(504, { error: 'Backend timeout' });
  });

  if (req.method !== 'GET' && req.method !== 'HEAD') {
    req.pipe(proxyReq);
  } else {
    proxyReq.end();
  }
}

app.use('/api', proxyRequest);
app.use('/admin', proxyRequest);
app.use('/ws', proxyRequest);
app.use('/media', proxyRequest);

// Статика фронтенда
const buildPath = path.join(__dirname, '..', 'frontend', 'build');
app.use(express.static(buildPath, {
  setHeaders: (res) => {
    res.set('Cache-Control', 'no-store, no-cache, must-revalidate');
    res.set('Pragma', 'no-cache');
    res.set('Expires', '0');
  }
}));
app.get('*', (req, res) => res.sendFile(path.join(buildPath, 'index.html')));

const server = http.createServer(app);

// === WebSocket proxy (Daphne) ===
server.on('upgrade', (req, socket, head) => {
  if (!req.url) { socket.destroy(); return; }
  console.log('[WS] Upgrade:', req.url);

  const proxySocket = http.request({
    hostname: API_HOST,
    port: API_PORT,
    path: req.url,
    method: 'GET',
    headers: { ...req.headers },
  });

  proxySocket.on('upgrade', (proxyRes, proxySocketOut, proxyHead) => {
    socket.write(
      'HTTP/1.1 101 Switching Protocols\r\n' +
      Object.entries(proxyRes.headers).map(([k, v]) => `${k}: ${v}`).join('\r\n') +
      '\r\n\r\n'
    );
    proxySocketOut.pipe(socket);
    socket.pipe(proxySocketOut);
  });

  proxySocket.on('error', (e) => {
    console.error('[WS] Proxy error:', e.message);
    socket.destroy();
  });

  proxySocket.end();
});

server.listen(PORT, '0.0.0.0', () => console.log(`CRM on 0.0.0.0:${PORT}`));
