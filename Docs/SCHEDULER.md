# AIOS Scheduler — Windows Task Scheduler

## Overview
Job terjadwal AIOS berjalan lewat tiga task Windows di folder `\AIOS\`:

| Task | Jadwal (WIB, Senin–Jumat) | Isi |
|---|---|---|
| `idx-tick` | tiap 5 menit, 08:00–15:55 | satu tick scheduler IDX; setelah bursa tutup juga backup dan publish dashboard |
| `v2-rank-idx` | 08:30 | ranking v2 saham IDX |
| `v2-rank-us` | 20:45 | ranking v2 saham US |

Alurnya: task → `%LOCALAPPDATA%\AIOS\jobs\run_job.py` → skrip di `ops/hermes/` → `main.py`. Output skrip dikirim ke Telegram. Salinan `run_job.py` yang ada di repo: `ops/windows/`. Nama folder `ops/hermes/` hanya sisa scheduler lama; skripnya masih dipakai.

**Jangan membuat task tick tambahan** (misalnya task yang memanggil `Orchestration/tick_runner.py` langsung): setiap tick akan jalan dua kali.

## Requirements
- Checkout di `C:\AIOS` dengan `.venv`, dependencies, dan `.env`
- DB `data/investment_platform.db` ter-migrasi. Setelah menarik kode baru, jalankan `python main.py doctor`; kalau ada migrasi yang pending, jalankan `python main.py init`

## Melihat Tanpa Menjalankan Job
```bash
python Orchestration/tick_runner.py --dry-run
python main.py scheduler simulate-day
```
- `--dry-run` hanya menampilkan tanggal, status hari bursa, dan sesi IDX saat ini. Tidak ada job yang jalan dan tidak ada yang ditulis ke DB.
- `simulate-day` menjalankan satu hari penuh di salinan sementara DB; notifikasi hanya dicetak, tidak dikirim.
- Tanpa `--dry-run`, `tick_runner.py` menjalankan tick sungguhan. Begitu juga `python main.py scheduler idx-tick`.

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
Log: `%LOCALAPPDATA%\AIOS\jobs\runner.log` (tiap run), `%LOCALAPPDATA%\AIOS\idx_tick.log`, dan `%LOCALAPPDATA%\AIOS\v2_rank.log`.

## Notes
- **Jam bursa IDX:** 09:00–16:00 WIB (UTC+7). Task memakai jam lokal Windows, jadi zona waktu Windows harus WIB.
- **Idempotency:** tick() aman dipanggil berulang — scheduler internal sudah cek duplikat job via `scheduler_job_runs`.
- **Backup:** tersimpan di `data/backups`, 14 terbaru. Isi `BACKUP_MIRROR_DIR` di `.env` (opsional) untuk salinan kedua di disk lain atau folder sinkron.
