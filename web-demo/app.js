import {
  checkFileSize,
  identifyFormat,
  validateFileBasics,
  flattenExifrOutput,
  normalizeEntries,
  formatTagValue,
  groupTagsByCategory,
  scoreTags,
  verifyCleanedOutput,
  formatBytes,
  readPngChunks,
  readWebpChunks,
  readJpegComments,
  detectFormat,
} from './logic.mjs';

const $ = (id) => document.getElementById(id);

const dom = {
  dropzone: $('dropzone'),
  fileInput: $('file-input'),
  sampleButton: $('sample-button'),
  errorBanner: $('error-banner'),
  errorMessage: $('error-message'),
  statusLine: $('status-line'),
  fileCard: $('file-card'),
  previewImage: $('preview-image'),
  fileFacts: $('file-facts'),
  clearButton: $('clear-button'),
  resultsCard: $('results-card'),
  showValues: $('show-values'),
  maskStatus: $('mask-status'),
  emptyScan: $('empty-scan'),
  scanContent: $('scan-content'),
  scoreNumber: $('score-number'),
  scoreBand: $('score-band'),
  scoreSummary: $('score-summary'),
  scoreComponents: $('score-components'),
  categories: $('categories'),
  cleanButton: $('clean-button'),
  verificationCard: $('verification-card'),
  verificationBadge: $('verification-badge'),
  verificationBody: $('verification-body'),
};

const state = {
  scanToken: 0,
  file: null,
  bytes: null,
  format: null,
  tags: [],
  containerInfo: { animated: false },
  previewUrl: null,
  image: null,
  showValues: false,
  scanReady: false,
  cleaning: false,
  cleaned: null,
};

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

const FORMAT_LABELS = {
  jpeg: 'JPEG',
  png: 'PNG',
  webp: 'WebP',
};

const LEVEL_LABELS = {
  CRITICAL: 'Critical',
  HIGH: 'High',
  MEDIUM: 'Medium',
  LOW: 'Low',
  INFORMATIONAL: 'Info',
};

function setStatus(message) {
  dom.statusLine.textContent = message || '';
}

function showError(message) {
  dom.errorMessage.textContent = message;
  dom.errorBanner.hidden = false;
}

function clearError() {
  dom.errorMessage.textContent = '';
  dom.errorBanner.hidden = true;
}

function textElem(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function addFact(list, label, value) {
  const dt = document.createElement('dt');
  dt.textContent = label;
  const dd = document.createElement('dd');
  dd.textContent = value;
  list.append(dt, dd);
}

function decodeText(bytes, encoding = 'utf-8') {
  return new TextDecoder(encoding, { fatal: false }).decode(bytes);
}

function stripExifPrefix(bytes) {
  if (
    bytes.length >= 6 &&
    bytes[0] === 0x45 &&
    bytes[1] === 0x78 &&
    bytes[2] === 0x69 &&
    bytes[3] === 0x66 &&
    bytes[4] === 0x00 &&
    bytes[5] === 0x00
  ) {
    return bytes.subarray(6);
  }
  return bytes;
}

async function inflateZlib(bytes) {
  if (typeof DecompressionStream !== 'function') {
    throw new Error('Decompression is not supported in this browser');
  }
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('deflate'));
  const buffer = await new Response(stream).arrayBuffer();
  return new Uint8Array(buffer);
}

function findNull(bytes, start) {
  for (let i = start; i < bytes.length; i += 1) {
    if (bytes[i] === 0) return i;
  }
  return -1;
}

