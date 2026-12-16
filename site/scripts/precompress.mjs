// Brotli files beside the text files of a build, for the AX42 server (SPEC §11.4).
//
//   node scripts/precompress.mjs <dir>
//
// Caddy's `precompressed br` (deploy/ax42/caddy/internacia-site.caddy) serves <file>.br to clients
// that accept Brotli, so pages go out at quality 11 rather than at the level Caddy compresses at on
// the fly: /agreements/ is 105 KB instead of 146 KB (zstd) or 165 KB (gzip). Other clients still
// get zstd or gzip from `encode`. GitHub Pages does not use such files: the deploy-ax42 job runs
// this on its own copy of the build, never on site/dist.
//
// Writes a .br file only for files of at least MIN_BYTES whose Brotli form is smaller. Pagefind's
// index files are gzip inside and are left alone.
import { availableParallelism } from 'node:os';
import { readdir, readFile, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { promisify } from 'node:util';
import { brotliCompress, constants } from 'node:zlib';

const EXTENSIONS = new Set(['.html', '.json', '.md', '.csv', '.js', '.css', '.xml', '.txt', '.svg']);
const MIN_BYTES = 1024;

const dir = process.argv[2];
if (!dir) {
  console.error('usage: node scripts/precompress.mjs <dir>');
  process.exit(2);
}
// zlib's asynchronous calls run on libuv's thread pool (4 threads unless set before first use).
const workers = availableParallelism();
process.env.UV_THREADPOOL_SIZE ??= String(workers);
const compress = promisify(brotliCompress);

const files = (await readdir(dir, { recursive: true, withFileTypes: true }))
  .filter((e) => e.isFile() && EXTENSIONS.has(e.name.slice(e.name.lastIndexOf('.'))))
  .map((e) => join(e.parentPath, e.name));

const started = Date.now();
let written = 0;
let rawBytes = 0;
let brBytes = 0;
let next = 0;
async function worker() {
  while (next < files.length) {
    const file = files[next++];
    const raw = await readFile(file);
    if (raw.length < MIN_BYTES) continue;
    const br = await compress(raw, {
      params: {
        [constants.BROTLI_PARAM_QUALITY]: constants.BROTLI_MAX_QUALITY,
        [constants.BROTLI_PARAM_MODE]: constants.BROTLI_MODE_TEXT,
        [constants.BROTLI_PARAM_SIZE_HINT]: raw.length,
      },
    });
    if (br.length >= raw.length) continue;
    await writeFile(`${file}.br`, br);
    written += 1;
    rawBytes += raw.length;
    brBytes += br.length;
  }
}
await Promise.all(Array.from({ length: workers }, worker));

const mb = (n) => `${(n / 1048576).toFixed(1)} MB`;
console.log(
  `precompress: ${written} .br files of ${files.length} text files, ${mb(rawBytes)} → ${mb(brBytes)}, ` +
    `${((Date.now() - started) / 1000).toFixed(0)} s on ${workers} threads`,
);
