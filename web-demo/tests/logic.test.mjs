import test from 'node:test';
import assert from 'node:assert/strict';

import {
  MAX_FILE_BYTES,
  MASKED_VALUE,
  CATEGORY_LABELS,
  detectFormat,
  checkFileSize,
  identifyFormat,
  validateFileBasics,
  classifyTag,
  buildTag,
  formatTagValue,
  flattenExifrOutput,
  normalizeEntries,
  groupTagsByCategory,
  scoreTags,
  riskBand,
  verifyCleanedOutput,
  sanitizeDisplayText,
  readPngChunks,
  readWebpChunks,
  readJpegComments,
} from '../logic.mjs';

function u8(...values) {
  return new Uint8Array(values);
}

function asciiBytes(text) {
  return Uint8Array.from(text, (ch) => ch.charCodeAt(0));
}

function concatBytes(...parts) {
  const total = parts.reduce((sum, part) => sum + part.length, 0);
  const out = new Uint8Array(total);
  let offset = 0;
  for (const part of parts) {
    out.set(part, offset);
    offset += part.length;
  }
  return out;
}

function u32be(value) {
  return u8((value >>> 24) & 0xff, (value >>> 16) & 0xff, (value >>> 8) & 0xff, value & 0xff);
}

function u32le(value) {
  return u8(value & 0xff, (value >>> 8) & 0xff, (value >>> 16) & 0xff, (value >>> 24) & 0xff);
}

test('format detection uses magic bytes and rejects unsupported containers', () => {
  assert.equal(detectFormat(u8(0xff, 0xd8, 0xff, 0xe0)), 'jpeg');
  assert.equal(detectFormat(u8(0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a)), 'png');
  assert.equal(detectFormat(concatBytes(asciiBytes('RIFF'), u32le(4), asciiBytes('WEBP'))), 'webp');
  assert.equal(detectFormat(u8(0x49, 0x49, 0x2a, 0x00)), 'tiff');
  assert.equal(detectFormat(u8(0x4d, 0x4d, 0x00, 0x2a)), 'tiff');
  assert.equal(detectFormat(u8(0x42, 0x4d, 0x00, 0x00)), 'bmp');
  assert.equal(detectFormat(asciiBytes('GIF89a')), 'gif');
  assert.equal(detectFormat(asciiBytes('hello world')), 'unknown');

  const tiff = identifyFormat(u8(0x49, 0x49, 0x2a, 0x00));
  assert.equal(tiff.ok, false);
  assert.equal(tiff.code, 'unsupported');
  assert.match(tiff.message, /TIFF/);
  assert.match(tiff.message, /JPEG, PNG and WebP/);

  const bmp = identifyFormat(u8(0x42, 0x4d, 0x00, 0x00));
  assert.equal(bmp.ok, false);
  assert.equal(bmp.code, 'unsupported');
  assert.match(bmp.message, /BMP/);

  const unknown = identifyFormat(asciiBytes('not an image'));
  assert.equal(unknown.ok, false);
  assert.equal(unknown.code, 'unrecognized');

  const jpeg = identifyFormat(u8(0xff, 0xd8, 0xff, 0xe0));
  assert.deepEqual(jpeg, { ok: true, format: 'jpeg' });
});

test('file size limit is 25 MB and enforced before decoding', () => {
  assert.equal(MAX_FILE_BYTES, 25 * 1024 * 1024);
  assert.equal(checkFileSize(0).ok, false);
  assert.equal(checkFileSize(1234).ok, true);
  assert.equal(checkFileSize(MAX_FILE_BYTES).ok, true);
  const tooLarge = checkFileSize(MAX_FILE_BYTES + 1);
  assert.equal(tooLarge.ok, false);
  assert.equal(tooLarge.code, 'too_large');
  assert.match(tooLarge.message, /25 MB/);
  assert.equal(validateFileBasics(MAX_FILE_BYTES + 1, u8(0xff, 0xd8, 0xff)).code, 'too_large');
});

