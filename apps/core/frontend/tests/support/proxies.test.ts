/**
 * What the dev server passes on to where the apps are (vite-proxy-extensions.ts), by a Vite server of the test's own with
 * the page's own list of the apps: their pages' web sockets, by which a change of an app's code shows and an editor works,
 * as well as their requests. What has the apps here answers each with the address that it was asked for.
 */

import { createHash } from 'node:crypto';
import { once } from 'node:events';
import { createServer, type Server } from 'node:http';
import type { AddressInfo } from 'node:net';
import { createServer as createVite } from 'vite';
import { afterEach, expect, test, vi, type TestContext } from 'vitest';
import { loadAppProxies } from '../../vite-proxy-extensions';

/** The protocol of a Vite server's own web socket, which the page's own server has for its own page too. */
const VITES = 'vite-hmr';

afterEach(() => vi.unstubAllEnvs());

const portOf = (server: Server) => (server.address() as AddressInfo).port;

/** Where the apps are: each answer and each web socket's first message is the address asked for. */
async function apps({ onTestFinished }: TestContext): Promise<string> {
  const server = createServer((request, response) => void response.end(request.url));
  server.on('upgrade', ({ url = '', headers }, socket) => {
    const accept = createHash('sha1').update(`${headers['sec-websocket-key']}258EAFA5-E914-47DA-95CA-C5AB0DC85B11`).digest('base64');
    socket.write(`HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: ${accept}\r\n`);
    socket.write(`Sec-WebSocket-Protocol: ${headers['sec-websocket-protocol']}\r\n\r\n`);
    // A frame with a text of less than 126 bytes.
    socket.write(Buffer.concat([Buffer.from([0x81, url.length]), Buffer.from(url)]));
    socket.on('error', () => socket.destroy());
  });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  onTestFinished(() => {
    server.closeAllConnections();
    server.close();
  });
  return `http://127.0.0.1:${portOf(server)}`;
}

/** The dev server, and where it is. */
async function devServer({ onTestFinished }: TestContext): Promise<string> {
  const vite = await createVite({
    configFile: false,
    logLevel: 'silent',
    optimizeDeps: { noDiscovery: true },
    server: { host: '127.0.0.1', port: 0, watch: null, proxy: loadAppProxies() },
  });
  onTestFinished(() => vite.close());
  await vite.listen();
  return `127.0.0.1:${portOf(vite.httpServer as Server)}`;
}

/** The first message of a web socket at `address`; an error where the server has none there. */
function firstMessage(address: string): Promise<unknown> {
  const socket = new WebSocket(address, VITES);
  return new Promise((resolve, reject) => {
    socket.addEventListener('message', ({ data }) => {
      resolve(data);
      socket.close();
    });
    socket.addEventListener('error', () => reject(new Error(`No web socket at ${address}`)));
  });
}

test('An app’s page and an editor have their web sockets from where the apps are, and every request of an app’s goes there', async (context) => {
  vi.stubEnv('VITE_TEST_MODE', undefined);
  vi.stubEnv('APPS_URL', await apps(context));
  const host = await devServer(context);

  expect(await firstMessage(`ws://${host}/ui/projects/?token=7`)).toBe('/ui/projects/?token=7');
  expect(await firstMessage(`ws://${host}/code/meadow/socket`)).toBe('/code/meadow/socket');
  // The page's own server keeps its own, by which a change of the page's shows.
  expect(await firstMessage(`ws://${host}/`)).toBe('{"type":"connected"}');
  for (const address of ['/ui/projects/src/main.tsx', '/code/meadow/', '/api/projects/ui/projects']) {
    expect(await (await fetch(`http://${host}${address}`)).text()).toBe(address);
  }
});
