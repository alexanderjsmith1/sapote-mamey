const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const zlib = require('node:zlib');

const [viewerPath, expectationPath] = process.argv.slice(2);
assert(viewerPath, 'Usage: node protein_space_offline_reader.test.cjs VIEWER.html [EXPECTED.json]');

const expected = expectationPath ? JSON.parse(fs.readFileSync(expectationPath, 'utf8')) : {
  comparisonId: 'AS-441_BGC042_bottromycin_D',
  genes: 11,
  otherContig: 2,
  exportText: ['bstK', 'PF05977.20', 'annotation_binding'],
};
const html = fs.readFileSync(viewerPath, 'utf8');
const packed = html.match(/<script id="data"[^>]*>([\s\S]*?)<\/script>/);
const reader = html.match(/<script data-offline-vendor="reference-reader">([\s\S]*?)<\/script>/);
assert(packed && reader, 'The viewer must contain embedded data and the reference reader');
const data = JSON.parse(zlib.gunzipSync(Buffer.from(packed[1], 'base64')));
const blobs = [];
const downloads = [];
const timers = [];
let requests = 0;
const context = vm.createContext({
  setTimeout(fn, ms) { timers.push(ms); fn(); },
  window: {},
  atob: value => Buffer.from(value, 'base64').toString('binary'),
  Uint8Array,
  Blob,
  Response,
  DecompressionStream,
  URL: {createObjectURL(blob) { blobs.push(blob); return 'blob:unit'; }, revokeObjectURL() {}},
  document: {
    head: {appendChild() { requests++; throw Error('External script access forbidden'); }},
    createElement: () => ({click() { downloads.push(this.download); }}),
  },
});
vm.runInContext(reader[1], context);
const api = context.window.ReferenceEvidence;
api.configure(data);

async function check() {
  assert.equal(api.safeTSVCell('=1+1'), "'=1+1");
  assert.equal(api.safeTSVCell('  +SUM(A1:A2)'), "'  +SUM(A1:A2)");
  assert.equal(api.safeTSVCell(-7), '-7');
  const comparison = await api.getComparison(expected.comparisonId);
  assert.equal(comparison.genes.length, expected.genes);
  assert.equal(comparison.genes.filter(gene => gene.location === 'Other contig').length, expected.otherContig);
  if (expected.identity !== undefined) assert.equal(comparison.identity, expected.identity);
  assert.equal(requests, 0);

  const exported = await api.exportComparisons([expected.comparisonId]);
  assert.equal(exported, expected.genes);
  assert.equal(downloads.at(-1), 'AS_filtered_reference_genes.tsv');
  const tsv = await blobs.at(-1).text();
  for (const text of expected.exportText) assert(tsv.includes(text));
  if (expected.identity !== undefined) assert(tsv.includes(expected.identity));
  assert.equal(requests, 0);
  assert(timers.includes(1000));

  const bootstrap = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].at(-1);
  assert(bootstrap, 'The viewer must contain a standalone bootstrap');
  const status = {textContent: ''};
  let appended = 0;
  await vm.runInNewContext(bootstrap[1], {
    DecompressionStream: undefined,
    document: {getElementById: () => status, body: {appendChild() { appended++; }}},
  });
  assert(status.textContent.includes('DecompressionStream'));
  assert.equal(appended, 0);
  console.log('PASS offline reference reader, TSV export and unsupported-browser message');
}

check().catch(error => { console.error(error); process.exitCode = 1; });
