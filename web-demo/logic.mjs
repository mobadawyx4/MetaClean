/*
 * MetaClean Web Demo — pure client-side logic.
 *
 * This module contains no DOM or network code so it can be unit-tested with
 * `node --test`. The web page imports the same functions at runtime.
 *
 * The risk score below is a simplified additive heuristic for the web demo.
 * It is inspired by the desktop app's transparent scoring, but it uses a
 * shallower parser and classifier and is NOT the desktop ruleset.
 */

export const MAX_FILE_BYTES = 25 * 1024 * 1024;
export const MASKED_VALUE = '[MASKED]';

export const CATEGORY_ORDER = [
  'gps',
  'identity',
  'device',
  'timestamps',
  'descriptive',
  'other',
];

export const CATEGORY_LABELS = {
  gps: 'GPS / Location',
  identity: 'Identity / Author',
  device: 'Device',
  timestamps: 'Timestamps',
  descriptive: 'Descriptive',
  other: 'Other',
};

export const LEVEL_ORDER = ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW', 'INFORMATIONAL'];
export const LEVEL_WEIGHTS = {
  CRITICAL: 35,
  HIGH: 18,
  MEDIUM: 7,
  LOW: 2,
  INFORMATIONAL: 0,
};
export const LEVEL_CAPS = {
  CRITICAL: 70,
  HIGH: 45,
  MEDIUM: 21,
  LOW: 6,
  INFORMATIONAL: 0,
};

const SUPPORTED_FORMATS = new Set(['jpeg', 'png', 'webp']);
const UNSUPPORTED_LABELS = {
  tiff: 'TIFF',
  bmp: 'BMP',
  gif: 'GIF',
  heic: 'HEIC/AVIF',
};

function startsWithBytes(bytes, signature, offset = 0) {
  if (!bytes || bytes.length < offset + signature.length) return false;
  for (let i = 0; i < signature.length; i += 1) {
    if (bytes[offset + i] !== signature[i]) return false;
  }
  return true;
}

function asciiAt(bytes, offset, length) {
  if (!bytes || bytes.length < offset + length) return '';
  let out = '';
  for (let i = 0; i < length; i += 1) {
    out += String.fromCharCode(bytes[offset + i]);
  }
  return out;
}

/** Detect the container format from magic bytes only (never from the name). */
export function detectFormat(bytes) {
  if (!(bytes instanceof Uint8Array)) return 'unknown';
  if (startsWithBytes(bytes, [0xff, 0xd8, 0xff])) return 'jpeg';
  if (startsWithBytes(bytes, [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a])) return 'png';
  if (asciiAt(bytes, 0, 4) === 'RIFF' && asciiAt(bytes, 8, 4) === 'WEBP') return 'webp';
  if (startsWithBytes(bytes, [0x49, 0x49, 0x2a, 0x00]) || startsWithBytes(bytes, [0x4d, 0x4d, 0x00, 0x2a])) {
    return 'tiff';
  }
  if (startsWithBytes(bytes, [0x42, 0x4d])) return 'bmp';
  if (asciiAt(bytes, 0, 6) === 'GIF87a' || asciiAt(bytes, 0, 6) === 'GIF89a') return 'gif';
  if (asciiAt(bytes, 4, 4) === 'ftyp') {
    const brand = asciiAt(bytes, 8, 4);
    if (['heic', 'heix', 'hevc', 'hevx', 'mif1', 'msf1', 'avif'].includes(brand)) return 'heic';
  }
  return 'unknown';
}

