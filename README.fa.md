<div dir="rtl">

<div align="center">

# SeriesMux

[English](README.md) | **فارسی (Persian)**

[![Release](https://img.shields.io/github/v/release/Amir-H-SH/SeriesMux?display_name=tag)](https://github.com/Amir-H-SH/SeriesMux/releases/latest)
[![CI & Build](https://github.com/Amir-H-SH/SeriesMux/actions/workflows/release.yml/badge.svg)](https://github.com/Amir-H-SH/SeriesMux/actions/workflows/release.yml)
[![Python](https://img.shields.io/badge/Python-3.10%2B-blue)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

ابزار کراس‌پلتفرم و بدون افت کیفیت برای **ماکس کردن فایل‌های MKV** و پاک‌سازی متادیتای **فیلم‌ها و سریال‌ها** — کپی مستقیم ویدیو و صدا بدون ری‌انکد، حذف تگ‌ها و زیرنویس‌های تبلیغاتی سایت‌های دانلود، تطبیق خودکار زیرنویس و دوبله، تبدیل خودکار زیرنویس‌های فارسیِ قدیمی (`Windows-1256`) به UTF-8، و تنظیم نام‌گذاری تمیز ترک‌ها در **VLC**.

<img src="docs/gui-series.png" alt="محیط دسکتاپ SeriesMux در حالت سریال (تم تیره)" width="860" />

</div>

---

## دانلود سریع (ویندوز)

بدون نیاز به نصب پایتون یا FFmpeg — فایل **`SeriesMux.exe`** را مستقیم از صفحه [**آخرین نسخه (Latest Release)**](https://github.com/Amir-H-SH/SeriesMux/releases/latest) دانلود و اجرا کنید (`ffmpeg.exe` و `ffprobe.exe` درون خود فایل قرار دارند).

> **نکته درباره هشدار Windows SmartScreen:** چون این برنامه متن‌باز با گواهی تجاری امضا نشده، ممکن است ویندوز در اولین اجرا پیام *"Windows protected your PC"* نشان دهد. روی **More info ← Run anyway** کلیک کنید (برای اطمینان بیشتر می‌توانید هش فایل را با `SHA256SUMS.txt` در صفحه Release مقایسه کنید).

---

## راهنمای استفاده (گام‌به‌گام)

### ۱. اضافه کردن فیلم یا فصل سریال

۱. برنامه **SeriesMux** را باز کنید و پوشه یک فیلم، چند فیلم جداگانه، یک فصل کامل سریال یا فایل‌های تکی را داخل پنجره **بکشید و رها کنید** (یا از دکمه‌های **`+ Folder`** و **`+ Files`** استفاده کنید).  
۲. برنامه به‌صورت خودکار تشخیص می‌دهد که فایل‌ها مربوط به **سریال** هستند (`S01E01`، `1x02`، `Ep04`) یا **فیلم سینمایی مستقل** (`Inception.2010.1080p.BluRay.mkv`، `12.Angry.Men.1957.mkv`) و نام خروجی را تمیز و استاندارد می‌سازد.  
۳. زیرنویس‌های کنار ویدیو (`.srt`، `.ass`، `.ssa`، `.vtt`، `.sub`) و صدا/دوبله‌های جداگانه (`.mka`، `.mp3`، `.aac`، `.ac3`، `.flac`، `.opus`، `.dts`) در همان پوشه یا زیرپوشه‌های رایج (`subs/`، `dub/`، `audio/`) به‌صورت خودکار پیدا شده و زبان آن‌ها تشخیص داده می‌شود.

### ۲. مدیریت ترتیب ترک‌ها و زبان پیش‌فرض

**اولین صوتِ تیک‌خورده** و **اولین زیرنویسِ تیک‌خورده** به‌صورت خودکار به‌عنوان ترک **Default** در VLC و سایر پخش‌کننده‌ها ثبت می‌شوند.

- **حالت سریال (۲ قسمت یا بیشتر):** در کارت بالای صفحه (`All Episodes (Season Defaults)`) می‌توانید با کشیدن دستگیره `⋮⋮` یا دکمه‌های `▲/▼` ترتیب صداها و زیرنویس‌ها را برای کل فصل تنظیم کنید، تیک زیرنویس‌های تبلیغاتی را بردارید و عنوان VLC و کد زبان ISO 639-2 (`eng`، `fas`، `fra` و...) را ویرایش کنید. با باز کردن کارت هر قسمت در پایین، می‌توانید فایل جامانده وصل کنید یا تیک یک ترک را فقط برای همان قسمت تغییر دهید.
- **حالت فیلم (تکی یا چندفیلمی):** هر فیلم ترتیب ترک، عنوان، کد زبان و تیک‌های **کاملاً مستقل** دارد؛ جابه‌جا کردن زیرنویس یک فیلم هیچ اثری روی فیلم‌های دیگر نمی‌گذارد. هر فایل `.srt`، `.ass` یا `.mka` را می‌توانید مستقیم روی کارت همان فیلم بکشید تا وصل شود.

<p align="center">
  <img src="docs/gui-movie.png" alt="محیط دسکتاپ SeriesMux در حالت فیلم مستقل (تم روشن)" width="840" />
</p>

### ۳. شروع ماکس بدون افت کیفیت و مشاهده خروجی

۱. مسیر پوشه **Output** را بررسی یا تغییر دهید (به‌طور پیش‌فرض پوشه `SeriesMux_Output` کنار ویدیوی اصلی ساخته می‌شود).  
۲. روی **Start Muxing** کلیک کنید — استریم‌های ویدیو و صدا بدون ری‌انکد و با سرعت هارد کپی می‌شوند، متادیتای تبلیغاتی کانتینر پاک می‌شود و زیرنویس‌های فارسی `Windows-1256` یا `UTF-16` به‌صورت خودکار به `UTF-8` تبدیل می‌شوند.  
۳. پس از اتمام، روی **Open Folder** کلیک کنید تا فایل‌های `.mkv` آماده را ببینید (برای مشاهده جزئیات مراحل هم می‌توانید هر زمان نوار **`Log ▸`** را باز کنید).

<p align="center">
  <img src="docs/vlc-output.png" alt="نمایش تمیز نام ترک‌های صدا و زیرنویس در VLC Media Player" width="760" />
</p>

---

## عیب‌یابی

| مشکل | راه‌حل |
|---|---|
| **زیرنویس یا دوبله به‌صورت خودکار مچ نشد** | فایل `.srt` / `.ass` / `.mka` را مستقیم روی کارت فیلم یا قسمت موردنظر بکشید و رها کنید (یا داخل کارت روی **`+ Attach Track...`** بزنید). |
| **به‌هم‌ریختگی حروف فارسی زیرنویس** | برنامه به‌صورت خودکار انکودینگ‌های `Windows-1256` (`cp1256`) و `UTF-16` را تشخیص داده و پیش از ماکس به `UTF-8` تبدیل می‌کند. |
| **خطای زیرنویس فایل‌های MP4 هنگام تبدیل به MKV** | زیرنویس‌های داخلی `mov_text` / `tx3g` در فایل‌های MP4 به‌صورت خودکار به `srt` تبدیل می‌شوند تا در MKV بدون خطا ثبت شوند. |
| **هشدار Windows SmartScreen** | روی **More info ← Run anyway** کلیک کنید یا هش فایل را با `SHA256SUMS.txt` تطبیق دهید. |
| **پیدا نشدن FFmpeg / FFprobe (لینوکس / سورس)** | پکیج FFmpeg را نصب کنید (`sudo apt install ffmpeg`) یا فایل‌های `ffmpeg` و `ffprobe` را کنار `main.py` قرار دهید. |

---

## ویژگی‌های کلیدی

- **کپی ۱۰۰٪ بدون افت کیفیت (Lossless):** کپی مستقیم استریم ویدیو و صدا (`-c:v copy` و `-c:a copy`) بدون ری‌انکد — ماکس یک فصل کامل ظرف چند ثانیه.
- **پشتیبانی خودکار از فیلم و سریال:** پارسر هوشمند با تشخیص امن سال تولید (`Inception (2010).mkv`، `Dune Part 2 (2024).mkv`) تا عددهای سال یا شماره فیلم با شماره قسمت سریال اشتباه گرفته نشوند.
- **رابط کاربری یکپارچه با تم روشن و تیره:** طراحی مینیمال و بومی با `PySide6-Essentials`، ذخیره خودکار تم انتخابی، هماهنگی نوار عنوان تیره در ویندوز، کنترل یکپارچه فصل برای سریال‌ها و استقلال کامل تنظیمات برای هر فیلم.
- **تبدیل هوشمند زیرنویس:** تشخیص خودکار زبان فارسی/انگلیسی از محتوای فایل، تبدیل امن `Windows-1256` و `UTF-16` به `UTF-8` درون پوشه موقت، حفظ کامل استایل فایل‌های `.ass` و پشتیبانی از `mov_text` در MP4.
- **پاک‌سازی متادیتا و تنظیم پیش‌فرض VLC:** حذف خودکار تگ‌های تبلیغاتی کانتینر، ثبت دقیق کد زبان ISO 639-2 به همراه `title` و `handler_name` و علامت‌گذاری خودکار اولین صدا و زیرنویس فعال به‌عنوان `Default`.
- **رابط خط فرمان کامل (CLI):** اجرای خودکار و اسکریپت‌پذیر از ترمینال همراه با پیش‌نمایش `--dry-run`.

---

## اجرا از سورس (لینوکس / ویندوز / مک)

### پیش‌نیازها

- **Python 3.10+**
- وجود **FFmpeg** و **FFprobe** در `PATH` سیستم
- در اوبونتو و دبیان ابتدا FFmpeg را نصب کنید:

<div dir="ltr">

```bash
sudo apt update && sudo apt install -y ffmpeg
```

</div>

### نصب

<div dir="ltr">

```bash
git clone https://github.com/Amir-H-SH/SeriesMux.git
cd SeriesMux
python3 -m venv .venv
source .venv/bin/activate        # On Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

</div>

### اجرای رابط گرافیکی (GUI)

<div dir="ltr">

```bash
python3 main.py
```

</div>

### اجرای خط فرمان (CLI)

<div dir="ltr">

```bash
# پیش‌نمایش تطبیق قسمت‌ها و زیرنویس‌ها بدون اجرای FFmpeg
python3 main.py "./Friends Season 6" --dry-run

# ماکس یک فصل سریال با زیرنویس فارسی و انگلیسی و حذف زیرنویس تبلیغاتی داخلی
python3 main.py "./Friends Season 6" --sub ./fa_subs --sub ./en_subs --drop-internal-subs

# افزودن پوشه دوبله با نام سریال، شماره فصل و پوشه خروجی دلخواه
python3 main.py "./Friends Season 6" --dub ./persian_dubs -n "Friends" -s 6 -o ./Cleaned

# ماکس یک فیلم مستقل با زیرنویس بیرونی و نام خروجی دلخواه
python3 main.py "./Inception.2010.1080p.mkv" --sub "./Inception.fa.srt" -n "Inception (2010)"

# حفظ متادیتای اصلی کانتینر بدون پاک‌سازی
python3 main.py "./MovieFolder" --keep-metadata
```

</div>

برای مشاهده تمام سوئیچ‌های خط فرمان دستور `python3 main.py --help` را اجرا کنید.

---

## معماری پروژه

<div dir="ltr">

```text
SeriesMux/
├── main.py                        # Unified entry point (GUI when no args, CLI otherwise)
├── series_mux/
│   ├── models.py                  # Shared dataclasses (EpisodeItem, TrackSlot, MuxConfig, ...)
│   ├── parser.py                  # Year-safe episode/movie parser, filename cleaner & similarity matcher
│   ├── subtitle.py                # Multi-encoding decoder (UTF-8/UTF-16/CP1256), language detection & ISO-639-2
│   ├── media.py                   # FFmpeg/FFprobe discovery (including PyInstaller _MEIPASS) & probing
│   ├── project.py                 # Dynamic project state (Series + Movies, independent overrides & preview)
│   ├── muxer.py                   # Pure FFmpeg argv builder & cancellable batch mux runner
│   ├── cli.py                     # Command-line interface
│   └── ui/
│       ├── app.py                 # Main PySide6 desktop window (slim header, unified workspace, collapsible log)
│       ├── widgets.py             # SeasonMasterCard, MediaItemCard, drag-reorder rows & EmptyDropZone
│       ├── theme.py               # Neutral Native Light & Dark themes (QPalette + QSS + Win DWM titlebar)
│       ├── dialogs.py             # Quick Guide & About modal with live FFmpeg status
│       └── worker.py              # QThread background mux worker with clean cancellation
├── .github/workflows/release.yml  # Automated Linux/Windows CI tests & Windows EXE release builds
├── scripts/build_exe.py           # Standalone PyInstaller build script with FFmpeg bundling & SHA256SUMS
└── tests/                         # Unit & real FFmpeg/FFprobe end-to-end integration tests (30 tests)
```

</div>

---

## تست و ساخت نسخه اجرایی از سورس

<div dir="ltr">

```bash
# Run the full test suite (warnings treated as errors)
python3 -W error -m unittest discover -s tests -v

# Build a standalone executable (requires: pip install -r requirements-dev.txt)
# Auto-detects ffprobe.exe beside ffmpeg.exe and writes dist/SHA256SUMS.txt
python3 scripts/build_exe.py --ffmpeg ./ffmpeg.exe
```

</div>

---

## نقشه راه (نسخه‌های بعدی)

- **تنظیم تاخیر زیرنویس برای هر ترک:** اعمال شیفت زمانی مثبت یا منفی بر حسب میلی‌ثانیه (`-itsoffset`) به‌ازای هر زیرنویس.
- **مدیریت چپترها (Chapters):** امکان حفظ، حذف یا تمیز کردن عنوان چپترهای داخلی فایل‌های MKV.
- **الگوی نام‌گذاری دلخواه:** تعریف فرمت سفارشی برای نام فایل‌های خروجی سریال (مثل `{series} - S{season:02d}E{ep:02d}`).
- **فلگ‌های `Forced` و `Hearing Impaired`:** افزودن تیک‌های تکمیلی MKV در کنار `Default`.
- **خروجی آماده لینوکس (AppImage) و مک در CI:** ساخت خودکار نسخه اجرایی برای سایر سیستم‌عامل‌ها در کنار ویندوز.

---

## لایسنس

منتشرشده تحت لایسنس **MIT** — برای جزئیات فایل [LICENSE](LICENSE) را ببینید.

</div>
