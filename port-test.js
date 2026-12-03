// port-test.js — minimal isolated test, unrelated to Kite/Redis
const http = require('http');

const server = http.createServer((req, res) => {
  console.log('✅ GOT A REQUEST:', req.url);
  res.writeHead(200, { 'Content-Type': 'text/plain' });
  res.end('It works! You can close this tab.');
});

server.on('error', (err) => {
  console.error('❌ SERVER ERROR:', err.message);
  console.error('Full error:', err);
});

server.listen(3001, '0.0.0.0', () => {
  console.log('🌐 Test server is listening on http://localhost:3001');
  console.log('Now open http://localhost:3001 in your browser.');
});