async function addPngTextTags(chunks, entries) {
  const exifr = globalThis.exifr;
  for (const chunk of chunks) {
    if (chunk.type === 'tEXt') {
      const zero = findNull(chunk.data, 0);
      if (zero <= 0) continue;
      const keyword = decodeText(chunk.data.subarray(0, zero), 'latin1').trim();
      const text = decodeText(chunk.data.subarray(zero + 1), 'latin1');
      if (keyword && text.trim() !== '') {
        entries.push({ name: keyword, value: text, group: 'png-text', groupLabel: 'PNG' });
      }
    } else if (chunk.type === 'zTXt') {
      const zero = findNull(chunk.data, 0);
      if (zero <= 0 || zero + 2 >= chunk.data.length) continue;
      const keyword = decodeText(chunk.data.subarray(0, zero), 'latin1').trim();
      if (!keyword) continue;
      let text;
      try {
        const inflated = await inflateZlib(chunk.data.subarray(zero + 2));
        text = decodeText(inflated, 'latin1');
      } catch {
        text = '[compressed PNG text could not be decoded]';
      }
      entries.push({ name: keyword, value: text, group: 'png-text', groupLabel: 'PNG' });
    } else if (chunk.type === 'iTXt') {
      const zero = findNull(chunk.data, 0);
      if (zero <= 0 || zero + 2 >= chunk.data.length) continue;
      const keyword = decodeText(chunk.data.subarray(0, zero), 'latin1').trim();
      if (!keyword) continue;
      const compressionFlag = chunk.data[zero + 1];
      let cursor = zero + 3;
      const langEnd = findNull(chunk.data, cursor);
      if (langEnd === -1) continue;
      cursor = langEnd + 1;
      const translatedEnd = findNull(chunk.data, cursor);
      if (translatedEnd === -1) continue;
      const textBytes = chunk.data.subarray(translatedEnd + 1);
      let text;
      if (compressionFlag === 1) {
        try {
          const inflated = await inflateZlib(textBytes);
          text = decodeText(inflated, 'utf-8');
        } catch {
          text = '[compressed PNG text could not be decoded]';
        }
      } else {
        text = decodeText(textBytes, 'utf-8');
      }
      if (text.trim() === '') continue;
      if (keyword.toLowerCase().includes('xml') && exifr && typeof exifr.sidecar === 'function') {
        try {
          const sidecar = await exifr.sidecar(textBytes, {}, 'xmp');
          const parsedEntries = flattenExifrOutput(sidecar);
          if (parsedEntries.length > 0) {
            entries.push(...parsedEntries);
            continue;
          }
        } catch {
          // Fall through to a generic tag row so the packet is still reported.
        }
      }
      entries.push({ name: keyword, value: text, group: 'png-text', groupLabel: 'PNG' });
    }
  }
}

async function parseMetadata(bytes, format) {
  const exifr = globalThis.exifr;
  if (!exifr || typeof exifr.parse !== 'function') {
    throw new Error('The bundled metadata parser did not load.');
  }
  const entries = [];
  const containerInfo = { animated: false };

  if (format === 'jpeg') {
    const parsed = await exifr.parse(bytes, EXIFR_OPTIONS);
    entries.push(...flattenExifrOutput(parsed || {}));
    for (const comment of readJpegComments(bytes)) {
      if (comment.trim() !== '') {
        entries.push({ name: 'JPEGComment', value: comment, group: 'jpeg-comment', groupLabel: 'JPEG' });
      }
    }
  } else if (format === 'png') {
    const chunks = readPngChunks(bytes);
    const parsed = await exifr.parse(bytes, EXIFR_OPTIONS);
    entries.push(...flattenExifrOutput(parsed || {}));
    for (const chunk of chunks) {
      if (chunk.type === 'eXIf' && chunk.data.length > 0) {
        const exifParsed = await exifr.parse(chunk.data, EXIFR_OPTIONS);
        entries.push(...flattenExifrOutput(exifParsed || {}));
      }
    }
    await addPngTextTags(chunks, entries);
  } else if (format === 'webp') {
    const { chunks, animated } = readWebpChunks(bytes);
    containerInfo.animated = animated;
    for (const chunk of chunks) {
      if (chunk.type === 'EXIF' && chunk.data.length > 0) {
        const payload = stripExifPrefix(chunk.data);
        if (payload.length > 0) {
          const exifParsed = await exifr.parse(payload, EXIFR_OPTIONS);
          entries.push(...flattenExifrOutput(exifParsed || {}));
        }
      } else if (chunk.type === 'XMP ' && chunk.data.length > 0) {
        try {
          const sidecar = await exifr.sidecar(chunk.data, {}, 'xmp');
          const xmpEntries = flattenExifrOutput(sidecar);
          if (xmpEntries.length > 0) {
            entries.push(...xmpEntries);
          } else {
            entries.push({ name: 'XMPPacket', value: decodeText(chunk.data, 'utf-8'), group: 'webp', groupLabel: 'WebP' });
          }
        } catch {
          entries.push({ name: 'XMPPacket', value: decodeText(chunk.data, 'utf-8'), group: 'webp', groupLabel: 'WebP' });
        }
      }
    }
  } else {
    throw new Error('Unsupported format');
  }

  return { tags: normalizeEntries(entries), containerInfo };
}

