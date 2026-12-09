"""Procedural Persian geometric vector art (Shamseh, noise grain, app crest, tray day icon)."""

from __future__ import annotations

import math
import random
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
    QTextOption,
)

from chandome.core.calendar_math import to_persian_digits
from chandome.ui.fonts import make_font
from chandome.ui.theme import ThemePalette, lerp_color

_cached_grain: QImage | None = None


def get_glass_grain_texture(size: int = 96) -> QImage:
    """Create and cache a delicate micro-frost highlight texture without muddy specks."""
    global _cached_grain
    if _cached_grain is not None:
        return _cached_grain

    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    rng = random.Random(14050911)
    for y in range(size):
        for x in range(size):
            if rng.random() < 0.28:
                alpha = rng.randint(1, 3)
                img.setPixelColor(x, y, QColor(255, 255, 255, alpha))
    _cached_grain = img
    return img


def build_shamseh_paths(
    center: QPointF,
    outer_r: float,
    inner_r: float,
    points: int = 12,
) -> tuple[QPainterPath, QPainterPath, QPainterPath]:
    """Generate a layered Persian Shamseh (star rosette + interlaced petal ring)."""
    star = QPainterPath()
    petals = QPainterPath()
    inner_star = QPainterPath()

    total = points * 2
    for i in range(total + 1):
        angle = (math.pi * 2.0 * i) / total - (math.pi / 2.0)
        r = outer_r if i % 2 == 0 else inner_r
        pt = QPointF(center.x() + r * math.cos(angle), center.y() + r * math.sin(angle))
        if i == 0:
            star.moveTo(pt)
        else:
            star.lineTo(pt)
    star.closeSubpath()

    mid_r = outer_r * 0.94
    valley_r = inner_r * 0.72
    for i in range(points):
        a0 = (math.pi * 2.0 * i) / points - (math.pi / 2.0)
        a_mid = (math.pi * 2.0 * (i + 0.5)) / points - (math.pi / 2.0)
        a1 = (math.pi * 2.0 * (i + 1)) / points - (math.pi / 2.0)
        p0 = QPointF(center.x() + valley_r * math.cos(a0), center.y() + valley_r * math.sin(a0))
        ctrl = QPointF(center.x() + mid_r * math.cos(a_mid), center.y() + mid_r * math.sin(a_mid))
        p1 = QPointF(center.x() + valley_r * math.cos(a1), center.y() + valley_r * math.sin(a1))
        if i == 0:
            petals.moveTo(p0)
        petals.quadTo(ctrl, p1)
    petals.closeSubpath()

    inner_outer = inner_r * 0.82
    inner_valley = inner_r * 0.50
    for i in range(total + 1):
        angle = (math.pi * 2.0 * i) / total - (math.pi / 2.0) + (math.pi / points)
        r = inner_outer if i % 2 == 0 else inner_valley
        pt = QPointF(center.x() + r * math.cos(angle), center.y() + r * math.sin(angle))
        if i == 0:
            inner_star.moveTo(pt)
        else:
            inner_star.lineTo(pt)
    inner_star.closeSubpath()

    return star, petals, inner_star