test('category mapping covers GPS, identity, device, timestamps, descriptive, other', () => {
  assert.deepEqual(classifyTag('GPSLatitude', 'gps'), { category: 'gps', level: 'CRITICAL', sensitive: true });
  assert.deepEqual(classifyTag('GPSLongitude', 'gps'), { category: 'gps', level: 'CRITICAL', sensitive: true });
  assert.deepEqual(classifyTag('GPSAltitude', 'gps'), { category: 'gps', level: 'HIGH', sensitive: true });
  assert.deepEqual(classifyTag('GPSLatitudeRef', 'gps'), { category: 'gps', level: 'INFORMATIONAL', sensitive: false });
  assert.deepEqual(classifyTag('City', 'iptc'), { category: 'gps', level: 'HIGH', sensitive: true });
  assert.deepEqual(classifyTag('Artist', 'ifd0'), { category: 'identity', level: 'HIGH', sensitive: true });
  assert.deepEqual(classifyTag('CreatorWorkEmail', 'xmp'), { category: 'identity', level: 'CRITICAL', sensitive: true });
  assert.deepEqual(classifyTag('SerialNumber', 'exif'), { category: 'device', level: 'HIGH', sensitive: true });
  assert.deepEqual(classifyTag('Make', 'ifd0'), { category: 'device', level: 'MEDIUM', sensitive: false });
  assert.deepEqual(classifyTag('Model', 'ifd0'), { category: 'device', level: 'MEDIUM', sensitive: false });
  assert.deepEqual(classifyTag('DateTimeOriginal', 'exif'), { category: 'timestamps', level: 'MEDIUM', sensitive: true });
  assert.deepEqual(classifyTag('GPSTimeStamp', 'gps'), { category: 'timestamps', level: 'MEDIUM', sensitive: true });
  assert.deepEqual(classifyTag('ImageDescription', 'ifd0'), { category: 'descriptive', level: 'MEDIUM', sensitive: false });
  assert.deepEqual(classifyTag('ExposureTime', 'exif'), { category: 'other', level: 'LOW', sensitive: false });
  assert.deepEqual(classifyTag('Orientation', 'ifd0'), { category: 'other', level: 'INFORMATIONAL', sensitive: false });
  assert.deepEqual(classifyTag('SomeVendorTag', 'exif'), { category: 'other', level: 'LOW', sensitive: false });

  for (const category of Object.keys(CATEGORY_LABELS)) {
    assert.ok(CATEGORY_LABELS[category].length > 0);
  }
});

test('free-text contact values escalate to critical and masking is default', () => {
  const tag = buildTag({ name: 'ImageDescription', value: 'contact alice@example.com', group: 'ifd0' });
  assert.equal(tag.category, 'identity');
  assert.equal(tag.level, 'CRITICAL');
  assert.equal(tag.sensitive, true);
  assert.equal(formatTagValue(tag, false), MASKED_VALUE);
  assert.equal(formatTagValue(tag, true), 'contact alice@example.com');

  const author = buildTag({ name: 'Artist', value: 'Alice Example', group: 'ifd0' });
  assert.equal(formatTagValue(author, false), MASKED_VALUE);
  assert.equal(formatTagValue(author, true), 'Alice Example');

  const timestamp = buildTag({ name: 'DateTimeOriginal', value: '2026:01:02 03:04:05', group: 'exif' });
  assert.equal(formatTagValue(timestamp, false), MASKED_VALUE);

  const gps = buildTag({ name: 'GPSLatitude', value: 0.0005, group: 'gps' });
  assert.equal(formatTagValue(gps, false), MASKED_VALUE);
  assert.equal(formatTagValue(gps, true), '0.0005');

  const make = buildTag({ name: 'Make', value: 'AcmeCam', group: 'ifd0' });
  assert.equal(make.sensitive, false);
  assert.equal(formatTagValue(make, false), 'AcmeCam');
});

