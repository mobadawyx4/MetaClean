import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

import {
  MASKED_VALUE,
  formatTagValue,
  flattenExifrOutput,
  normalizeEntries,
  scoreTags,
  groupTagsByCategory,
  verifyCleanedOutput,
} from '../logic.mjs';

const require = createRequire(import.meta.url);
const exifr = require('../vendor/exifr.full.umd.js');
const here = path.dirname(fileURLToPath(import.meta.url));
const samplePath = path.resolve(here, '..', 'samples', 'synthetic-demo.jpg');

const EXIFR_OPTIONS = {
  ifd0: true,
  exif: true,
  gps: true,
  interop: false,
  xmp: true,
  iptc: true,
  icc: false,
  jfif: false,
  makerNote: false,
  userComment: true,
  multiSegment: true,
  mergeOutput: false,
  reviveValues: false,
  translateKeys: true,
  translateValues: true,
  silentErrors: false,
};

test('bundled synthetic sample is small and carries fictional EXIF/GPS metadata', async () => {
  const raw = fs.readFileSync(samplePath);
  assert.ok(raw.length > 1000 && raw.length < 200 * 1024, 'sample should be small enough for the web page');
  const parsed = await exifr.parse(new Uint8Array(raw), EXIFR_OPTIONS);
  const tags = normalizeEntries(flattenExifrOutput(parsed));
  const byName = new Map(tags.map((tag) => [tag.name, tag]));

  assert.ok(byName.has('GPSLatitude'));
  assert.ok(byName.has('GPSLongitude'));
  assert.equal(formatTagValue(byName.get('GPSLatitude'), false), MASKED_VALUE);
  assert.equal(formatTagValue(byName.get('GPSLatitude'), true), '0.0005');
  assert.equal(byName.get('Artist').value, 'Alice Example');
  assert.equal(formatTagValue(byName.get('Artist'), false), MASKED_VALUE);
  assert.equal(byName.get('SerialNumber').value, 'SYNTHETIC-0001');
  assert.equal(byName.get('CiEmailWork').value, 'alice@example.com');
  assert.equal(byName.get('CiEmailWork').level, 'CRITICAL');
  assert.match(byName.get('DateTimeOriginal').value, /^2026:01:02/);

  const groups = groupTagsByCategory(tags).map((group) => group.id);
  assert.deepEqual(groups, ['gps', 'identity', 'device', 'timestamps', 'descriptive', 'other']);
  assert.ok(scoreTags(tags).score > 0);
});

test('sample-data.js embeds the exact same fictional sample bytes', () => {
  const js = fs.readFileSync(path.resolve(here, '..', 'samples', 'sample-data.js'), 'utf8');
  const b64Match = js.match(/base64:\s*"([A-Za-z0-9+/=]+)"/);
  assert.ok(b64Match, 'sample-data.js should contain base64 data');
  const embedded = Buffer.from(b64Match[1], 'base64');
  const raw = fs.readFileSync(samplePath);
  assert.equal(embedded.length, raw.length);
  assert.ok(embedded.equals(raw));
});

test('verification with zero re-parsed tags is clean; residual tag blocks clean state', () => {
  assert.equal(verifyCleanedOutput({ parseOk: true, tags: flattenExifrOutput({}) }).state, 'clean');
  const residual = normalizeEntries([{ name: 'Artist', value: 'Alice Example', group: 'ifd0' }]);
  assert.equal(verifyCleanedOutput({ parseOk: true, tags: residual }).state, 'residual');
  assert.equal(verifyCleanedOutput({ parseOk: false, tags: [] }).state, 'unverified');
});