def paint_glass_shell(
    painter: QPainter,
    rect: QRectF,
    radius: float,
    palette: ThemePalette,
) -> None:
    """Paint frosted glass fill, subtle grain, top inner sheen, and 1px specular rim."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    shell_rect = rect.adjusted(0.5, 0.5, -0.5, -0.5)
    shell_path = QPainterPath()
    shell_path.addRoundedRect(shell_rect, radius, radius)

    bg_grad = QLinearGradient(shell_rect.topLeft(), shell_rect.bottomRight())
    bg_grad.setColorAt(0.0, palette.glass_top)
    bg_grad.setColorAt(1.0, palette.glass_bottom)
    painter.fillPath(shell_path, bg_grad)

    glow_center = QPointF(shell_rect.right() - 74.0, shell_rect.top() + 54.0)
    glow = QRadialGradient(glow_center, 195.0)
    glow.setColorAt(0.0, palette.accent_glow)
    glow.setColorAt(
        0.55,
        QColor(
            palette.accent_glow.red(), palette.accent_glow.green(), palette.accent_glow.blue(), 24
        ),
    )
    glow.setColorAt(1.0, Qt.GlobalColor.transparent)

    sec_center = QPointF(shell_rect.left() + 62.0, shell_rect.bottom() - 58.0)
    sec_alpha = 28 if palette.is_dark else 18
    sec_glow = QRadialGradient(sec_center, 205.0)
    sec_glow.setColorAt(
        0.0,
        QColor(
            palette.accent_secondary.red(),
            palette.accent_secondary.green(),
            palette.accent_secondary.blue(),
            sec_alpha,
        ),
    )
    sec_glow.setColorAt(1.0, Qt.GlobalColor.transparent)

    painter.save()
    painter.setClipPath(shell_path)
    painter.fillRect(shell_rect, glow)
    painter.fillRect(shell_rect, sec_glow)
    painter.drawTiledPixmap(shell_rect, QPixmap.fromImage(get_glass_grain_texture()))

    wm_star, wm_petals, _ = build_shamseh_paths(
        QPointF(shell_rect.right() - 22.0, shell_rect.top() + 20.0),
        72.0,
        52.0,
        points=12,
    )
    wm_alpha = 18 if palette.is_dark else 13
    painter.setPen(
        QPen(
            QColor(palette.accent.red(), palette.accent.green(), palette.accent.blue(), wm_alpha),
            0.85,
        )
    )
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(wm_petals)
    painter.drawPath(wm_star)

    sheen_pen = QPen(palette.inner_sheen, 1.0)
    painter.setPen(sheen_pen)
    painter.drawLine(
        QPointF(shell_rect.left() + radius, shell_rect.top() + 1.0),
        QPointF(shell_rect.right() - radius, shell_rect.top() + 1.0),
    )
    painter.restore()

    rim_grad = QLinearGradient(shell_rect.topLeft(), shell_rect.bottomLeft())
    rim_grad.setColorAt(0.0, palette.rim_top)
    rim_grad.setColorAt(1.0, palette.rim_bottom)
    painter.setPen(QPen(rim_grad, 1.1))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(shell_path)
    painter.restore()


def paint_shamseh_medallion(
    painter: QPainter,
    center: QPointF,
    radius: float,
    palette: ThemePalette,
    *,
    rotation_deg: float = 0.0,
) -> None:
    """Paint the glowing Persian Shamseh rosette behind the hero Jalali day numeral."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.translate(center)
    painter.rotate(rotation_deg)

    aura = QRadialGradient(QPointF(0.0, 0.0), radius * 1.15)
    aura.setColorAt(0.0, palette.accent_glow)
    aura.setColorAt(0.55, palette.art_fill)
    aura.setColorAt(1.0, Qt.GlobalColor.transparent)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(aura)
    painter.drawEllipse(QPointF(0.0, 0.0), radius * 1.15, radius * 1.15)

    star, petals, inner_star = build_shamseh_paths(
        QPointF(0.0, 0.0), outer_r=radius, inner_r=radius * 0.72, points=12
    )
    painter.setBrush(palette.art_fill)
    painter.setPen(QPen(palette.art_stroke, 1.0))
    painter.drawPath(petals)
    painter.drawPath(star)

    subtle_pen = QPen(
        QColor(
            palette.art_stroke.red(),
            palette.art_stroke.green(),
            palette.art_stroke.blue(),
            max(14, palette.art_stroke.alpha() // 2),
        ),
        0.85,
    )
    painter.setPen(subtle_pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(inner_star)
    painter.drawEllipse(QPointF(0.0, 0.0), radius * 0.62, radius * 0.62)
    painter.restore()


def render_tray_day_icon(
    day_num: int,
    *,
    is_holiday: bool,
    system_light_taskbar: bool,
    accent_color: QColor,
    size: int = 64,
) -> QIcon:
    """Render a razor-sharp taskbar tray icon showing today's Persian day number."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    pad = size * 0.08
    box = QRectF(pad, pad, size - 2 * pad, size - 2 * pad)
    corner = size * 0.24

    if is_holiday:
        bg_top = QColor("#FB7185")
        bg_bot = QColor("#E11D48")
        fg = QColor("#FFFFFF")
        rim = QColor(255, 255, 255, 110)
    elif system_light_taskbar:
        bg_top = accent_color.lighter(115)
        bg_bot = accent_color.darker(115)
        fg = QColor("#FFFFFF")
        rim = QColor(255, 255, 255, 120)
    else:
        bg_top = QColor(34, 41, 56, 245)
        bg_bot = QColor(20, 25, 36, 250)
        fg = QColor("#F8FAFC")
        rim = QColor(accent_color.red(), accent_color.green(), accent_color.blue(), 190)

    grad = QLinearGradient(box.topLeft(), box.bottomRight())
    grad.setColorAt(0.0, bg_top)
    grad.setColorAt(1.0, bg_bot)

    path = QPainterPath()
    path.addRoundedRect(box, corner, corner)
    painter.fillPath(path, grad)
    painter.setPen(QPen(rim, max(1.5, size * 0.05)))
    painter.drawPath(path)

    bar_w = box.width() * 0.42
    bar_h = max(2.0, size * 0.065)
    bar_rect = QRectF(box.center().x() - bar_w / 2.0, box.top() + size * 0.11, bar_w, bar_h)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(
        QColor(255, 255, 255, 180) if is_holiday or system_light_taskbar else accent_color
    )
    painter.drawRoundedRect(bar_rect, bar_h / 2.0, bar_h / 2.0)

    day_str = to_persian_digits(str(day_num))
    px_size = size * (0.48 if len(day_str) == 1 else 0.41)
    font = make_font(px_size, QFont.Weight.ExtraBold)
    painter.setFont(font)
    painter.setPen(fg)
    text_rect = box.adjusted(0.0, size * 0.12, 0.0, 0.0)
    painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, day_str)
    painter.end()

    return QIcon(pixmap)


def draw_brand_crest(painter: QPainter, rect: QRectF) -> None:
    """Paint modern Chandome? emblem: midnight-teal glass squircle + 3D turquoise calendar card."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    s = min(rect.width(), rect.height())
    box = QRectF(rect.center().x() - s / 2.0, rect.center().y() - s / 2.0, s, s).adjusted(
        s * 0.04, s * 0.04, -s * 0.04, -s * 0.04
    )
    outer_path = QPainterPath()
    outer_path.addRoundedRect(box, s * 0.23, s * 0.23)

    bg = QLinearGradient(box.topLeft(), box.bottomRight())
    bg.setColorAt(0.0, QColor("#0B1324"))
    bg.setColorAt(0.55, QColor("#103242"))
    bg.setColorAt(1.0, QColor("#0F766E"))
    painter.fillPath(outer_path, bg)

    aura = QRadialGradient(QPointF(box.center().x(), box.center().y() - s * 0.04), s * 0.52)
    aura.setColorAt(0.0, QColor(45, 212, 191, 90))
    aura.setColorAt(0.65, QColor(13, 148, 136, 26))
    aura.setColorAt(1.0, Qt.GlobalColor.transparent)
    painter.fillPath(outer_path, aura)

    painter.save()
    painter.setClipPath(outer_path)
    star, petals, _ = build_shamseh_paths(box.center(), s * 0.44, s * 0.31, points=8)
    painter.setPen(QPen(QColor(255, 255, 255, 24), max(0.7, s * 0.012)))
    painter.setBrush(QColor(45, 212, 191, 14))
    painter.drawPath(petals)
    painter.drawPath(star)
    painter.restore()

    rim = QLinearGradient(box.topLeft(), box.bottomRight())
    rim.setColorAt(0.0, QColor(255, 255, 255, 115))
    rim.setColorAt(0.5, QColor(94, 234, 212, 75))
    rim.setColorAt(1.0, QColor(15, 118, 110, 120))
    painter.setPen(QPen(rim, max(0.9, s * 0.022)))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(outer_path)

    cw = box.width() * 0.62
    ch = box.height() * 0.59
    cx = box.center().x() - cw / 2.0
    cy = box.center().y() - ch / 2.0 + s * 0.03
    card = QRectF(cx, cy, cw, ch)
    card_rad = cw * 0.19

    shadow_rect = card.translated(0.0, s * 0.032)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(4, 10, 20, 110))
    painter.drawRoundedRect(shadow_rect, card_rad, card_rad)

    card_path = QPainterPath()
    card_path.addRoundedRect(card, card_rad, card_rad)
    body_grad = QLinearGradient(card.topLeft(), card.bottomLeft())
    body_grad.setColorAt(0.0, QColor("#FFFFFF"))
    body_grad.setColorAt(1.0, QColor("#E2E8F0"))
    painter.fillPath(card_path, body_grad)

    hdr_h = ch * 0.30
    painter.save()
    painter.setClipPath(card_path)
    hdr_rect = QRectF(card.left(), card.top(), card.width(), hdr_h)
    hdr_grad = QLinearGradient(hdr_rect.topLeft(), hdr_rect.bottomRight())
    hdr_grad.setColorAt(0.0, QColor("#2DD4BF"))
    hdr_grad.setColorAt(1.0, QColor("#0D9488"))
    painter.fillRect(hdr_rect, hdr_grad)
    painter.restore()

    painter.setPen(QPen(QColor(255, 255, 255, 180), max(0.6, s * 0.012)))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(card_path)

    pin_w = max(2.2, cw * 0.115)
    pin_h = max(3.6, ch * 0.18)
    for frac in (0.30, 0.70):
        px = card.left() + card.width() * frac - pin_w / 2.0
        py = card.top() - pin_h * 0.48
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(15, 23, 42, 70))
        painter.drawEllipse(
            QPointF(px + pin_w / 2.0, card.top() + pin_h * 0.45),
            pin_w * 0.72,
            pin_w * 0.42,
        )
        pin_grad = QLinearGradient(QPointF(px, py), QPointF(px, py + pin_h))
        pin_grad.setColorAt(0.0, QColor("#F8FAFC"))
        pin_grad.setColorAt(1.0, QColor("#94A3B8"))
        painter.setBrush(pin_grad)
        painter.setPen(QPen(QColor(15, 23, 42, 85), max(0.5, s * 0.008)))
        painter.drawRoundedRect(QRectF(px, py, pin_w, pin_h), pin_w / 2.0, pin_w / 2.0)

    inner = QRectF(
        card.left() + cw * 0.15,
        card.top() + hdr_h + ch * 0.13,
        cw * 0.70,
        ch - hdr_h - ch * 0.25,
    )
    cols = 3
    rows = 2
    gap_x = inner.width() * 0.14
    gap_y = inner.height() * 0.20
    tile_w = (inner.width() - (cols - 1) * gap_x) / cols
    tile_h = (inner.height() - (rows - 1) * gap_y) / rows
    tile_rad = min(tile_w, tile_h) * 0.34

    for r in range(rows):
        for c in range(cols):
            tx = inner.left() + c * (tile_w + gap_x)
            ty = inner.top() + r * (tile_h + gap_y)
            t_rect = QRectF(tx, ty, tile_w, tile_h)
            is_active = r == 0 and c == 1
            painter.setPen(Qt.PenStyle.NoPen)
            if is_active:
                act_grad = QLinearGradient(t_rect.topLeft(), t_rect.bottomRight())
                act_grad.setColorAt(0.0, QColor("#FB7185"))
                act_grad.setColorAt(1.0, QColor("#F97316"))
                painter.setBrush(act_grad)
            elif r == 1 and c == 0:
                painter.setBrush(QColor("#FDA4AF"))
            else:
                painter.setBrush(QColor("#CBD5E1"))
            painter.drawRoundedRect(t_rect, tile_rad, tile_rad)

    painter.restore()


