"""Unit tests for time.ir HTML parser, bug regressions, and JSON cache."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from chandome.core.models import CalendarDate, DaySnapshot, Occasion
from chandome.data.cache_store import (
    load_cache,
    load_year_calendars,
    save_cache,
    save_year_calendars,
)
from chandome.data.timeir_parser import (
    extract_yearly_action_id,
    merge_day_and_home,
    parse_event_year_payload,
    parse_home_html,
    parse_today_html,
)

_TODAY_SAMPLE = """<!DOCTYPE html>
<html lang="fa" dir="rtl" data-season="autumn">
<body>
<main>
  <p>تاریخ خورشیدی</p>
  <p>1405/09/11</p>
  <p>چهارشنبه - 11 آذر 1405</p>

  <p>تاریخ میلادی</p>
  <p>2026-12-02</p>
  <p>Wednesday - December 02, 2026</p>

  <p>تاریخ قمری</p>
  <p>١٤٤٨/٠٦/٢٢</p>
  <p>الأربعاء - ٢٢ جمادی الثانیه ١٤٤٨</p>

  <p>برج فلکی</p>
  <div>قوس <svg></svg></div>

  <h2>مناسبت‌های امروز</h2>
  <div class="SpecialDayEventList__container">
    <div class="SpecialDayEventListItem__root">
      <div class="SpecialDayEventListItem__title">
        کشته شدن میرزا کوچک خان جنگلی<span>[ ۱۱ آذر 1300 ]</span>
      </div>
    </div>
    <a class="SpecialDayEventListItem__root" href="/event/sample">
      <div class="SpecialDayEventListItem__title">رویداد لینک‌دار<span>[ December 2 ]</span></div>
    </a>
  </div>
  <!-- Regression: __holiday elsewhere in CSS/HTML must NOT mark today a holiday -->
  <style>.CalendarDaysItem__holiday { color: red; }</style>
</main>
</body>
</html>"""


_TODAY_HOLIDAY_SAMPLE = """<!DOCTYPE html>
<html lang="fa" dir="rtl" data-season="spring">
<body>
<main>
  <p>تاریخ خورشیدی</p><p>1405/01/01</p><p>شنبه - 01 فروردین 1405</p>
  <p>تاریخ میلادی</p><p>2026-03-21</p><p>Saturday - March 21, 2026</p>
  <p>تاریخ قمری</p><p>١٤٤٧/١٠/٠١</p><p>السبت - ١ شوال ١٤٤٧</p>
  <p>برج فلکی</p><div>حمل</div>
  <h2>مناسبت‌های امروز</h2>
  <div>
    <div class="Item__root"><div class="Item__title">رویداد عادی</div></div>
    <div class="Item__root Item__root__holiday">
      <div class="Item__title">جشن نوروز<span>[ ۱ فروردین ]</span></div>
    </div>
  </div>
</main>
</body>
</html>"""


_HOME_SAMPLE = """<!DOCTYPE html>
<html lang="fa" dir="rtl" data-season="autumn">
<body>
  <p>تاریخ خورشیدی</p><p>1405/09/11</p><p>چهارشنبه - 11 آذر 1405</p>
  <p>تاریخ میلادی</p><p>2026-12-02</p><p>Wednesday - December 02, 2026</p>
  <p>تاریخ قمری</p><p>١٤٤٨/٠٦/٢٢</p><p>الأربعاء - ٢٢ جمادی الثانیه ١٤٤٨</p>
  <p>برج فلکی</p><div>قوس</div>
    <div class="EventListItem__root">
    <span class="EventListItem__date">11 آذر</span>
    <span class="EventListItem__event">رویداد آذر</span>
  </div>
