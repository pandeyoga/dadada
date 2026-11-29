// Deck lampiran: Sistem Developer (H) + Estora AI (I). Tanpa halaman Canva.
// Pakai: NODE_PATH=$PWD/node_modules node deck_lampiran_sistem.js "<out.pptx>"
const pptxgen = require('pptxgenjs');
const sharp = require('sharp');
const fs = require('fs');
const os = require('os');
const path = require('path');

const ROOT = path.join(__dirname, '..', '..');
const BRAND = path.join(ROOT, 'docs/superpowers/specs/assets/brand');
const INDEX = JSON.parse(fs.readFileSync(path.join(ROOT, 'docs/developer/screens/index.json'), 'utf8'));
const OUT = process.argv[2] || path.join(ROOT, 'reports/Estora lampiran sistem developer + AI.pptx');
const TMP = fs.mkdtempSync(path.join(os.tmpdir(), 'lampiran-'));

const FONT = 'Inter';
const C = { deep: '053B36', teal: '0A5A5E', mint: 'D6EFE6', ink: '14232A', muted: '5B6B70', accent: 'F2C14E', card: 'FFFFFF', line: 'D5E0E0', soft: 'E6F2EE', footer: 'B9D6D2' };
const SECTIONS = [
  { letter: 'H', role: 'Sistem developer', name: 'Sistem developer', sent: 'Estora OS, sistem kerja staf developer: dari lead dan WhatsApp, pembangunan dan pengadaan, sampai keuangan, pajak, dan hak akses dalam satu aplikasi.' },
  { letter: 'I', role: 'Estora AI', name: 'Estora AI', sent: 'Asisten AI untuk staf dan pembeli: Copilot, draf balasan WhatsApp, portal Tanya Estora, dan pengawas operasi, semuanya dengan persetujuan manusia.' },
];
for (const s of SECTIONS) {
  s.items = INDEX.filter((x) => x.role === s.role);
  s.range = `${s.items[0].id2}–${s.items[s.items.length - 1].id2}`;
}
const total = INDEX.length;

// ---------- aset ----------
async function bgGradient(name, dir) {
  const f = path.join(TMP, name + '.png');
  const [x2, y2] = dir === 'h' ? [1, 0.3] : [0.4, 1];
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="1920" height="1080"><defs><linearGradient id="g" x1="0" y1="0" x2="${x2}" y2="${y2}"><stop offset="0" stop-color="#${C.deep}"/><stop offset="1" stop-color="#${C.teal}"/></linearGradient></defs><rect width="1920" height="1080" fill="url(#g)"/></svg>`;
  await sharp(Buffer.from(svg)).png().toFile(f);
  return f;
}
async function logoChip() { // logo di atas pil putih agar terbaca di latar hijau
  const f = path.join(TMP, 'logo-chip.png');
  const logo = await sharp(path.join(BRAND, 'estora_logo_full.png')).resize({ height: 150 }).toBuffer();
  const lm = await sharp(logo).metadata();
  const w = lm.width + 120, h = 150 + 90;
  const bg = Buffer.from(`<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}"><rect width="${w}" height="${h}" rx="44" fill="#fff"/></svg>`);
  await sharp(bg).composite([{ input: logo, left: 60, top: 45 }]).png().toFile(f);
  return { file: f, ratio: w / h };
}
async function rounded(src, out, height, radius) {
  const buf = await sharp(src).resize({ height }).toBuffer();
  const m = await sharp(buf).metadata();
  const w = m.width, h = m.height;
  const mask = Buffer.from(`<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}"><rect width="${w}" height="${h}" rx="${radius}" fill="#fff"/></svg>`);
  const border = Buffer.from(`<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}"><rect x="1" y="1" width="${w - 2}" height="${h - 2}" rx="${radius}" fill="none" stroke="#9FB3B3" stroke-width="2"/></svg>`);
  await sharp(buf).composite([{ input: mask, blend: 'dest-in' }, { input: border }]).png({ compressionLevel: 9, palette: false }).toFile(out);
  return { file: out, ratio: w / h };
}