def generate_app_assets(icons_dir: Path) -> tuple[Path, Path]:
    """Generate multi-size chandome.ico and chandome.png cleanly from vector art."""
    icons_dir.mkdir(parents=True, exist_ok=True)
    png_path = icons_dir / "chandome.png"
    ico_path = icons_dir / "chandome.ico"

    icon = QIcon()
    for sz in (16, 24, 32, 48, 64, 128, 256):
        pm = QPixmap(sz, sz)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        draw_brand_crest(p, QRectF(0, 0, sz, sz))
        p.end()
        icon.addPixmap(pm)
        if sz == 256:
            pm.save(str(png_path), "PNG")

    sizes = (16, 24, 32, 48, 64, 256)
    png_blobs: list[bytes] = []
    from PySide6.QtCore import QBuffer, QIODevice

    for sz in sizes:
        pm = icon.pixmap(sz, sz)
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        pm.save(buf, "PNG")
        png_blobs.append(bytes(buf.data().data()))
        buf.close()

    header = (
        (0).to_bytes(2, "little") + (1).to_bytes(2, "little") + len(sizes).to_bytes(2, "little")
    )
    offset = 6 + 16 * len(sizes)
    entries: list[bytes] = []
    for sz, blob in zip(sizes, png_blobs, strict=True):
        dim = 0 if sz == 256 else sz
        entry = (
            bytes([dim, dim, 0, 0])
            + (1).to_bytes(2, "little")
            + (32).to_bytes(2, "little")
            + len(blob).to_bytes(4, "little")
            + offset.to_bytes(4, "little")
        )
        entries.append(entry)
        offset += len(blob)

    ico_path.write_bytes(header + b"".join(entries) + b"".join(png_blobs))
    return ico_path, png_path