function loadImage(file) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      if (!img.naturalWidth || !img.naturalHeight) {
        URL.revokeObjectURL(url);
        reject(new Error('Image has no dimensions'));
        return;
      }
      resolve({ img, url });
    };
    img.onerror = () => {
      URL.revokeObjectURL(url);
      reject(new Error('Browser could not decode image'));
    };
    img.src = url;
  });
}

function decodeBlobDims(blob) {
  if (typeof createImageBitmap === 'function') {
    return createImageBitmap(blob).then((bitmap) => {
      const dims = { width: bitmap.width, height: bitmap.height };
      if (typeof bitmap.close === 'function') bitmap.close();
      return dims;
    });
  }
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(blob);
    const img = new Image();
    img.onload = () => {
      const dims = { width: img.naturalWidth, height: img.naturalHeight };
      URL.revokeObjectURL(url);
      resolve(dims);
    };
    img.onerror = () => {
      URL.revokeObjectURL(url);
      reject(new Error('Could not decode encoded image'));
    };
    img.src = url;
  });
}

function resetWorkspace() {
  state.scanToken += 1;
  if (state.previewUrl) {
    URL.revokeObjectURL(state.previewUrl);
    state.previewUrl = null;
  }
  state.file = null;
  state.bytes = null;
  state.format = null;
  state.tags = [];
  state.containerInfo = { animated: false };
  state.image = null;
  state.showValues = false;
  state.scanReady = false;
  state.cleaning = false;
  state.cleaned = null;

  dom.fileInput.value = '';
  dom.showValues.checked = false;
  dom.previewImage.removeAttribute('src');
  dom.previewImage.alt = 'Preview of the selected image';
  dom.fileFacts.replaceChildren();
  dom.categories.replaceChildren();
  dom.scoreComponents.replaceChildren();
  dom.verificationBody.replaceChildren();
  dom.verificationBadge.className = 'badge level-NEUTRAL';
  dom.verificationBadge.textContent = 'Unverified';
  dom.fileCard.hidden = true;
  dom.resultsCard.hidden = true;
  dom.verificationCard.hidden = true;
  dom.emptyScan.hidden = true;
  dom.cleanButton.disabled = true;
  dom.cleanButton.textContent = 'Download cleaned copy';
  dom.maskStatus.classList.remove('showing');
  dom.maskStatus.textContent = 'Sensitive values are masked as [MASKED] by default.';
  clearError();
  setStatus('');
  return state.scanToken;
}

function renderFileOverview() {
  dom.previewImage.src = state.previewUrl;
  dom.previewImage.alt = 'Preview of the selected image';
  dom.fileFacts.replaceChildren();
  addFact(dom.fileFacts, 'Filename', state.file.name);
  addFact(dom.fileFacts, 'Size', `${formatBytes(state.file.size)} (${state.file.size.toLocaleString()} bytes)`);
  addFact(dom.fileFacts, 'Detected format', `${FORMAT_LABELS[state.format]} (from file bytes)`);
  addFact(dom.fileFacts, 'Dimensions', `${state.image.naturalWidth} × ${state.image.naturalHeight} px`);
  addFact(dom.fileFacts, 'Processing', 'Local browser only — not uploaded');
  if (state.containerInfo.animated) {
    addFact(dom.fileFacts, 'Animation', 'Animated WebP detected — cleaning keeps only the first frame');
  }
  dom.fileCard.hidden = false;
}

