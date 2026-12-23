# 0017. Restore mode ganti: siapkan dulu, baru hapus

## Status

Diusulkan — 2026-12-23. Menunggu persetujuan pemilik. Belum ada kode.

## Konteks

- Restore JSON di Manajemen Data (`backend/data_mgmt_backup.py`) dengan mode `replace` menghapus data perusahaan di tiap
  koleksi, lalu mengisinya dari arsip. Bila pengisian gagal, data lama sudah hilang.
- Diuji di database uji 2026-12-23 dengan angka di luar int64 dan dokumen bersarang terlalu dalam: restore gagal dan koleksi
  menjadi kosong.
- Snapshot pra-restore ada, tetapi rahasia dicabut darinya dan pemulihannya manual.
- Perubahan ini di luar daftar tertutup spec §5.4 (#8 hanya mengatur pengecualian koleksi estate).

## Keputusan

1. **Siapkan.** Semua dokumen arsip ditulis dulu ke koleksi sementara `_restore_<id>_new_<koleksi>`. MongoDB sendiri yang
   memeriksa ukuran, kedalaman, dan tipe angka. Bila ada yang ditolak, restore berhenti dan data lama tidak tersentuh.
2. **Salin data lama** apa adanya, termasuk rahasia, ke `_restore_<id>_old_<koleksi>`.
3. **Ganti** per koleksi seperti sekarang. Dokumen yang kalah indeks unik tetap dilaporkan sebagai peringatan.
4. **Bila gagal di tengah**, semua koleksi yang sudah diganti dikembalikan dari salinan lama, lalu galat dilaporkan dengan
   keterangan bahwa data tidak berubah.
5. **Bersihkan** koleksi sementara setelah berhasil atau setelah pengembalian berhasil. Bila server mati di tengah, salinan
   lama tetap ada dan bisa dikembalikan dengan langkah di runbook.

- Koleksi berawalan `_restore_` dikecualikan dari backup, ekspor, dan purge.
- Mode `merge` dan alat impor Excel tidak berubah: keduanya tidak mengosongkan koleksi sebelum mengisi.

Alternatif yang ditolak:
- **Transaksi MongoDB.** Instance lama memakai Mongo standalone tanpa transaksi, dan berkas besar melewati batas waktu
  transaksi.
- **Hanya memeriksa dokumen di Python.** Menutup dua kasus di atas, tetapi tidak menutup koneksi putus atau disk penuh.

## Akibat

- Restore butuh ruang disk sementara sekitar dua kali data yang dipulihkan, dan berjalan lebih lama.
- Data yang ditulis orang lain selama restore tetap bisa hilang, seperti sekarang. Lakukan saat aplikasi sepi.

## Gerbang

- `backend/tests_security/test_restore_replace.py`: kegagalan saat menyiapkan, saat mengisi, dan di koleksi kedua; data lama
  dan rahasianya kembali utuh, dan tidak ada koleksi sementara yang tertinggal.
