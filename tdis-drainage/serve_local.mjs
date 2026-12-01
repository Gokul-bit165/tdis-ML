#!/usr/bin/env node
// Serve a folder made by prepare_drainage.py on http://localhost:8003 (with CORS), so `npm run dev` can show the
// Drainage Monitoring tab without Azure. Local development only.
//   node serve_local.mjs <folder> [port]
import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';
import { extname, resolve, sep } from 'node:path';

const [folder, port = '8003'] = process.argv.slice(2);
if (!folder) {
  console.error('usage: node serve_local.mjs <folder made by prepare_drainage.py> [port]');
  process.exit(1);
}
const root = resolve(folder);
const TYPES = { '.json': 'application/json', '.geojson': 'application/geo+json', '.jpg': 'image/jpeg' };

createServer(async (req, res) => {
  res.setHeader('Access-Control-Allow-Origin', '*');
  const rel = decodeURIComponent(new URL(req.url, 'http://x').pathname).replace(/^\/+/, '');
  const file = resolve(root, rel);
  // Only files inside the folder (photos/ and evidence/ subfolders included).
  if (!file.startsWith(root + sep)) {
    res.writeHead(400).end('bad path');
    return;
  }
  try {
    const body = await readFile(file);
    res.writeHead(200, { 'Content-Type': TYPES[extname(file).toLowerCase()] ?? 'application/octet-stream' });
    res.end(body);
  } catch {
    res.writeHead(404).end('not found');
  }
}).listen(Number(port), '127.0.0.1', () => console.log(`serving ${root} on http://localhost:${port}`));
