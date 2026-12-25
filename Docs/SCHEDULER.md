# AIOS Scheduler — Windows Task Scheduler

## Overview
Job terjadwal AIOS berjalan lewat tiga task Windows di folder `\AIOS\`:

| Task | Jadwal (WIB, Senin–Jumat) | Isi |
|---|---|---|
| `idx-tick` | tiap 5 menit, 08:00–15:55 | cek hari bursa, ulangi ranking v2 yang gagal; setelah bursa tutup backup dan publish dashboard |
| `v2-rank-idx` | 08:30 | ranking v2 saham IDX |
| `v2-rank-us` | 20:45 | ranking v2 saham US |

Alurnya: task → `%LOCALAPPDATA%\AIOS\jobs\run_job.py` → skrip di `ops/hermes/` → `main.py`. Output skrip dikirim ke Telegram. Salinan `run_job.py` yang ada di repo: `ops/windows/`. Nama folder `ops/hermes/` hanya sisa scheduler lama; skripnya masih dipakai.

Scan v1 tiap 5 menit dan rekap penutupannya sudah dihentikan (lihat [SIGNAL_EVALUATION.md](SIGNAL_EVALUATION.md)).

## Requirements
- Checkout di `C:\AIOS` dengan `.venv`, dependencies, dan `.env`
- DB `data/investment_platform.db` ter-migrasi. Setelah menarik kode baru, jalankan `python main.py doctor`; kalau ada migrasi yang pending, jalankan `python main.py init`

## Mengecek Hari Bursa
```bash
python main.py scheduler idx-tick
```
Menampilkan tanggal, sesi IDX, dan `trading_day`. Tidak ada scan dan tidak ada data yang ditulis, kecuali peringatan sekali kalau kalender belum punya daftar libur tahun itu.

## Setup
Mesin baru: ikuti [ops/README.md](../ops/README.md). `ops/setup_server.ps1` menyalin isi `ops/windows/` ke `%LOCALAPPDATA%\AIOS\jobs`. Setelah DB dan `.env` siap, daftarkan task-nya:
```powershell
powershell -ExecutionPolicy Bypass -File C:\AIOS\ops\windows\register_tasks.ps1
```

## Mengelola Task
```powershell
Get-ScheduledTask -TaskPath '\AIOS\' | Get-ScheduledTaskInfo      # status dan jadwal berikutnya
Get-ScheduledTask -TaskPath '\AIOS\' | Disable-ScheduledTask      # hentikan sementara
Get-ScheduledTask -TaskPath '\AIOS\' | Enable-ScheduledTask       # aktifkan lagi
```
Log: `%LOCALAPPDATA%\AIOS\jobs\runner.log` (tiap run), `%LOCALAPPDATA%\AIOS\idx_tick.log`, dan `%LOCALAPPDATA%\AIOS\v2_rank.log`. Riwayat ranking v2 per hari (sukses, gagal, percobaan ke berapa) ada di `python main.py scheduler status --date YYYY-MM-DD` dan di halaman System dashboard.

## Notes
- **Jam bursa IDX:** 09:00–16:00 WIB (UTC+7). Task memakai jam lokal Windows, jadi zona waktu Windows harus WIB.
- **Idempotency:** task aman dijalankan berulang. Tanggal backup dan publish terakhir disimpan di `%LOCALAPPDATA%\AIOS\idx_tick_state.json`.
- **Backup:** tersimpan di `data/backups`, 14 terbaru. Isi `BACKUP_MIRROR_DIR` di `.env` (opsional) untuk salinan kedua di disk lain atau folder sinkron.