test('flattening and normalization map EXIF, IPTC, XMP and nested contact rows', () => {
  const raw = {
    ifd0: { Make: 'AcmeCam', Artist: 'Alice Example', ImageDescription: 'Synthetic' },
    gps: {
      GPSLatitude: [0, 0, 1.8],
      GPSLongitude: [0, 0, 1.8],
      latitude: 0.0005,
      longitude: 0.0005,
      GPSLatitudeRef: 'N',
    },
    Iptc4xmpCore: {
      CreatorContactInfo: { parseType: 'Resource', CiEmailWork: 'alice@example.com', CiAdrCity: 'Example City' },
    },
    dc: { creator: 'Alice Example', description: { lang: 'x-default', value: 'Synthetic text' } },
    jfif: { JFIFVersion: 257 },
    errors: ['ignored'],
  };
  const entries = flattenExifrOutput(raw);
  const names = entries.map((entry) => entry.name);
  assert.ok(names.includes('GPSLatitude'));
  assert.ok(names.includes('GPSLongitude'));
  assert.ok(!names.includes('JFIFVersion'));
  assert.ok(names.includes('CiEmailWork'));
  assert.ok(names.includes('CiAdrCity'));

  const tags = normalizeEntries(entries);
  const byName = new Map(tags.map((tag) => [tag.name, tag]));
  assert.equal(byName.get('GPSLatitude').category, 'gps');
  assert.equal(byName.get('GPSLatitude').level, 'CRITICAL');
  assert.equal(byName.get('CiEmailWork').category, 'identity');
  assert.equal(byName.get('CiEmailWork').level, 'CRITICAL');
  assert.equal(byName.get('CiAdrCity').category, 'gps');
  assert.equal(byName.get('Make').category, 'device');
  assert.equal(byName.get('DateTimeOriginal'), undefined);

  // Duplicate rows with identical group/name/value collapse.
  const deduped = normalizeEntries([
    { name: 'Artist', value: 'Alice Example', group: 'ifd0' },
    { name: 'Artist', value: 'Alice Example', group: 'ifd0' },
  ]);
  assert.equal(deduped.length, 1);
});

test('grouping preserves category order and omits empty categories', () => {
  const tags = normalizeEntries([
    { name: 'ExposureTime', value: '1/250', group: 'exif' },
    { name: 'GPSLatitude', value: 0.0005, group: 'gps' },
    { name: 'Artist', value: 'Alice Example', group: 'ifd0' },
  ]);
  const groups = groupTagsByCategory(tags);
  assert.deepEqual(groups.map((group) => group.id), ['gps', 'identity', 'other']);
  assert.deepEqual(groups.map((group) => group.label), ['GPS / Location', 'Identity / Author', 'Other']);
});

test('masked display escapes controls, bidi characters and long values', () => {
  const tag = buildTag({ name: 'ImageDescription', value: 'hello\u202Eworld\u0007', group: 'ifd0' });
  assert.equal(formatTagValue(tag, true), 'hello<U+202E>world\\x07');
  assert.equal(sanitizeDisplayText('a\u0000b', 50), 'a\\x00b');
  assert.equal(sanitizeDisplayText('abcdef', 4), 'abc…');
});

