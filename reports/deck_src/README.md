# Sumber deck "Riset kompetitor dan BTN Housingpreneur"

Generator pptxgenjs untuk `reports/Riset kompetitor dan BTN Housingpreneur.pptx`.

1. `npm install` di folder ini (pptxgenjs, react-icons, react, react-dom, sharp).
2. `python3 prep_assets.py "<repo>/research_notes/Riset Rumah Ningrat dan aplikasinya/screenshots" assets` — membuat screenshot ponsel bersudut bulat dan potongan portal mitra.
3. `NODE_PATH=$PWD/node_modules node deck.js out.pptx`

`deck.js` memanggil `apply_theme.js` dari skill pptx (path absolut di dalam file); sesuaikan bila dijalankan di mesin lain.
Isi data ada di `slides_known.js` (BTN + Rumah Ningrat), `slides_btn_history.js`, dan `slides_research.js` (pesaing + implikasi).

## Deck riset aplikasi
`NODE_PATH=$PWD/node_modules node deck_app.js out.pptx` membangun `reports/Riset aplikasi pesaing dan pemenang BTN.pptx`
(29 slide, khusus domain aplikasi). Selain aset dari `prep_assets.py`, deck ini memakai potongan screenshot dari
`research_notes/Riset aplikasi pesaing dan pemenang BTN/screenshots/` dan `research_notes/Riset Rumah Ningrat dan aplikasinya/screenshots/web/`
yang diskalakan ke tinggi 900 px dengan sudut membulat (nama berkas `ph_*`, `pre_*`, `win_*`, `rn_*` di folder assets).

## Deck bedah pemenang BTN Housingpreneur
`NODE_PATH=$PWD/node_modules node deck_bedah.js out.pptx` membangun `reports/Bedah pemenang BTN Housingpreneur.pptx` (34 slide).
Gambar di `assets/bd/` dipotong dari `research_notes/Bedah pemenang BTN Housingpreneur/screenshots/` (lihat kotak potong di
skrip persiapan aset dalam riwayat sesi) dan diskalakan maksimal 1100 px dengan sudut membulat.

## Deck gabungan + lampiran
`NODE_PATH=$PWD/node_modules node deck_lampiran.js "../Estora pitch deck + lampiran prototipe.pptx"` membangun deck gabungan
(46 slide): halaman Canva 1–9 sebagai gambar penuh (`assets/canva/page-NN.jpg`), sampul Lampiran, pembatas + slide isi per peran (A–G),
dan daftar halaman. Screenshot diambil dari `docs/prototype/screens/index.json` (kolom `first`, PNG `--layar`); fonta Inter.
Halaman Canva diekspor dari PDF dengan `pdftoppm -jpeg -jpegopt quality=85 -scale-to-x 1920 -scale-to-y 1080 <pdf> assets/canva/page`
(halaman 10 "DRAFT LAMPIRAN" dan 11–13 kosong tidak dipakai). PDF: halaman 1–9 diambil langsung dari PDF Canva asli (vektor, bisa dicari; diskalakan ke 960×540 pt dengan pypdf), halaman 10 dst. dari hasil `soffice --headless --convert-to pdf "<pptx>"`, digabung dengan pypdf (`PdfWriter`).

## Deck lampiran sistem developer + Estora AI
`NODE_PATH=$PWD/node_modules node deck_lampiran_sistem.js "../Estora lampiran sistem developer + AI.pptx"` (setelah `npm install`)
membangun deck 47 slide: sampul, pembatas H (Sistem developer, H01–H29) dan I (Estora AI, I01–I14), satu layar desktop per slide,
dan 2 halaman daftar. Data dari `docs/developer/screens/index.json` (kolom `first`; I05 dan I06 ponsel berbagi satu slide). Tanpa halaman Canva.
PDF: `cd .. && soffice --headless --convert-to pdf "Estora lampiran sistem developer + AI.pptx"`.
Screenshot H diambil dengan Playwright 1440x900 @2x dari aplikasi lokal (backend `SEED_DEMO_USERS=true`, login owner demo, build frontend + `serve -s`);
screenshot I disalin dari `docs/ai/screens/`.

## Lampiran lengkap (prototipe A–G + sistem developer H + Estora AI I)
`NODE_PATH=$PWD/node_modules node deck_lampiran_lengkap.js "../Estora lampiran lengkap (prototipe + sistem developer + AI).pptx"` (82 slide, lampiran saja)
dan `... node deck_lampiran_lengkap.js "../Estora pitch deck + lampiran lengkap.pptx" canva` (91 slide, halaman Canva 1–9 di depan).
Satu sampul, pembatas A–I, 102 layar, dan 3 halaman daftar gabungan. Skrip lama (`deck_lampiran.js`, `deck_lampiran_sistem.js`) tetap berfungsi.
PDF: `soffice --headless --convert-to pdf --outdir <tmp> <pptx>`; untuk deck pitch, halaman 1–9 diambil dari PDF `Estora pitch deck + lampiran prototipe.pdf` (vektor, pypdf)
dan halaman 10 dst. dari hasil soffice deck pitch lengkap (agar nomor slide konsisten).