</body>
</html>"""


class TestTimeIrParser:
    def test_holiday_css_rule_does_not_falsely_mark_normal_day_holiday(self) -> None:
        parsed = parse_today_html(_TODAY_SAMPLE, reference_g=dt.date(2026, 12, 2))
        assert parsed is not None
        assert parsed.jalali == CalendarDate(1405, 9, 11)
        assert parsed.gregorian == CalendarDate(2026, 12, 2)
        assert parsed.hijri == CalendarDate(1448, 6, 22)
        assert parsed.zodiac_name_fa == "قوس"
        assert parsed.season_key == "autumn"
        assert parsed.is_holiday is False
        assert len(parsed.occasions) == 2
        assert parsed.occasions[0].text == "کشته شدن میرزا کوچک خان جنگلی"
        assert parsed.occasions[1].url == "https://www.time.ir/event/sample"

    def test_holiday_occasion_sorted_first_and_marks_day_holiday(self) -> None:
        parsed = parse_today_html(_TODAY_HOLIDAY_SAMPLE, reference_g=dt.date(2026, 3, 21))
        assert parsed is not None
        assert parsed.is_holiday is True
        assert parsed.occasions[0].is_holiday is True
        assert parsed.occasions[0].text == "جشن نوروز"
        assert parsed.occasions[1].is_holiday is False

    def test_parse_home_and_merge(self) -> None:
        today_p = parse_today_html(_TODAY_SAMPLE, dt.date(2026, 12, 2))
        home_p = parse_home_html(_HOME_SAMPLE, dt.date(2026, 12, 2))
        assert today_p is not None
        assert home_p is not None
        snap, month_cal = merge_day_and_home(today_p, home_p, dt.date(2026, 12, 2))
        assert snap.from_api is True
        assert snap.is_holiday is False
        assert snap.occasions[0].text == "کشته شدن میرزا کوچک خان جنگلی"
        assert month_cal is None


class TestCacheStore:
    def test_cache_preserves_occasion_holiday(self, tmp_path: Path) -> None:
        cache_file = tmp_path / "cache.json"
        snap = DaySnapshot(
            jalali=CalendarDate(1405, 1, 1),
            gregorian=CalendarDate(2026, 3, 21),
            hijri=CalendarDate(1447, 10, 1),
            jalali_month_name="فروردین",
            gregorian_month_name_fa="مارس",
            gregorian_month_name_en="March",
            hijri_month_name="شوال",
            weekday_name="شنبه",
            season_key="spring",
            season_name_fa="بهار",
            zodiac_name_fa="حمل",
            is_holiday=True,
            is_friday=False,
            day_of_year=1,
            days_in_year=365,
            days_to_nowruz=0,
            occasions=(
                Occasion("عید نوروز", "https://www.time.ir/nowruz", is_holiday=True),
                Occasion("روز عادی", "", is_holiday=False),
            ),
            from_api=True,
            hijri_from_api=True,
            source_label="time.ir",
        )
        assert save_cache(snap, None, cache_file) is True
        loaded = load_cache(dt.date(2026, 3, 21), cache_file)
        assert loaded is not None
        loaded_snap, _ = loaded
        assert loaded_snap.occasions[0].is_holiday is True
        assert loaded_snap.occasions[1].is_holiday is False
        assert load_cache(dt.date(2026, 3, 22), cache_file) is None


class TestEventYearParserAndCache:
    def test_extract_yearly_action_id_and_parse_multi_month_rsc(self, tmp_path: Path) -> None:
        js_chunk = (
            'e.s(["fetchEventYearlyCalendarAction",0,'
            'createServerReference)("0123456789abcdef0123456789abcdef01234567",'
            't.callServer,void 0,t.findSourceMapURL,"fetchEventYearlyCalendarAction")])'
        )
        assert extract_yearly_action_id(js_chunk) == "0123456789abcdef0123456789abcdef01234567"

        m9_days = [
            {
                "index_in_base1": 30,
                "index_in_base3": 11,
                "enabled": False,
                "is_holiday": False,
                "is_weekend": False,
            }
        ]
        for d in range(1, 31):
            is_fri = (1 + d - 1) % 7 == 6
            m9_days.append(
                {
                    "index_in_base1": d,
                    "index_in_base3": ((11 + d) % 30) + 1,
                    "enabled": True,
                    "is_holiday": is_fri,
                    "is_weekend": is_fri,
                }
            )
        for td in range(1, 5):
            m9_days.append(
                {
                    "index_in_base1": td,
                    "index_in_base3": 10 + td,
                    "enabled": False,
                    "is_holiday": td == 2,
                    "is_weekend": td == 4,
                }
            )

        m10_days = [
            {
                "index_in_base1": 28 + i,
                "index_in_base3": 9 + i,
                "enabled": False,
                "is_holiday": False,
                "is_weekend": False,
            }
            for i in range(3)
        ]
        for d in range(1, 31):
            is_fri = (3 + d - 1) % 7 == 6
            m10_days.append(
                {
                    "index_in_base1": d,
                    "index_in_base3": ((10 + d) % 30) + 1,
                    "enabled": True,
                    "is_holiday": is_fri or d in (2, 16),
                    "is_weekend": is_fri,
                }
            )
        m10_days.extend(
            [
                {
                    "index_in_base1": 1,
                    "index_in_base3": 12,
                    "enabled": False,
                    "is_holiday": False,
                    "is_weekend": False,
                },
                {
                    "index_in_base1": 2,
                    "index_in_base3": 13,
                    "enabled": False,
                    "is_holiday": False,
                    "is_weekend": True,
                },
            ]
        )

        import json

        payload_obj = [
            {
                "calendar_detail_list": [
                    {
                        "base": 0,
                        "month_list": [{"month_index": 9, "month_title": "آذر", "year": 1405}],
                    },
                    {
                        "base": 2,
                        "month_list": [
                            {"month_index": 6, "month_title": "جمادی الثانیه", "year": 1448}
                        ],
                    },
                ],
                "day_list": m9_days,
                "event_list": [],
            },
            {
                "calendar_detail_list": [
                    {
                        "base": 0,
                        "month_list": [{"month_index": 10, "month_title": "دی", "year": 1405}],
                    },
                    {
                        "base": 2,
                        "month_list": [{"month_index": 7, "month_title": "رجب", "year": 1448}],
                    },
                ],
                "day_list": m10_days,
                "event_list": [
                    {
                        "title": "ولادت امام علی (ع) و روز پدر",
                        "jalali_year": 1405,
                        "jalali_month": 10,
                        "jalali_day": 2,
                        "hijri_year": 1448,
                        "hijri_month": 7,
                        "hijri_day": 13,
                        "is_holiday": True,
                        "seo": {"page_url": "/event/100"},
                    },
                    {
                        "title": "مبعث رسول اکرم (ص)",
                        "jalali_year": 1405,
                        "jalali_month": 10,
                        "jalali_day": 16,
                        "hijri_year": 1448,
                        "hijri_month": 7,
                        "hijri_day": 27,
                        "is_holiday": True,
                        "seo": None,
                    },
                ],
            },
        ]
        rsc_raw = json.dumps(payload_obj, ensure_ascii=False)
        html_wrapped = f"<script>self.__next_f.push([1,{json.dumps(rsc_raw)}])</script>"

        parsed = parse_event_year_payload(
            html_wrapped, target_year=1405, today_g=dt.date(2026, 12, 2)
        )
        assert (1405, 9) in parsed
        assert (1405, 10) in parsed

        m10 = parsed[(1405, 10)]
        dey_2 = next(c for c in m10.cells if c.is_current_month and c.jalali.day == 2)
        assert dey_2.is_holiday is True
        assert dey_2.hijri == CalendarDate(1448, 7, 13)
        assert dey_2.occasions[0].text == "ولادت امام علی (ع) و روز پدر"
        assert dey_2.occasions[0].url == "https://www.time.ir/event/100"

        m9 = parsed[(1405, 9)]
        azar_trailing_dey_2 = next(c for c in m9.cells if c.jalali == CalendarDate(1405, 10, 2))
        assert azar_trailing_dey_2.is_holiday is True
        assert any("ولادت امام علی" in o.text for o in azar_trailing_dey_2.occasions)

        cache_file = tmp_path / "cache.json"
        assert save_year_calendars(parsed, cache_file) is True
        reloaded = load_year_calendars(cache_file, today_g=dt.date(2026, 12, 23))
        m9_reloaded = reloaded[(1405, 9)]
        m10_reloaded = reloaded[(1405, 10)]
        old_today = next(c for c in m9_reloaded.cells if c.gregorian == CalendarDate(2026, 12, 2))
        new_today = next(c for c in m10_reloaded.cells if c.gregorian == CalendarDate(2026, 12, 23))
        assert old_today.is_today is False
        assert new_today.is_today is True
        assert any(
            c.is_holiday and c.jalali.day == 16 for c in m10_reloaded.cells if c.is_current_month
        )