def draw_rtl_text(
    painter: QPainter,
    rect: QRectF,
    text: str,
    alignment: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
    *,
    word_wrap: bool = False,
) -> None:
    """Draw text with explicit RTL direction and absolute physical edge alignment."""
    opt = QTextOption(alignment | Qt.AlignmentFlag.AlignAbsolute)
    opt.setTextDirection(Qt.LayoutDirection.RightToLeft)
    opt.setWrapMode(QTextOption.WrapMode.WordWrap if word_wrap else QTextOption.WrapMode.NoWrap)
    painter.drawText(rect, text, opt)


def draw_vector_close_icon(
    painter: QPainter, center: QPointF, half_size: float, color: QColor
) -> None:
    """Draw a crisp vector X icon without relying on font glyph coverage."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(color, 1.65)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    painter.drawLine(
        QPointF(center.x() - half_size, center.y() - half_size),
        QPointF(center.x() + half_size, center.y() + half_size),
    )
    painter.drawLine(
        QPointF(center.x() + half_size, center.y() - half_size),
        QPointF(center.x() - half_size, center.y() + half_size),
    )
    painter.restore()


def draw_vector_chevron(
    painter: QPainter,
    center: QPointF,
    half_size: float,
    color: QColor,
    *,
    points_right: bool,
) -> None:
    """Draw a crisp vector chevron arrow centered in a navigation button."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(color, 1.8)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    dx = half_size * 0.55
    path = QPainterPath()
    if points_right:
        path.moveTo(QPointF(center.x() - dx, center.y() - half_size))
        path.lineTo(QPointF(center.x() + dx, center.y()))
        path.lineTo(QPointF(center.x() - dx, center.y() + half_size))
    else:
        path.moveTo(QPointF(center.x() + dx, center.y() - half_size))
        path.lineTo(QPointF(center.x() - dx, center.y()))
        path.lineTo(QPointF(center.x() + dx, center.y() + half_size))
    painter.drawPath(path)
    painter.restore()