function renderResults() {
  if (!state.scanReady) return;
  const score = scoreTags(state.tags);
  dom.scoreNumber.textContent = String(score.score);
  const bandText = score.band.key === 'CRITICAL' ? 'Critical exposure' : `${score.band.label} risk`;
  dom.scoreBand.className = `badge level-${score.band.key}`;
  dom.scoreBand.textContent = bandText;
  dom.scoreSummary.textContent =
    `${score.totalTags} metadata tag(s) detected, ${score.sensitiveCount} masked by default. ` +
    'Simplified additive heuristic capped at 100.';

  dom.scoreComponents.replaceChildren();
  for (const component of score.components) {
    const item = document.createElement('li');
    const levelLabel = LEVEL_LABELS[component.level] || component.level;
    item.textContent =
      `${levelLabel}: ${component.count} tag(s) × ${component.weightPerTag} = ` +
      `${component.rawContribution} (counted ${component.cappedContribution})`;
    dom.scoreComponents.append(item);
  }

  dom.emptyScan.hidden = state.tags.length !== 0;
  dom.categories.replaceChildren();
  const groups = groupTagsByCategory(state.tags);
  for (const group of groups) {
    const section = document.createElement('section');
    section.className = 'category';
    section.setAttribute('aria-label', `${group.label} metadata`);

    const head = document.createElement('div');
    head.className = 'category-head';
    const title = document.createElement('h3');
    title.textContent = group.label;
    const count = document.createElement('span');
    count.className = 'category-count';
    count.textContent = `${group.tags.length} tag(s)`;
    head.append(title, count);

    const list = document.createElement('ul');
    list.className = 'tag-list';
    for (const tag of group.tags) {
      const row = document.createElement('li');
      row.className = 'tag-row';

      const ident = document.createElement('span');
      ident.className = 'tag-ident';
      const name = document.createElement('span');
      name.className = 'tag-name';
      name.textContent = tag.name;
      const groupBadge = document.createElement('span');
      groupBadge.className = 'tag-group';
      groupBadge.textContent = tag.groupLabel;
      ident.append(name, groupBadge);

      const badge = document.createElement('span');
      badge.className = `badge level-${tag.level}`;
      badge.textContent = LEVEL_LABELS[tag.level] || tag.level;
      badge.setAttribute('aria-label', `Risk level: ${LEVEL_LABELS[tag.level] || tag.level}`);

      const value = document.createElement('p');
      value.className = 'tag-value';
      const isMasked = !state.showValues && tag.sensitive;
      if (isMasked) value.classList.add('masked');
      value.textContent = formatTagValue(tag, state.showValues);

      row.append(ident, badge, value);
      list.append(row);
    }
    section.append(head, list);
    dom.categories.append(section);
  }

  if (state.showValues) {
    dom.maskStatus.classList.add('showing');
    dom.maskStatus.textContent = 'Showing raw sensitive values. Hide them again before screen sharing.';
  } else {
    dom.maskStatus.classList.remove('showing');
    dom.maskStatus.textContent = 'Sensitive values are masked as [MASKED] by default.';
  }

  dom.resultsCard.hidden = false;
  dom.cleanButton.disabled = !!state.cleaning || !state.scanReady;
}

