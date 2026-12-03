"""Render the proposed 480×280 startup card (design only, not startup code).

Run from the repository root: QT_QPA_PLATFORM=offscreen python
    tools/design_mockups/splash_proposal.py
"""

from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication

from echo_personal_tool import __version__
from echo_personal_tool.presentation.theme.palettes import get_palette_tokens
from echo_personal_tool.resources.bundled_fonts import ensure_bundled_fonts_loaded, ui_font

ROOT = Path(__file__).resolve().parents[2]


def render() -> Path:
    app = QApplication.instance() or QApplication([])
    ensure_bundled_fonts_loaded()
    tokens = get_palette_tokens("graphite")
    image = QImage(960, 560, QImage.Format.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(2)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor(tokens["line.1"]), 1))
    painter.setBrush(QColor(tokens["surface.1"]))
    painter.drawRoundedRect(QRectF(0.5, 0.5, 479, 279), 12, 12)

    logo = QPixmap(str(ROOT / "src/echo_personal_tool/resources/logo_dark.png"))
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Screen)
    painter.drawPixmap(32, 38, 52, 52, logo.copy(155, 135, 650, 650))
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)

    def text(x: int, y: int, value: str, size: int, token: str, bold: bool = False) -> None:
        font = ui_font(pixel_size=size)
        font.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
        painter.setFont(font)
        painter.setPen(QColor(tokens[token]))
        painter.drawText(x, y, value)

    text(100, 63, "SonoForge", 27, "text.1", True)
    text(101, 87, f"Версия {__version__}  ·  Полная версия", 12, "text.2")
    text(32, 128, "Анализ ультразвуковых исследований", 14, "text.2")
    painter.setPen(QPen(QColor(tokens["line.1"]), 1))
    painter.drawLine(32, 158, 448, 158)
    ring = QRectF(33, 186, 22, 22)
    pen = QPen(QColor(tokens["line.1"]), 2.5)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    painter.drawEllipse(ring)
    pen.setColor(QColor(tokens["accent"]))
    painter.setPen(pen)
    painter.drawArc(ring, 30 * 16, 100 * 16)
    text(70, 202, "Подготовка рабочего пространства…", 14, "text.1")
    text(32, 246, "Рабочая область откроется автоматически", 12, "text.2")
    painter.end()
    output = ROOT / "docs/images/splash-proposal.png"
    output.parent.mkdir(parents=True, exist_ok=True)
    if not image.save(str(output)):
        raise RuntimeError(f"Could not save {output}")
    del app
    return output


if __name__ == "__main__":
    print(render())