def paint_recessed_well(
    painter: QPainter,
    rect: QRectF,
    radius: float,
    palette: ThemePalette,
) -> None:
    """Paint a recessed inset track/container with top-shadow / bottom-highlight bevel."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(palette.surface_well)
    painter.drawRoundedRect(rect, radius, radius)

    rim = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    if palette.is_dark:
        rim.setColorAt(0.0, QColor(0, 0, 0, 58))
        rim.setColorAt(1.0, QColor(255, 255, 255, 20))
    else:
        rim.setColorAt(0.0, QColor(15, 23, 42, 22))
        rim.setColorAt(1.0, QColor(255, 255, 255, 195))

    painter.setPen(QPen(rim, 1.0))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(rect, radius, radius)
    painter.restore()


def paint_elevated_card(
    painter: QPainter,
    rect: QRectF,
    radius: float,
    palette: ThemePalette,
    *,
    hovered: bool = False,
    active: bool = False,
    accent_tint: float = 0.0,
) -> None:
    """Paint an elevated frosted card with soft drop shadow, vertical fill, and specular rim."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    shadow_alpha = 32 if palette.is_dark else 11
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(0, 0, 0, shadow_alpha))
    painter.drawRoundedRect(rect.translated(0.0, 1.5), radius, radius)

    fill_grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    if active:
        active_top = QColor(
            palette.accent.red(),
            palette.accent.green(),
            palette.accent.blue(),
            56 if palette.is_dark else 34,
        )
        fill_grad.setColorAt(0.0, active_top)
        fill_grad.setColorAt(1.0, palette.accent_soft)
    elif hovered:
        fill_grad.setColorAt(0.0, palette.surface_card_hover)
        fill_grad.setColorAt(1.0, palette.surface_card_top)
    else:
        top_col = (
            lerp_color(palette.surface_card_top, palette.accent, accent_tint)
            if accent_tint > 0.0
            else palette.surface_card_top
        )
        fill_grad.setColorAt(0.0, top_col)
        fill_grad.setColorAt(1.0, palette.surface_card)

    border_grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    if active:
        border_grad.setColorAt(0.0, palette.accent)
        border_grad.setColorAt(1.0, palette.accent_secondary)
        pen_w = 1.25
    elif hovered:
        border_grad.setColorAt(
            0.0,
            QColor(palette.accent.red(), palette.accent.green(), palette.accent.blue(), 145),
        )
        border_grad.setColorAt(1.0, palette.surface_border)
        pen_w = 1.05
    else:
        border_grad.setColorAt(0.0, palette.surface_border_top)
        border_grad.setColorAt(1.0, palette.surface_border)
        pen_w = 1.0

    painter.setPen(QPen(border_grad, pen_w))
    painter.setBrush(fill_grad)
    painter.drawRoundedRect(rect, radius, radius)
    painter.restore()