function renderVerification(result) {
  const verification = result.verification;
  dom.verificationBody.replaceChildren();

  if (verification.state === 'clean') {
    dom.verificationBadge.className = 'badge level-CLEAN';
    dom.verificationBadge.textContent = 'Verified clean';
  } else if (verification.state === 'residual') {
    dom.verificationBadge.className = 'badge level-MEDIUM';
    dom.verificationBadge.textContent = 'Residual tags';
  } else {
    dom.verificationBadge.className = 'badge level-HIGH';
    dom.verificationBadge.textContent = 'Could not verify';
  }

  const banner = document.createElement('div');
  banner.className = `verify-banner ${verification.state}`;
  banner.append(
    textElem('p', 'verify-title', verification.title),
    textElem('p', 'verify-message', verification.message)
  );
  dom.verificationBody.append(banner);

  if (result.blob) {
    const facts = document.createElement('dl');
    facts.className = 'verify-facts';
    addFact(facts, 'Output file', result.filename);
    addFact(facts, 'Output size', `${formatBytes(result.blob.size)} (${result.blob.size.toLocaleString()} bytes)`);
    addFact(facts, 'Encoding', result.encodingLabel);
    if (result.outputDims) {
      const same =
        state.image &&
        result.outputDims.width === state.image.naturalWidth &&
        result.outputDims.height === state.image.naturalHeight;
      addFact(
        facts,
        'Output dimensions',
        `${result.outputDims.width} × ${result.outputDims.height} px (${same ? 'matches original' : 'differs from original'})`
      );
    }
    addFact(facts, 'Re-parse result', verification.state === 'clean' ? 'No metadata tags found' : verification.state === 'residual' ? `${verification.residualTags.length} residual tag(s)` : 'Parser could not verify');
    addFact(facts, 'Original file', 'Not modified');
    dom.verificationBody.append(facts);
  }

  if (verification.residualTags && verification.residualTags.length > 0) {
    dom.verificationBody.append(textElem('p', 'residual-title', 'Residual tags (masked by default)'));
    const list = document.createElement('ul');
    list.className = 'residual-list';
    for (const tag of verification.residualTags) {
      const item = document.createElement('li');
      const name = document.createElement('strong');
      name.textContent = tag.name;
      const group = document.createElement('span');
      group.className = 'tag-group';
      group.textContent = tag.groupLabel;
      const value = document.createElement('span');
      value.className = 'tag-value';
      const masked = !state.showValues && tag.sensitive;
      if (masked) value.classList.add('masked');
      value.textContent = formatTagValue(tag, state.showValues, 200);
      item.append(name, group, value);
      list.append(item);
    }
    dom.verificationBody.append(list);
  }

  const actions = document.createElement('div');
  actions.className = 'verify-actions';
  if (result.blob) {
    const downloadButton = document.createElement('button');
    downloadButton.type = 'button';
    downloadButton.className = 'btn btn-secondary';
    downloadButton.textContent =
      verification.state === 'clean'
        ? 'Download again'
        : verification.state === 'residual'
          ? 'Download anyway (residual tags)'
          : 'Download anyway (unverified)';
    downloadButton.addEventListener('click', () => {
      triggerDownload(result.blob, result.filename);
      setStatus('Download started for the cleaned copy.');
    });
    actions.append(downloadButton);
  }
  if (verification.state === 'clean') {
    actions.append(textElem('p', 'small-note', 'The cleaned copy was verified clean and the download started.'));
  } else if (verification.state === 'residual') {
    actions.append(textElem('p', 'small-note', 'Do not share this file as “clean” until the residual tags are addressed.'));
  } else {
    actions.append(textElem('p', 'small-note', 'The cleaned copy is NOT marked clean. Review it or use the desktop app.'));
  }
  dom.verificationBody.append(actions);
  dom.verificationCard.hidden = false;
}

function triggerDownload(blob, filename) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.rel = 'noopener';
  link.hidden = true;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 10000);
}

