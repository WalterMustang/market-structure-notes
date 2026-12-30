// Only freshly rasterized pixels leave this module. Check dimensions before decode.
window.MSNCharts = (function () {
  'use strict';
  const MiB = 1024 * 1024;
  function requireValid(ok) {
    if (!ok) throw Error('Invalid or unsupported chart image.');
  }

  function dimensions(v, type) {
    const u = i => v.getUint8(i);
    const word = i => v.getUint16(i);
    const tag = i => String.fromCharCode(u(i), u(i+1), u(i+2), u(i+3));
    const n = v.byteLength;
    if (type === 'image/png') {
      requireValid(v.getUint32(0) === 0x89504e47 && v.getUint32(4) === 0x0d0a1a0a &&
        v.getUint32(8) === 13 && tag(12) === 'IHDR' && tag(n-8) === 'IEND');
      for (let i = 8; i < n; i += 12 + v.getUint32(i)) {
        const kind = tag(i+4), end = i + 12 + v.getUint32(i);
        requireValid(kind !== 'acTL' && end <= n);
        if (kind === 'IEND') requireValid(end === n && v.getUint32(i) === 0);
        else requireValid(end < n);
      }
      return [v.getUint32(16), v.getUint32(20)];
    }
    if (type === 'image/jpeg') {
      requireValid(word(0) === 0xffd8 && word(n-2) === 0xffd9);
      let i = 2;
      while (i < n) {
        requireValid(u(i++) === 255);
        while (u(i) === 255) i++;
        const marker = u(i++);
        requireValid(word(i) >= 2 && marker !== 0xda);
        if ([192,193,194].includes(marker)) return [word(i+5), word(i+3)];
        i += word(i);
      }
    }
    if (type === 'image/webp') {
      requireValid(tag(0) === 'RIFF' && v.getUint32(4,true) === n-8 && tag(8) === 'WEBP');
      let canvas;
      let size;
      for (let i = 12; i < n; i += 8 + size + size % 2) {
        size = v.getUint32(i+4,true);
        const p = i+8, kind = tag(i);
        requireValid(p + size <= n && kind !== 'ANIM' && kind !== 'ANMF');
        const le = j => v.getUint32(j,true);
        if (kind === 'VP8X') canvas = [1+(le(p+4)&0xffffff), 1+(le(p+7)&0xffffff)];
        let frame;
        if (kind === 'VP8 ') frame = [le(p+6)&16383, v.getUint16(p+8,true)&16383];
        if (kind === 'VP8L') frame = [1+(le(p+1)&16383), 1+((le(p+1)>>>14)&16383)];
        if (frame) {
          requireValid(!canvas || String(canvas) === String(frame));
          return frame;
        }
      }
    }
    requireValid(false);
  }

  async function fingerprint(png) {
    const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(png));
    return Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2,'0')).join('');
  }

  async function prepare(file, restoring = false) {
    if (file.size > (restoring ? 1 : 8)*MiB) throw Error('Chart exceeds file size limit.');
    const bytes = await file.arrayBuffer();
    let width, height;
    try { [width,height] = dimensions(new DataView(bytes), file.type); }
    catch { throw Error('Invalid chart. Choose a still PNG, JPEG or WebP.'); }
    if (!width || !height || Math.max(width,height) > (restoring ? 1280 : 4096) ||
        width*height > 12000000) throw Error('Chart dimensions exceed limits.');
    let bitmap;
    try { bitmap = await createImageBitmap(file); }
    catch { throw Error('Chart could not be decoded.'); }
    try {
      requireValid(bitmap.width*bitmap.height === width*height);
      const canvas = document.createElement('canvas');
      let scale = Math.min(1, 1280/Math.max(width,height));
      let png;
      do {
        canvas.width = Math.max(1, Math.round(bitmap.width*scale));
        canvas.height = Math.max(1, Math.round(bitmap.height*scale));
        const ctx = canvas.getContext('2d', {alpha:false});
        ctx.fillStyle = 'white';
        ctx.fillRect(0,0,canvas.width,canvas.height);
        ctx.drawImage(bitmap,0,0,canvas.width,canvas.height);
        png = canvas.toDataURL('image/png').split(',')[1];
        scale *= 0.75;
      } while (png.length > 1398100);
      return {key:await fingerprint(png), png};
    } finally { bitmap.close(); }
  }

  // Private backups contain inline data only. Never accept a URL or local key.
  async function unpack(entries) {
    const images = new Map();
    let count = 0, total = 0, encoded = 0;
    for (const entry of entries) {
      if (entry.source !== 'private') continue;
      const charts = entry.charts;
      requireValid(charts && typeof charts === 'object' && !Array.isArray(charts));
      for (const [slot, item] of Object.entries(charts)) {
        requireValid(['before','after'].includes(slot) && item && Object.keys(item).length === 2 &&
          typeof item.caption === 'string' && item.caption.length <= 120 && !/[\r\n]/.test(item.caption) &&
          typeof item.png === 'string' && item.png.length <= 1398100);
        requireValid(++count <= 100 && (total += item.png.length) <= 16*MiB);
        const raw = atob(item.png);
        requireValid(raw.length <= MiB && btoa(raw) === item.png);
        const bytes = Uint8Array.from(raw, c => c.charCodeAt(0));
        const {key,png} = await prepare(new Blob([bytes], {type:'image/png'}), true);
        // Browser PNG encoders can produce a larger representation on restore.
        requireValid((encoded += png.length) <= 16*MiB);
        images.set(key,png);
        charts[slot] = {key, size:png.length, caption:item.caption};
      }
    }
    return images;
  }
  return {prepare, unpack, fingerprint};
})();