export function formatBytes(size) {
  if (!Number.isFinite(size) || size < 0) return '0 B';
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / (1024 * 1024)).toFixed(2)} MB`;
}

export function checkFileSize(size) {
  if (!Number.isFinite(size) || size <= 0) {
    return {
      ok: false,
      code: 'empty',
      message: 'This file is empty or unreadable. Choose a JPEG, PNG or WebP image.',
    };
  }
  if (size > MAX_FILE_BYTES) {
    return {
      ok: false,
      code: 'too_large',
      message:
        `This file is ${formatBytes(size)}. The Web Demo enforces a 25 MB size limit ` +
        'so the browser stays responsive. Use the desktop MetaClean app for larger images.',
    };
  }
  return { ok: true };
}

export function identifyFormat(bytes) {
  const format = detectFormat(bytes);
  if (SUPPORTED_FORMATS.has(format)) return { ok: true, format };
  if (UNSUPPORTED_LABELS[format]) {
    return {
      ok: false,
      code: 'unsupported',
      format,
      message:
        `Unsupported format (${UNSUPPORTED_LABELS[format]}). The Web Demo supports ` +
        'JPEG, PNG and WebP only; TIFF and BMP are available in the desktop app.',
    };
  }
  return {
    ok: false,
    code: 'unrecognized',
    format: 'unknown',
    message:
      'This file is not a recognised JPEG, PNG or WebP image. It may be an ' +
      'unsupported format or corrupt. Nothing was marked clean.',
  };
}

export function validateFileBasics(size, bytes) {
  const sizeCheck = checkFileSize(size);
  if (!sizeCheck.ok) return sizeCheck;
  return identifyFormat(bytes);
}

// ---------------------------------------------------------------------------
// Display-safe value handling
// ---------------------------------------------------------------------------

const INVISIBLE_CODEPOINTS = new Set([
  0x061c,
  0x00ad,
  0x200b,
  0x200c,
  0x200d,
  0x200e,
  0x200f,
  0x2028,
  0x2029,
  0x202a,
  0x202b,
  0x202c,
  0x202d,
  0x202e,
  0x2060,
  0x2061,
  0x2062,
  0x2063,
  0x2064,
  0x2066,
  0x2067,
  0x2068,
  0x2069,
  0xfeff,
]);

/**
 * Make untrusted metadata text safe for display as plain text:
 * controls become visible escapes, bidi/invisible format characters become
 * markers, and long values are clipped. It does not interpret HTML.
 */
export function sanitizeDisplayText(value, maxLength = 400) {
  const text = String(value ?? '');
  let out = '';
  for (const ch of text) {
    const code = ch.codePointAt(0);
    if (code === 0x0a || code === 0x0d || code === 0x09) {
      out += ' ';
    } else if (code < 0x20 || code === 0x7f) {
      out += `\\x${code.toString(16).padStart(2, '0')}`;
    } else if (code >= 0x80 && code <= 0x9f) {
      out += `\\x${code.toString(16).padStart(2, '0')}`;
    } else if (INVISIBLE_CODEPOINTS.has(code)) {
      out += `<U+${code.toString(16).toUpperCase().padStart(4, '0')}>`;
    } else {
      out += ch;
    }
  }
  if (Number.isFinite(maxLength) && maxLength > 0 && out.length > maxLength) {
    return `${out.slice(0, Math.max(0, maxLength - 1))}…`;
  }
  return out;
}

export function stringifyTagValue(value) {
  if (value === null || value === undefined) return '';
  if (typeof value === 'string') return value;
  if (typeof value === 'number' || typeof value === 'boolean' || typeof value === 'bigint') {
    return String(value);
  }
  if (value instanceof Date) {
    return Number.isNaN(value.getTime()) ? '' : value.toISOString();
  }
  if (value instanceof ArrayBuffer) return `[binary data: ${value.byteLength} bytes]`;
  if (ArrayBuffer.isView(value)) return `[binary data: ${value.byteLength} bytes]`;
  if (Array.isArray(value)) {
    return value
      .map((item) => stringifyTagValue(item))
      .filter((item) => item !== '')
      .join(', ');
  }
  if (typeof value === 'object') {
    const keys = Object.keys(value);
    // XMP language alternatives such as { lang: 'x-default', value: '...' }.
    if (keys.length <= 2 && Object.prototype.hasOwnProperty.call(value, 'value')) {
      return stringifyTagValue(value.value);
    }
    return keys
      .filter((key) => key !== 'parseType')
      .map((key) => `${key}: ${stringifyTagValue(value[key])}`)
      .join('; ');
  }
  return String(value);
}

// ---------------------------------------------------------------------------
// Tag classification / masking
// ---------------------------------------------------------------------------

const EMAIL_RE = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/;
// Phone-like runs with separators; avoids matching plain integers/serials.
const PHONE_RE = /(?<![\w.])(?:\+?\d[\d\s().-]{7,}\d)(?![\w.])/;

export function valueLooksLikeContact(value) {
  const text = stringifyTagValue(value);
  if (!text) return false;
  if (EMAIL_RE.test(text)) return true;
  const matches = text.match(new RegExp(PHONE_RE.source, 'g')) || [];
  return matches.some((candidate) => {
    const digits = candidate.replace(/\D/g, '');
    return digits.length >= 9;
  });
}

const TECHNICAL_TAGS = new Set([
  'exposuretime', 'fnumber', 'iso', 'focallength', 'flash', 'whitebalance',
  'meteringmode', 'exposureprogram', 'exposuremode', 'exposurecompensation',
  'brightnessvalue', 'maxaperturevalue', 'shutterspeedvalue', 'aperturevalue',
  'lightsource', 'scenecapturetype', 'scenetype', 'digitalzoomratio',
  'subjectdistance', 'subjectdistanceRange'.toLowerCase(), 'subjectarea',
  'subjectlocation', 'sensingmethod', 'customrendered', 'gaincontrol',
  'contrast', 'saturation', 'sharpness', 'focalplanexresolution',
  'focalplaneyresolution', 'focalplaneresolutionunit', 'lightvalue',
  'flashpixversion', 'componentsconfiguration',
]);

const INFORMATIONAL_TAGS = new Set([
  'orientation', 'colorspace', 'exifversion', 'exifbyteorder', 'resolutionunit',
  'xresolution', 'yresolution', 'jfifversion', 'ycbcrpositioning', 'compression',
  'imagewidth', 'imageheight', 'imagesize', 'bitdepth', 'colortype', 'filter',
  'interlace', 'imagesize', 'profiledescription', 'profilecopyright',
  'profilecreator', 'profileclass', 'profileversion', 'iccprofile',
  'applicationrecordversion', 'thumbnailwidth', 'thumbnailheight',
  'thumbnailoffset', 'thumbnaillength', 'encodingprocess', 'exifimagewidth',
  'exifimageheight', 'relatedimagewidth', 'relatedimageheight', 'colormodel',
  'megapixels', 'bitpersample', 'bitspersample', 'samplesperpixel',
  'photometricinterpretation', 'planarconfiguration', 'ycbcrsubsampling',
]);

function makeClassification(category, level, sensitive) {
  return { category, level, sensitive: Boolean(sensitive) };
}

/**
 * Map one tag name + parser group to a demo category, risk level, and
 * default-masking flag. This is intentionally a simplified heuristic.
 */
export function classifyTag(name, group = '') {
  const original = String(name || '');
  const n = original.toLowerCase().replace(/[\s_-]+/g, '');
  const g = String(group || '').toLowerCase();

  // GPS / textual location.
  const gpsLike =
    g === 'gps' ||
    n.startsWith('gps') ||
    /latitude|longitude|altitude|coordinates?/.test(n) ||
    /^(city|state|province|country|sublocation|location|countryprimarylocation)/.test(n) ||
    /(creatorcity|ciadrcity|locationname|sublocation)/.test(n);

  if (gpsLike) {
    if (n.endsWith('ref') || n === 'gpsversionid' || n === 'gpsstatus' || n === 'gpsmeasuremode' || n === 'gpsdop') {
      return makeClassification('gps', 'INFORMATIONAL', false);
    }
    if (n.includes('timestamp') || n.includes('datestamp') || n === 'gpstime' || n === 'gpsdate') {
      return makeClassification('timestamps', 'MEDIUM', true);
    }
    if (/latitude|longitude|position|coordinates?/.test(n)) {
      return makeClassification('gps', 'CRITICAL', true);
    }
    if (/altitude|city|state|province|country|sublocation|location/.test(n)) {
      return makeClassification('gps', 'HIGH', true);
    }
    return makeClassification('gps', 'MEDIUM', true);
  }

  // Contact details.
  if (
    /email|e-mail|phone|telephone|mobile|contact|postaladdress|streetaddress|address/.test(n) ||
    n.startsWith('ciadr') ||
    n.startsWith('ciphone') ||
    n.startsWith('ciemail')
  ) {
    return makeClassification('identity', 'CRITICAL', true);
  }

  // Serials and unique identifiers.
  if (n.includes('serial')) {
    return makeClassification('device', 'HIGH', true);
  }
  if (/uniqueid|documentid|instanceid|originaldocumentid|imageuniqueid|ownerid|identifier/.test(n)) {
    return makeClassification('identity', 'HIGH', true);
  }

  // Software is checked before the broad "creator" rule.
  if (
    ['software', 'creatortool', 'processingsoftware', 'xmptoolkit', 'creatorappid', 'historysoftwareagent'].includes(n)
  ) {
    return makeClassification('device', 'LOW', false);
  }

  // Author / owner / copyright.
  if (/(artist|author|creator|ownername|byline|owner|copyright|rights|usageterms|credit|xpauthor)/.test(n)) {
    return makeClassification('identity', 'HIGH', true);
  }

  // Device / camera identity (not serials).
  if (/(make|model|lens|firmware|hostcomputer|device|camera)/.test(n)) {
    return makeClassification('device', 'MEDIUM', false);
  }

  // Timestamps (ExposureTime is handled later as a technical value).
  if (
    /(datetime|datestamp|timestamp|createdate|modifydate|datecreated|datemodified|creationtime|originaldate|digitalcreation|offsettime|subsectime|historywhen|metadatadate)/.test(n) ||
    n === 'date' ||
    n === 'time'
  ) {
    return makeClassification('timestamps', 'MEDIUM', true);
  }

  // Descriptive / free-text fields.
  if (/(description|caption|comment|keyword|subject|title|headline|objectname|source|disclaimer|warning)/.test(n)) {
    return makeClassification('descriptive', 'MEDIUM', false);
  }

  if (TECHNICAL_TAGS.has(n)) {
    return makeClassification('other', 'LOW', false);
  }

  if (
    INFORMATIONAL_TAGS.has(n) ||
    n.startsWith('profile') ||
    n === 'thumbnailwidth' ||
    n === 'thumbnailheight'
  ) {
    return makeClassification('other', 'INFORMATIONAL', false);
  }

  return makeClassification('other', 'LOW', false);
}

export function buildTag(entry) {
  const name = String(entry?.name ?? '').trim();
  const group = String(entry?.group ?? '').trim();
  const value = entry?.value;
  const base = classifyTag(name, group);
  let { category, level, sensitive } = base;

  // Escalate free-text values that contain an email address or phone number.
  if (valueLooksLikeContact(value) && category !== 'gps' && level !== 'CRITICAL') {
    category = 'identity';
    level = 'CRITICAL';
    sensitive = true;
  }

  return {
    name,
    value,
    group,
    groupLabel: entry?.groupLabel || groupLabel(group),
    category,
    level,
    sensitive,
  };
}

export function groupLabel(group) {
  const key = String(group || '').toLowerCase();
  if (key === 'ifd0' || key === 'exif') return 'EXIF';
  if (key === 'gps') return 'GPS';
  if (key === 'iptc') return 'IPTC';
  if (key === 'dc' || key === 'xmp' || key === 'iptc4xmpcore') return 'XMP';
  if (key === 'pngtext' || key === 'png-text') return 'PNG';
  if (key === 'webp') return 'WebP';
  if (key === 'jpegcomment' || key === 'jpeg-comment') return 'JPEG';
  return group ? String(group) : 'Metadata';
}

function skipEntry(name, group, value) {
  if (!name || value === null || value === undefined) return true;
  const g = String(group || '').toLowerCase();
  if (g === 'jfif' || g === 'ihdr' || g === 'icc' || g === 'xmlns') return true;
  if (name === 'errors' || name === 'parseType') return true;
  const text = stringifyTagValue(value);
  return typeof text === 'string' && text.trim() === '';
}

/** Convert exifr/sidecar grouped output into flat {name, value, group} rows. */
export function flattenExifrOutput(output) {
  const entries = [];
  if (!output || typeof output !== 'object') return entries;

  for (const [groupKey, block] of Object.entries(output)) {
    const group = String(groupKey);
    const lowerGroup = group.toLowerCase();
    if (lowerGroup === 'errors' || lowerGroup === 'jfif' || lowerGroup === 'ihdr' || lowerGroup === 'icc' || lowerGroup === 'xmlns') {
      continue;
    }
    if (block === null || block === undefined) continue;
    if (typeof block !== 'object' || Array.isArray(block) || block instanceof Date || ArrayBuffer.isView(block)) {
      if (group === 'latitude' || group === 'longitude') {
        entries.push({
          name: group === 'latitude' ? 'GPSLatitude' : 'GPSLongitude',
          value: block,
          group: 'gps',
          groupLabel: 'GPS',
        });
      }
      continue;
    }

    const hasDerivedCoords = group === 'gps' && ('latitude' in block || 'longitude' in block);
    for (const [rawKey, rawValue] of Object.entries(block)) {
      if (rawKey === 'parseType' || rawValue === null || rawValue === undefined) continue;
      if (group === 'gps' && hasDerivedCoords && (rawKey === 'GPSLatitude' || rawKey === 'GPSLongitude')) {
        continue;
      }
      if (group === 'gps' && rawKey === 'latitude') {
        entries.push({ name: 'GPSLatitude', value: rawValue, group, groupLabel: 'GPS' });
        continue;
      }
      if (group === 'gps' && rawKey === 'longitude') {
        entries.push({ name: 'GPSLongitude', value: rawValue, group, groupLabel: 'GPS' });
        continue;
      }

      // Flatten one level of nested XMP structures (e.g. CreatorContactInfo).
      if (rawValue && typeof rawValue === 'object' && !Array.isArray(rawValue) && !(rawValue instanceof Date) && !ArrayBuffer.isView(rawValue)) {
        const nestedKeys = Object.keys(rawValue).filter((k) => k !== 'parseType');
        const isLangAlt = nestedKeys.length <= 2 && Object.prototype.hasOwnProperty.call(rawValue, 'value');
        if (!isLangAlt && nestedKeys.length > 0 && nestedKeys.every((k) => !/^\d+$/.test(k))) {
          for (const nestedKey of nestedKeys) {
            const nestedValue = rawValue[nestedKey];
            if (skipEntry(nestedKey, group, nestedValue)) continue;
            entries.push({ name: nestedKey, value: nestedValue, group, groupLabel: groupLabel(group) });
          }
          continue;
        }
      }

      let value = rawValue;
      if (rawKey === 'ExifVersion' || rawKey === 'FlashpixVersion') {
        if (value && typeof value === 'object' && Object.keys(value).every((k) => /^\d+$/.test(k))) {
          value = Object.values(value).map((code) => String.fromCharCode(Number(code))).join('');
        }
      }
      if (rawKey === 'GPSVersionID' && value && typeof value === 'object') {
        value = Object.values(value).map((part) => String(Number(part))).join('.');
      }
      if (skipEntry(rawKey, group, value)) continue;
      entries.push({ name: rawKey, value, group, groupLabel: groupLabel(group) });
    }
  }
  return entries;
}

/** Normalize raw entries into classified tag rows, de-duplicated. */
export function normalizeEntries(entries) {
  const tags = [];
  const seen = new Set();
  for (const entry of entries || []) {
    if (!entry || !entry.name) continue;
    if (skipEntry(entry.name, entry.group, entry.value)) continue;
    const tag = buildTag(entry);
    if (!tag.name) continue;
    const key = `${tag.group}|${tag.name}|${stringifyTagValue(tag.value)}`;
    if (seen.has(key)) continue;
    seen.add(key);
    tags.push(tag);
  }
  tags.sort((a, b) => {
    const rankDiff = LEVEL_ORDER.indexOf(a.level) - LEVEL_ORDER.indexOf(b.level);
    if (rankDiff !== 0) return rankDiff;
    const catDiff = CATEGORY_ORDER.indexOf(a.category) - CATEGORY_ORDER.indexOf(b.category);
    if (catDiff !== 0) return catDiff;
    return a.name.localeCompare(b.name);
  });
  return tags;
}

/** Return the value to display, honouring the default-masked view. */
export function formatTagValue(tag, showValues = false, maxLength = 400) {
  if (!tag) return '';
  if (!showValues && tag.sensitive) return MASKED_VALUE;
  return sanitizeDisplayText(stringifyTagValue(tag.value), maxLength);
}

export function groupTagsByCategory(tags) {
  const groups = [];
  for (const categoryId of CATEGORY_ORDER) {
    const categoryTags = (tags || []).filter((tag) => tag.category === categoryId);
    if (categoryTags.length === 0) continue;
    groups.push({
      id: categoryId,
      label: CATEGORY_LABELS[categoryId],
      tags: categoryTags,
    });
  }
  return groups;
}

export function riskBand(score) {
  if (score >= 70) return { key: 'CRITICAL', label: 'Critical' };
  if (score >= 45) return { key: 'HIGH', label: 'High' };
  if (score >= 20) return { key: 'MEDIUM', label: 'Moderate' };
  return { key: 'LOW', label: 'Low' };
}

/** Simplified additive heuristic: per-level weights with per-level caps. */
export function scoreTags(tags) {
  const list = tags || [];
  const components = [];
  let score = 0;
  for (const level of LEVEL_ORDER) {
    const count = list.filter((tag) => tag.level === level).length;
    const weight = LEVEL_WEIGHTS[level];
    const cap = LEVEL_CAPS[level];
    const raw = count * weight;
    const capped = Math.min(raw, cap);
    score += capped;
    components.push({
      level,
      count,
      weightPerTag: weight,
      rawContribution: raw,
      cappedContribution: capped,
    });
  }
  const finalScore = Math.min(100, Math.max(0, score));
  return {
    score: finalScore,
    band: riskBand(finalScore),
    totalTags: list.length,
    sensitiveCount: list.filter((tag) => tag.sensitive).length,
    components,
  };
}

/**
 * Honest post-clean verification. Only a successful re-parse with zero
 * residual metadata rows may be reported as clean.
 */
export function verifyCleanedOutput({ parseOk, tags }) {
  if (!parseOk) {
    return {
      state: 'unverified',
      title: 'Could not verify',
      message:
        'The cleaned copy could not be re-parsed, so its metadata state is unknown. ' +
        'It is NOT marked clean.',
      residualTags: [],
    };
  }
  const residualTags = normalizeEntries(tags || []);
  if (residualTags.length === 0) {
    return {
      state: 'clean',
      title: 'Verified clean',
      message:
        'The cleaned copy was re-parsed with the same web parser and no embedded ' +
        'metadata tags were found.',
      residualTags: [],
    };
  }
  return {
    state: 'residual',
    title: 'Residual tags found',
    message:
      `${residualTags.length} metadata tag(s) could still be read from the cleaned copy. ` +
      'Do not treat it as clean until you review them.',
    residualTags,
  };
}

// ---------------------------------------------------------------------------
// Container helpers (pure byte walking; no decompression)
// ---------------------------------------------------------------------------

function readUint32BE(bytes, offset) {
  return (
    ((bytes[offset] << 24) >>> 0) +
    (bytes[offset + 1] << 16) +
    (bytes[offset + 2] << 8) +
    bytes[offset + 3]
  ) >>> 0;
}

function readUint32LE(bytes, offset) {
  return (
    bytes[offset] +
    (bytes[offset + 1] << 8) +
    (bytes[offset + 2] << 16) +
    ((bytes[offset + 3] << 24) >>> 0)
  ) >>> 0;
}

/** Walk PNG chunks. Throws on a truncated/malformed chunk layout. */
export function readPngChunks(bytes) {
  const signature = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a];
  if (!startsWithBytes(bytes, signature)) throw new Error('Not a PNG file');
  const chunks = [];
  let offset = 8;
  while (offset + 12 <= bytes.length) {
    const length = readUint32BE(bytes, offset);
    const type = asciiAt(bytes, offset + 4, 4);
    if (!/^[\x20-\x7e]{4}$/.test(type)) throw new Error('Malformed PNG chunk type');
    const dataStart = offset + 8;
    const dataEnd = dataStart + length;
    if (dataEnd + 4 > bytes.length) throw new Error('Truncated PNG chunk');
    chunks.push({ type, data: bytes.subarray(dataStart, dataEnd) });
    offset = dataEnd + 4;
    if (type === 'IEND') break;
  }
  if (chunks.length === 0) throw new Error('PNG contains no chunks');
  return chunks;
}

/** Walk WebP RIFF chunks. Throws on a truncated/malformed layout. */
export function readWebpChunks(bytes) {
  if (asciiAt(bytes, 0, 4) !== 'RIFF' || asciiAt(bytes, 8, 4) !== 'WEBP') {
    throw new Error('Not a WebP file');
  }
  const chunks = [];
  const declaredSize = readUint32LE(bytes, 4);
  const riffEnd = Math.min(bytes.length, 8 + declaredSize);
  let offset = 12;
  let animated = false;
  while (offset + 8 <= riffEnd) {
    const type = asciiAt(bytes, offset, 4);
    const size = readUint32LE(bytes, offset + 4);
    const dataStart = offset + 8;
    const dataEnd = dataStart + size;
    if (dataEnd > bytes.length) throw new Error('Truncated WebP chunk');
    chunks.push({ type, data: bytes.subarray(dataStart, dataEnd) });
    if (type === 'ANIM' || type === 'ANMF') animated = true;
    if (type === 'VP8X' && size >= 1) {
      const flags = bytes[dataStart];
      if (flags & 0x02) animated = true;
    }
    offset = dataEnd + (size % 2);
  }
  if (chunks.length === 0) throw new Error('WebP contains no chunks');
  return { chunks, animated };
}

/** Walk JPEG markers and collect COM (0xFFFE) comment segments. */
export function readJpegComments(bytes) {
  if (!startsWithBytes(bytes, [0xff, 0xd8])) return [];
  const comments = [];
  let offset = 2;
  while (offset + 4 <= bytes.length) {
    if (bytes[offset] !== 0xff) {
      offset += 1;
      continue;
    }
    let marker = bytes[offset + 1];
    while (marker === 0xff && offset + 2 < bytes.length) {
      offset += 1;
      marker = bytes[offset + 1];
    }
    if (marker === 0xd9 || marker === 0xda) break; // EOI or SOS
    if (marker === 0x01 || (marker >= 0xd0 && marker <= 0xd7)) {
      offset += 2;
      continue;
    }
    if (offset + 4 > bytes.length) break;
    const length = (bytes[offset + 2] << 8) | bytes[offset + 3];
    if (length < 2 || offset + 2 + length > bytes.length) break;
    if (marker === 0xfe) {
      const data = bytes.subarray(offset + 4, offset + 2 + length);
      let text = '';
      try {
        text = new TextDecoder('utf-8', { fatal: false }).decode(data);
      } catch {
        text = stringifyTagValue(data);
      }
      comments.push(text.replace(/\0+$/, ''));
    }
    if (marker === 0xd8) {
      offset += 2;
    } else {
      offset += 2 + length;
    }
  }
  return comments;
}