function cleanedFilename(originalName, extension) {
  let base = String(originalName || 'image').replace(/\.[^.]+$/, '');
  base = base.replace(/[\\/:*?"<>|]+/g, '_').trim() || 'image';
  if (base.length > 80) base = base.slice(0, 80);
  return `${base}_clean.${extension}`;
}

function encodeWithCanvas(image, format) {
  const width = image.naturalWidth;
  const height = image.naturalHeight;
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext('2d', { alpha: format !== 'jpeg' });
  if (!ctx) throw new Error('Canvas is not available in this browser.');

  if (format === 'jpeg') {
    ctx.fillStyle = '#ffffff';
    ctx.fillRect(0, 0, width, height);
  }
  ctx.drawImage(image, 0, 0, width, height);

  const expectedMime =
    format === 'jpeg' ? 'image/jpeg' : format === 'png' ? 'image/png' : 'image/webp';
  const quality = format === 'jpeg' || format === 'webp' ? 0.92 : undefined;

  return new Promise((resolve, reject) => {
    canvas.toBlob(
      (blob) => {
        canvas.width = 0;
        canvas.height = 0;
        if (!blob || blob.size === 0) {
          reject(new Error('The browser could not encode a cleaned copy. The image may be too large for canvas memory.'));
          return;
        }
        if (blob.type !== expectedMime) {
          reject(
            new Error(
              `This browser cannot encode ${FORMAT_LABELS[format]} files (it returned ${blob.type || 'an unknown type'}). ` +
                'No cleaned copy was produced.'
            )
          );
          return;
        }
        resolve({ blob, expectedMime, quality });
      },
      expectedMime,
      quality
    );
  });
}

function encodingLabel(format) {
  if (format === 'jpeg') return 'Canvas re-encode · JPEG quality 0.92';
  if (format === 'png') return 'Canvas re-encode · PNG lossless';
  return 'Canvas re-encode · WebP quality 0.92';
}

function extensionForFormat(format) {
  if (format === 'jpeg') return 'jpg';
  if (format === 'png') return 'png';
  return 'webp';
}

async function cleanAndVerify() {
  if (!state.scanReady || state.cleaning || !state.image || !state.file) return;
  const token = state.scanToken;
  state.cleaning = true;
  state.cleaned = null;
  dom.cleanButton.disabled = true;
  dom.cleanButton.textContent = 'Cleaning locally…';
  dom.verificationCard.hidden = true;
  setStatus('Re-encoding the image and re-parsing the cleaned copy locally…');

  try {
    const { blob } = await encodeWithCanvas(state.image, state.format);
    if (token !== state.scanToken) return;

    const bytes = new Uint8Array(await blob.arrayBuffer());
    if (token !== state.scanToken) return;
    const actualFormat = detectFormat(bytes);

    let outputDims = null;
    try {
      outputDims = await decodeBlobDims(blob);
    } catch {
      outputDims = null;
    }
    if (token !== state.scanToken) return;

    let parseOk = false;
    let residualTags = [];
    if (actualFormat === 'jpeg' || actualFormat === 'png' || actualFormat === 'webp') {
      try {
        const parsed = await parseMetadata(bytes, actualFormat);
        parseOk = true;
        residualTags = parsed.tags;
      } catch {
        parseOk = false;
      }
    }
    if (token !== state.scanToken) return;

    let verification = verifyCleanedOutput({ parseOk, tags: residualTags });
    if (
      verification.state === 'clean' &&
      (!outputDims ||
        outputDims.width !== state.image.naturalWidth ||
        outputDims.height !== state.image.naturalHeight)
    ) {
      verification = {
        state: 'unverified',
        title: 'Could not verify',
        message:
          'The cleaned copy re-parsed without metadata, but its decoded dimensions could not be confirmed to match the original. It is NOT marked clean.',
        residualTags: [],
      };
    }

    const result = {
      blob,
      bytes,
      actualFormat,
      outputDims,
      filename: cleanedFilename(state.file.name, extensionForFormat(actualFormat)),
      encodingLabel: encodingLabel(actualFormat),
      verification,
    };
    state.cleaned = result;
    renderVerification(result);

    if (verification.state === 'clean') {
      triggerDownload(blob, result.filename);
      setStatus('Cleaned copy verified clean — download started.');
    } else if (verification.state === 'residual') {
      setStatus('Cleaned copy was generated, but residual tags were found. Review the verification before downloading.');
    } else {
      setStatus('Cleaned copy was generated, but it could not be verified. It is not marked clean.');
    }
  } catch (err) {
    if (token !== state.scanToken) return;
    const message =
      err && err.message
        ? err.message
        : 'The browser could not encode a cleaned copy.';
    const result = {
      blob: null,
      verification: {
        state: 'unverified',
        title: 'Could not verify',
        message: `${message} No cleaned copy was marked clean.`,
        residualTags: [],
      },
    };
    renderVerification(result);
    setStatus('Cleaning failed — no file was downloaded.');
  } finally {
    if (token === state.scanToken) {
      state.cleaning = false;
      dom.cleanButton.textContent = 'Download cleaned copy';
      dom.cleanButton.disabled = !state.scanReady;
    }
  }
}

async function handleFile(file) {
  const token = resetWorkspace();
  if (!file) return;

  const sizeCheck = checkFileSize(file.size);
  if (!sizeCheck.ok) {
    showError(sizeCheck.message);
    return;
  }

  let head;
  try {
    head = new Uint8Array(await file.slice(0, 64).arrayBuffer());
  } catch {
    showError('The selected file could not be read by the browser. Nothing was marked clean.');
    return;
  }
  if (token !== state.scanToken) return;
  const headCheck = identifyFormat(head);
  if (!headCheck.ok) {
    showError(headCheck.message);
    return;
  }

  setStatus('Reading the file locally…');
  let bytes;
  try {
    bytes = new Uint8Array(await file.arrayBuffer());
  } catch {
    showError('The selected file could not be read by the browser. Nothing was marked clean.');
    return;
  }
  if (token !== state.scanToken) return;

  const basics = validateFileBasics(file.size, bytes);
  if (!basics.ok) {
    showError(basics.message);
    return;
  }

  setStatus('Decoding the image and scanning metadata locally…');
  let loaded;
  try {
    loaded = await loadImage(file);
  } catch {
    if (token === state.scanToken) {
      showError(
        'Could not decode this image in the browser. It may be corrupt, truncated, or use an unsupported variant. ' +
          'It was not marked clean and no cleaned copy was created.'
      );
      setStatus('');
    }
    return;
  }
  if (token !== state.scanToken) {
    URL.revokeObjectURL(loaded.url);
    return;
  }

  let metadata;
  try {
    metadata = await parseMetadata(bytes, basics.format);
  } catch {
    URL.revokeObjectURL(loaded.url);
    if (token === state.scanToken) {
      showError(
        'Could not read this image’s metadata reliably. The file may be corrupt or use a metadata variant ' +
          'the web parser does not understand. It was not marked clean. Use the desktop MetaClean app for a deeper check.'
      );
      setStatus('');
    }
    return;
  }
  if (token !== state.scanToken) {
    URL.revokeObjectURL(loaded.url);
    return;
  }

  state.file = file;
  state.bytes = bytes;
  state.format = basics.format;
  state.tags = metadata.tags;
  state.containerInfo = metadata.containerInfo;
  state.previewUrl = loaded.url;
  state.image = loaded.img;
  state.scanReady = true;

  renderFileOverview();
  renderResults();
  dom.cleanButton.disabled = false;
  setStatus(
    `Scanned ${metadata.tags.length} metadata tag(s) locally. The image was not uploaded.`
  );
}

function base64ToBytes(base64) {
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
  return bytes;
}

async function loadSyntheticSample() {
  const sample = globalThis.METACLEAN_SAMPLE;
  if (!sample || typeof sample.base64 !== 'string' || sample.base64.length === 0) {
    resetWorkspace();
    showError('The bundled synthetic sample could not be loaded. Choose a local image instead.');
    return;
  }
  let file;
  try {
    const bytes = base64ToBytes(sample.base64);
    file = new File([bytes], sample.filename || 'synthetic-demo.jpg', {
      type: sample.mimeType || 'image/jpeg',
    });
  } catch {
    resetWorkspace();
    showError('The bundled synthetic sample could not be decoded. Choose a local image instead.');
    return;
  }
  await handleFile(file);
}

function setupEvents() {
  dom.fileInput.addEventListener('change', () => {
    const file = dom.fileInput.files && dom.fileInput.files[0];
    if (file) handleFile(file);
  });

  dom.sampleButton.addEventListener('click', () => {
    loadSyntheticSample();
  });

  dom.clearButton.addEventListener('click', () => {
    resetWorkspace();
  });

  dom.showValues.addEventListener('change', () => {
    state.showValues = dom.showValues.checked;
    renderResults();
    if (state.cleaned) renderVerification(state.cleaned);
  });

  dom.cleanButton.addEventListener('click', () => {
    cleanAndVerify();
  });

  for (const eventName of ['dragenter', 'dragover']) {
    dom.dropzone.addEventListener(eventName, (event) => {
      event.preventDefault();
      if (event.dataTransfer) event.dataTransfer.dropEffect = 'copy';
      dom.dropzone.classList.add('drop-active');
    });
  }
  for (const eventName of ['dragleave', 'dragend']) {
    dom.dropzone.addEventListener(eventName, () => {
      dom.dropzone.classList.remove('drop-active');
    });
  }
  dom.dropzone.addEventListener('drop', (event) => {
    event.preventDefault();
    dom.dropzone.classList.remove('drop-active');
    const files = event.dataTransfer && event.dataTransfer.files;
    if (!files || files.length === 0) return;
    if (files.length > 1) {
      resetWorkspace();
      showError(
        'Batch processing is not available in the Web Demo. Drop a single JPEG, PNG or WebP image; ' +
          'use the desktop app for batch.'
      );
      return;
    }
    handleFile(files[0]);
  });

  window.addEventListener('dragover', (event) => event.preventDefault());
  window.addEventListener('drop', (event) => event.preventDefault());
}

function init() {
  setupEvents();
}

init();