// ---------- komponen ----------
let pres;
const slideOf = {}; // id2 -> nomor slide
const footerText = 'Estora · Lampiran sistem developer & Estora AI — data demo';
function footer(slide) {
  slide.addText(footerText, { x: 0.6, y: 7.05, w: 8, h: 0.28, fontFace: FONT, fontSize: 10, color: C.footer, margin: 0, valign: 'middle' });
  slide.slideNumber = { x: 12.2, y: 7.05, w: 0.55, h: 0.28, fontFace: FONT, fontSize: 10, color: C.footer, align: 'right' };
}
function title(slide, text) {
  slide.addText(text, { x: 0.6, y: 0.35, w: 12.1, h: 0.55, fontFace: FONT, fontSize: 24, bold: true, color: 'FFFFFF', margin: 0, valign: 'middle', fit: 'shrink' });
}
function labelBlock(slide, it, x, y, w, h, opts = {}) {
  const fs = opts.fs || 11, hs = opts.hs || 13;
  slide.addText([
    { text: `${it.id2} · ${it.title}`, options: { bold: true, fontSize: hs, color: C.deep, breakLine: true } },
    { text: it.desc, options: { fontSize: fs, color: C.ink, breakLine: true, paraSpaceBefore: 3 } },
    { text: it.route, options: { fontSize: 9, color: C.muted, fontFace: 'Courier New', paraSpaceBefore: 4 } },
  ], { x, y, w, h, fontFace: FONT, margin: 0, valign: 'top', objectName: `label ${it.id2}` });
}
function rangeText(items) { return items.length === 1 ? items[0].id2 : `${items[0].id2}–${items[items.length - 1].id2}`; }

