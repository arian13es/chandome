<p align="center">
  <img src="resources/icons/chandome.png" width="112" alt="آیکون چندمه؟">
</p>

<h1 align="center">چندمه؟ <span dir="ltr">(?Chandome)</span></h1>

<p align="center">
  تقویم هوشمند، پاپ‌اور شیشه‌ای تسکبار و مبدل تاریخ برای ویندوز ۱۱
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white" alt="Python 3.12">
  <img src="https://img.shields.io/badge/PySide6-6.8%2B-41CD52?logo=qt&logoColor=white" alt="PySide6">
  <img src="https://img.shields.io/badge/Windows-11-0078D4?logo=windows11&logoColor=white" alt="Windows 11">
  <img src="https://img.shields.io/badge/License-MIT-yellow.svg" alt="MIT License">
</p>

<p align="center">
  <a href="https://github.com/Arian13es/chandome/releases/latest/download/Chandome.exe">
    <img src="https://img.shields.io/badge/Download-Chandome.exe-2ea44f?style=for-the-badge&logo=windows11&logoColor=white" alt="دانلود Chandome.exe">
  </a>
</p>

## نصب سریع (بدون نیاز به پایتون)

- فایل [`Chandome.exe`](https://github.com/Arian13es/chandome/releases/latest/download/Chandome.exe) را دانلود کنید.
- روی فایل دوبار کلیک کنید. چون فایل امضای دیجیتال ندارد، ممکن است SmartScreen هشدار بدهد؛ روی **More info** و سپس **Run anyway** بزنید.
- برنامه در سینی سیستم، کنار ساعت ویندوز، قرار می‌گیرد. با کلیک روی آیکون آن یا رفتن ماوس روی ساعت، تقویم باز می‌شود.

> فقط ویندوز ۱۱ ۶۴بیتی پشتیبانی می‌شود. برای اجرای خودکار همراه ویندوز، از منوی سینی گزینه «اجرا با ویندوز» را فعال کنید.

## تصاویر

<p align="center">
  <img src="docs/screenshots/flyout-calendar.png" width="46%" alt="تقویم ماهانه">
  &nbsp;
  <img src="docs/screenshots/popover-dark.png" width="46%" alt="پاپ‌اور سریع">
</p>

<p align="center">
  <img src="docs/screenshots/flyout-converter.png" width="30%" alt="مبدل تاریخ">
  &nbsp;
  <img src="docs/screenshots/flyout-settings.png" width="30%" alt="تنظیمات">
</p>

## قابلیت‌ها

- **پاپ‌اور سریع شیشه‌ای (Quick-Peek) روی ساعت تسکبار:** با رفتن ماوس روی ساعت (در تک‌مانیتور و چندمانیتور، LTR و RTL)، کارت شیشه‌ای مات ویندوز ۱۱ با انیمیشن نرم باز می‌شود.
- **طراحی بصری فصلی و وکتور ایرانی:** نشان شمسه دوازده‌پر پروسیجرال، پالت خودکار تیره/روشن منطبق با تم ویندوز ۱۱، رنگ‌بندی فصلی (بهار، تابستان، پاییز، زمستان) و برجسته‌سازی روزهای تعطیل رسمی.
- **کپی تک‌کلیک تاریخ‌ها:** کلیک روی هر یک از ردیف‌های خورشیدی، میلادی یا قمری تاریخ را با بازخورد آنی در کلیپ‌بورد کپی می‌کند.
- **تقویم ماهانه کامل و مبدل تاریخ:** پنجره بازشو با تقویم کامل ماه (نمایش سه تقویم در هر خانه و مناسبت‌های روز انتخاب‌شده)، مبدل آفلاین تاریخ (خورشیدی ↔ میلادی ↔ قمری) و تنظیمات ظاهری.
- **همگام‌سازی کامل با `time.ir` + لایه آفلاین:** دریافت داده‌های روز، تمام ۱۲ ماه سال، تعطیلات رسمی و مناسبت‌ها از `time.ir` همراه با کش اتمیک در `%LOCALAPPDATA%\Chandome\` و دیتابیس آفلاین تعطیلات ثابت.
- **آیکون زنده روزِ ماه در System Tray:** نمایش عدد روز جاری شمسی در سینی سیستم و منوی کامل فارسی به همراه گزینه اجرای خودکار با ویندوز.
- **اعلان و پنجره شروع:** با هر بار اجرای دستی `Chandome.exe`، اعلان نسخه نصب‌شده نمایش داده می‌شود و پنجره تقویم باز می‌شود تا کاربر بداند برنامه آماده استفاده است؛ در اجرای خودکار هنگام روشن‌شدن ویندوز، برنامه بی‌صدا در سینی سیستم می‌نشیند.
- **تک‌نمونه و بدون مزاحمت:** اجرای دوباره فایل اجرایی به‌جای ساخت نسخه دوم، پنجره برنامه در حال اجرا را باز می‌کند.

## اجرا از سورس (برای توسعه‌دهندگان)

> نیازمند ویندوز ۱۱ ۶۴بیتی و پایتون ۳.۱۲ هستید.

```powershell
git clone https://github.com/Arian13es/chandome.git
cd chandome
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m chandome
```

## ساخت نسخه اجرایی

```powershell
.\.venv\Scripts\pyinstaller.exe --noconfirm --clean chandome.spec
```

خروجی در `dist\Chandome.exe` ساخته می‌شود.

## ساختار پروژه

```text
src/chandome/
├── core/       محاسبات تقویم، مدل‌ها و تعطیلات آفلاین
├── data/       دریافت و پارس time.ir و کش محلی
├── platform/   یکپارچگی ویندوز: تسکبار، تم، بک‌دراپ و استارت‌آپ
└── ui/         پنجره‌ها، پاپ‌اور، آیکون سینی و هنر برداری
```

## بررسی کیفیت

```powershell
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\ruff.exe format --check .
.\.venv\Scripts\mypy.exe .
.\.venv\Scripts\pytest.exe
```

## مجوز

این پروژه تحت [مجوز MIT](LICENSE) منتشر شده است. فونت [وزیرمتن](https://github.com/rastikerdar/vazirmatn) نیز تحت مجوز SIL OFL 1.1 و متن کامل آن در `resources/fonts/OFL.txt` قرار دارد.

## برنامه‌نویس

**Arian13es** — [github.com/Arian13es](https://github.com/Arian13es)