test('simplified risk score uses weights, caps and 0-100 range', () => {
  const empty = scoreTags([]);
  assert.equal(empty.score, 0);
  assert.equal(empty.band.key, 'LOW');

  const oneCritical = scoreTags([{ level: 'CRITICAL', sensitive: true }]);
  assert.equal(oneCritical.score, 35);

  const manyCritical = scoreTags(Array.from({ length: 4 }, () => ({ level: 'CRITICAL', sensitive: true })));
  assert.equal(manyCritical.score, 70); // cap at 70
  assert.equal(manyCritical.components.find((c) => c.level === 'CRITICAL').cappedContribution, 70);

  const huge = scoreTags([
    ...Array.from({ length: 4 }, () => ({ level: 'CRITICAL', sensitive: true })),
    ...Array.from({ length: 4 }, () => ({ level: 'HIGH', sensitive: true })),
    ...Array.from({ length: 4 }, () => ({ level: 'MEDIUM', sensitive: true })),
    ...Array.from({ length: 4 }, () => ({ level: 'LOW', sensitive: false })),
  ]);
  assert.equal(huge.score, 100); // 70 + 45 + 21 + 6 -> capped 100
  assert.equal(huge.sensitiveCount, 12);

  const infoOnly = scoreTags([{ level: 'INFORMATIONAL', sensitive: false }]);
  assert.equal(infoOnly.score, 0);

  assert.equal(riskBand(0).key, 'LOW');
  assert.equal(riskBand(19).key, 'LOW');
  assert.equal(riskBand(20).key, 'MEDIUM');
  assert.equal(riskBand(44).key, 'MEDIUM');
  assert.equal(riskBand(45).key, 'HIGH');
  assert.equal(riskBand(69).key, 'HIGH');
  assert.equal(riskBand(70).key, 'CRITICAL');
  assert.equal(riskBand(100).key, 'CRITICAL');
});

test('post-clean verification is never clean on parse failure or residual tags', () => {
  const failed = verifyCleanedOutput({ parseOk: false, tags: [] });
  assert.equal(failed.state, 'unverified');
  assert.deepEqual(failed.residualTags, []);

  const clean = verifyCleanedOutput({ parseOk: true, tags: [] });
  assert.equal(clean.state, 'clean');

  const residual = verifyCleanedOutput({
    parseOk: true,
    tags: [{ name: 'Artist', value: 'Alice Example', group: 'ifd0' }],
  });
  assert.equal(residual.state, 'residual');
  assert.equal(residual.residualTags.length, 1);
  assert.equal(residual.residualTags[0].name, 'Artist');
  assert.match(residual.message, /1 metadata tag/);
});

test('container walkers read PNG chunks, WebP chunks and JPEG comments', () => {
  const pngSig = u8(0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a);
  const textData = concatBytes(asciiBytes('Author\0Alice Example'), u8(0));
  const ihdrData = u8(0, 0, 0, 10, 0, 0, 0, 20, 8, 2, 0, 0, 0);
  const png = concatBytes(
    pngSig,
    u32be(ihdrData.length), asciiBytes('IHDR'), ihdrData, u8(0, 0, 0, 0),
    u32be(textData.length), asciiBytes('tEXt'), textData, u8(0, 0, 0, 0),
    u32be(0), asciiBytes('IEND'), u8(0, 0, 0, 0)
  );
  const chunks = readPngChunks(png);
  assert.deepEqual(chunks.map((chunk) => chunk.type), ['IHDR', 'tEXt', 'IEND']);
  assert.throws(() => readPngChunks(png.subarray(0, 20)), /Truncated PNG chunk/);

  const vp8x = concatBytes(asciiBytes('VP8X'), u32le(1), u8(0x02));
  const webp = concatBytes(asciiBytes('RIFF'), u32le(4 + vp8x.length), asciiBytes('WEBP'), vp8x, u8(0));
  const webpParsed = readWebpChunks(webp);
  assert.equal(webpParsed.animated, true);
  assert.deepEqual(webpParsed.chunks.map((chunk) => chunk.type), ['VP8X']);
  assert.throws(() => readWebpChunks(webp.subarray(0, 20)), /Truncated WebP chunk/);

  const comment = asciiBytes('A synthetic comment');
  const jpeg = concatBytes(
    u8(0xff, 0xd8),
    u8(0xff, 0xfe),
    u8(((comment.length + 2) >> 8) & 0xff, (comment.length + 2) & 0xff),
    comment,
    u8(0xff, 0xd9)
  );
  assert.deepEqual(readJpegComments(jpeg), ['A synthetic comment']);
});