async function main() {
  pres = new pptxgen();
  pres.layout = 'LAYOUT_WIDE';
  pres.author = 'Tim Estora';
  pres.title = 'Lampiran: Sistem Developer & Estora AI';
  pres.subject = 'BTN Housingpreneur 2026';
  pres.theme = { headFontFace: FONT, bodyFontFace: FONT };
  const bgV = await bgGradient('bg-v', 'v');
  const bgH = await bgGradient('bg-h', 'h');
  const chip = await logoChip();

  // sampul
  {
    const s = pres.addSlide();
    s.background = { path: bgH };
    s.addImage({ path: chip.file, x: 0.7, y: 0.6, h: 0.8, w: 0.8 * chip.ratio, altText: 'Logo Estora' });
    s.addText('Lampiran', { x: 0.7, y: 1.85, w: 7, h: 1.1, fontFace: FONT, fontSize: 60, bold: true, color: 'FFFFFF', margin: 0 });
    s.addText('Sistem Developer & Estora AI', { x: 0.7, y: 3.0, w: 6.6, h: 0.9, fontFace: FONT, fontSize: 24, color: C.mint, margin: 0, valign: 'top' });
    s.addText(`${total} layar · 2 bagian · data demo`, { x: 0.7, y: 4.15, w: 6.6, h: 0.4, fontFace: FONT, fontSize: 16, color: C.accent, bold: true, margin: 0 });
    const cx = 7.9, cy = 1.6, cw = 4.8, ch = 3.6;
    s.addShape('roundRect', { x: cx, y: cy, w: cw, h: ch, rectRadius: 0.15, fill: { color: 'FFFFFF' }, line: { color: 'FFFFFF', width: 0 }, shadow: { type: 'outer', color: '000000', opacity: 0.25, blur: 10, offset: 3, angle: 90 } });
    s.addText('Isi lampiran', { x: cx + 0.35, y: cy + 0.25, w: cw - 0.7, h: 0.4, fontFace: FONT, fontSize: 15, bold: true, color: C.deep, margin: 0 });
    SECTIONS.forEach((sec, k) => {
      const y = cy + 0.95 + k * 1.1;
      s.addShape('ellipse', { x: cx + 0.35, y: y + 0.03, w: 0.5, h: 0.5, fill: { color: C.deep }, line: { color: C.deep, width: 0 } });
      s.addText(sec.letter, { x: cx + 0.35, y: y + 0.03, w: 0.5, h: 0.5, fontFace: FONT, fontSize: 15, bold: true, color: 'FFFFFF', align: 'center', valign: 'middle', margin: 0 });
      s.addText(sec.name, { x: cx + 1.05, y, w: 2.2, h: 0.56, fontFace: FONT, fontSize: 15, bold: true, color: C.ink, valign: 'middle', margin: 0 });
      s.addText(sec.range, { x: cx + 3.2, y, w: 1.25, h: 0.56, fontFace: FONT, fontSize: 12, color: C.muted, align: 'right', valign: 'middle', margin: 0 });
    });
    footer(s);
  }

  for (const sec of SECTIONS) {
    {
      const s = pres.addSlide();
      s.background = { path: bgH };
      s.addImage({ path: chip.file, x: 0.7, y: 0.6, h: 0.6, w: 0.6 * chip.ratio, altText: 'Logo Estora' });
      s.addText(`Lampiran ${sec.letter}`, { x: 0.7, y: 2.3, w: 10, h: 0.6, fontFace: FONT, fontSize: 24, bold: true, color: C.accent, margin: 0 });
      s.addText(sec.name, { x: 0.7, y: 2.9, w: 11.5, h: 1.2, fontFace: FONT, fontSize: 54, bold: true, color: 'FFFFFF', margin: 0, valign: 'top' });
      s.addText(sec.sent, { x: 0.7, y: 4.25, w: 8.4, h: 1.2, fontFace: FONT, fontSize: 20, color: C.mint, margin: 0, valign: 'top' });
      s.addText(`${sec.range} · ${sec.items.length} layar`, { x: 0.7, y: 5.7, w: 8, h: 0.4, fontFace: FONT, fontSize: 16, bold: true, color: 'FFFFFF', margin: 0 });
      footer(s);
    }
    const items = sec.items.slice();
    for (let i = 0; i < items.length; i++) {
      const it = items[i];
      let mob = null;
      if (it.id2 === 'I05' && items[i + 1] && items[i + 1].id2 === 'I06') { mob = items[i + 1]; i++; }
      const s = pres.addSlide();
      slideOf[it.id2] = pres.slides.length;
      if (mob) slideOf[mob.id2] = pres.slides.length;
      s.background = { path: bgV };
      title(s, `Lampiran ${sec.letter} · ${it.title}`);
      footer(s);
      s.addShape('roundRect', { x: 0.6, y: 1.2, w: 12.13, h: 5.65, rectRadius: 0.12, fill: { color: C.card }, line: { color: C.card, width: 0 } });
      const img = await rounded(path.join(ROOT, it.first), path.join(TMP, `${it.id2}.png`), 1100, 22);
      if (mob) {
        const dw = 6.9, dh = dw / img.ratio;
        s.addImage({ path: img.file, x: 0.75, y: 1.4, w: dw, h: dh, altText: `${it.id2} ${it.title}` });
        const m = await rounded(path.join(ROOT, mob.first), path.join(TMP, `${mob.id2}.png`), 1100, 30);
        const mh = 5.3, mw = mh * m.ratio;
        s.addImage({ path: m.file, x: 7.95, y: 1.375, w: mw, h: mh, altText: `${mob.id2} ${mob.title}` });
        labelBlock(s, it, 0.85, 1.4 + dh + 0.25, 6.7, 1.3, { fs: 12, hs: 15 });
        labelBlock(s, mob, 7.95 + mw + 0.3, 1.5, 12.5 - (7.95 + mw + 0.3), 3, { fs: 11, hs: 13 });
      } else {
        const ih = 5.4, iw = ih * img.ratio;
        s.addImage({ path: img.file, x: 0.7, y: 1.325, w: iw, h: ih, altText: `${it.id2} ${it.title}` });
        const lx = 0.7 + iw + 0.35;
        labelBlock(s, it, lx, 1.6, 12.55 - lx, 4.6, { fs: 12, hs: 15 });
      }
    }
  }

  const rows = INDEX.map((x) => [x.id2, x.title, `Slide ${slideOf[x.id2]}`]);
  const per = Math.ceil(rows.length / 2);
  [rows.slice(0, per), rows.slice(per)].forEach((pg, pi) => {
    const s = pres.addSlide();
    s.background = { path: bgV };
    title(s, `Daftar layar lampiran (${pi + 1}/2)`);
    footer(s);
    const mid = Math.ceil(pg.length / 2);
    [pg.slice(0, mid), pg.slice(mid)].forEach((part, ci) => {
      const hdr = ['ID', 'Layar', 'Di deck'].map((t) => ({ text: t, options: { bold: true, color: 'FFFFFF', fill: { color: C.deep }, fontSize: 10 } }));
      const body = part.map((r, ri) => r.map((t, k) => ({ text: t, options: { color: k === 0 ? C.deep : C.ink, bold: k === 0, fontSize: 10, fill: { color: ri % 2 ? C.soft : 'FFFFFF' } } })));
      s.addTable([hdr, ...body], { x: 0.6 + ci * 6.15, y: 1.1, w: 5.95, colW: [0.75, 3.3, 1.9], rowH: 0.34, fontFace: FONT, valign: 'middle', margin: [0, 0.08, 0, 0.08], border: { type: 'solid', color: C.line, pt: 0.5 } });
    });
  });
  await pres.writeFile({ fileName: OUT });
  console.log('OK', OUT, 'slides:', pres.slides.length);
}
main().catch((e) => { console.error(e); process.exit(1); });
