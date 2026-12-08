// Render frame PNG animasi logo v2. Pakai: node render_v2.js <outDir> <w> <h> <variant> <bg 0|1> <kind> <dur> [fps] [times-csv untuk pratinjau]
const { chromium } = require('playwright');
const fs = require('fs'); const path = require('path');
(async () => {
  const [outDir, w, h, variant, bg, kind, dur, fpsArg, timesArg] = process.argv.slice(2);
  const fps = +(fpsArg || 30);
  fs.mkdirSync(outDir, { recursive: true });
  const paths = JSON.parse(fs.readFileSync(path.join(__dirname, 'logo_paths.json'), 'utf8'));
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: +w, height: +h }, deviceScaleFactor: 1 });
  await page.goto('file://' + path.join(__dirname, 'logo_anim_v2.html') + `?w=${w}&h=${h}&variant=${variant}&bg=${bg}&kind=${kind}`);
  await page.evaluate(async (p) => { await window.setup(p); }, paths);
  const times = timesArg ? timesArg.split(',').map(Number) : Array.from({ length: Math.round(+dur * fps) }, (_, i) => i / fps);
  for (let i = 0; i < times.length; i++) {
    await page.evaluate((t) => window.renderAt(t), times[i]);
    await page.screenshot({ path: path.join(outDir, `f${String(i).padStart(4, '0')}.png`), omitBackground: bg === '0' });
  }
  await browser.close();
  console.log('frames', times.length);
})();
