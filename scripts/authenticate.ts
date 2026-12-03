// scripts/authenticate.ts
import { KiteConnect } from 'kiteconnect';
import { createClient } from 'redis';
import http from 'http';
import url from 'url';
import dotenv from 'dotenv';

dotenv.config({ path: '.env.local' });

const API_KEY = process.env.KITE_API_KEY;
const REDIS_URL = process.env.REDIS_URL;
const REDIS_PASSWORD = process.env.REDIS_PASSWORD;

if (!API_KEY) {
  console.error('❌ KITE_API_KEY not found in environment variables');
  process.exit(1);
}

async function authenticate() {
  let redisClient: any = null;
  let server: http.Server | null = null;

  redisClient = createClient({
    url: REDIS_URL as string,
    password: REDIS_PASSWORD as string
  });

  redisClient.on('error', (err: any) => console.log('Redis Client Error', err));

  await redisClient.connect();
  console.log('✅ Connected to Redis');

  const kc = new KiteConnect({
    api_key: API_KEY as string
  });

  console.log('🔗 Generating login URL...');
  const loginUrl = kc.getLoginURL();
  console.log('📋 Please visit this URL to login:');
  console.log(loginUrl);
  console.log('\n⏳ Waiting for authentication...');

  // --- FIX: wrap the server lifecycle in a Promise so the outer
  // authenticate() function doesn't resolve (and doesn't run its cleanup)
  // until the login callback has actually been received and processed.
  // Previously, `finally` ran immediately after server.listen() was
  // called (since listen() doesn't block), closing the server and
  // disconnecting Redis within milliseconds — long before a human could
  // actually complete the Zerodha login in the browser. That's why the
  // browser redirect always hit a server that was already closed.
  await new Promise<void>((resolve, reject) => {
    server = http.createServer(async (req, res) => {
      const parsedUrl = url.parse(req.url!, true);

      if (parsedUrl.pathname === '/') {
        const requestToken = parsedUrl.query.request_token as string;

        if (requestToken) {
          try {
            console.log('🔄 Received request token, generating session...');

            const session = await kc.generateSession(requestToken, process.env.KITE_API_SECRET as string);
            console.log('✅ Session generated successfully');

            const tokenData = {
              accessToken: session.access_token,
              refreshToken: session.refresh_token || '',
              loginTime: Date.now()
            };

            await redisClient.setEx('kite_token', 24 * 60 * 60, JSON.stringify(tokenData));
            console.log('✅ Token saved to Redis with 24-hour expiration');

            res.writeHead(200, { 'Content-Type': 'text/html' });
            res.end(`
              <html>
                <body>
                  <h1>Authentication Successful!</h1>
                  <p>Token saved to Redis storage.</p>
                  <p>You can close this window.</p>
                </body>
              </html>
            `);

            console.log('🎉 Authentication completed!');
            console.log('💾 Token saved to Redis');

            resolve(); // <-- only now does the outer function get to finish
          } catch (error: any) {
            console.error('❌ Failed to generate session:', error.message);
            res.writeHead(500, { 'Content-Type': 'text/html' });
            res.end('<h1>Authentication Failed</h1><p>Check terminal for details.</p>');
            reject(error);
          }
        }
      }
    });

    server.on('error', (err: any) => {
      console.error('❌ Server error:', err.message);
      reject(err);
    });

    server.listen(3001, () => {
      console.log('🌐 Authentication server running on http://localhost:3001');
    });
  });

  // Cleanup only happens here, AFTER the promise above resolves —
  // i.e. only after the token has actually been saved.
  if (server) {
    (server as http.Server).close();
  }
  if (redisClient) {
    await redisClient.quit();
  }
}

authenticate().catch((error) => {
  console.error('❌ Authentication failed:', error.message);
  process.exit(1);
});