def draw_vector_sync_icon(painter: QPainter, center: QPointF, radius: float, color: QColor) -> None:
    """Draw crisp circular refresh arrows centered at point."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(color, 1.65)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    box = QRectF(center.x() - radius, center.y() - radius, radius * 2.0, radius * 2.0)
    # Two opposite arcs in 1/16th degree units
    painter.drawArc(box, 35 * 16, 130 * 16)
    painter.drawArc(box, 215 * 16, 130 * 16)

    # Top-right arrow tip (end of lower arc near 345 deg)
    a1 = math.radians(-15.0)
    p1 = QPointF(center.x() + radius * math.cos(a1), center.y() - radius * math.sin(a1))
    painter.drawLine(p1, QPointF(p1.x() - 3.2, p1.y() - 0.6))
    painter.drawLine(p1, QPointF(p1.x() - 0.4, p1.y() + 3.2))

    # Bottom-left arrow tip (end of upper arc near 165 deg)
    a2 = math.radians(165.0)
    p2 = QPointF(center.x() + radius * math.cos(a2), center.y() - radius * math.sin(a2))
    painter.drawLine(p2, QPointF(p2.x() + 3.2, p2.y() + 0.6))
    painter.drawLine(p2, QPointF(p2.x() + 0.4, p2.y() - 3.2))
    painter.restore()
