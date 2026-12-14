"""Generate an original news card offline; no source imagery or API."""
import io
import math
import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SIZE = (1200, 675)
FONTS = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf",
)


def font(size):
    for candidate in (os.getenv("MIR_CARD_FONT"), *FONTS, "DejaVuSans-Bold.ttf"):
        if not candidate:
            continue
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            pass
    raise RuntimeError("Установите DejaVu Sans или задайте MIR_CARD_FONT.")


def wrap(text, face, width):
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}" if line else word
        if face.getlength(trial) <= width:
            line = trial
            continue
        if line:
            lines.append(line)
            line = ""
        for char in word:
            if line and face.getlength(line + char) > width:
                lines.append(line)
                line = ""
            line += char
    if line:
        lines.append(line)
    return lines


def headline_layout(headline):
    for size in range(83, 33, -2):
        face = font(size)
        lines = wrap(headline, face, 1060)
        step = round(size * 1.21)
        if lines and len(lines) <= 5 and len(lines) * step <= 376:
            return face, lines, step
    raise ValueError("Заголовок не помещается на карточке")


def globe(draw):
    color = (63, 105, 113)
    cx, cy, r = 1040, 214, 244
    draw.ellipse((cx-r, cy-r, cx+r, cy+r), outline=color, width=2)
    for s in (.27, .53, .78):
        draw.ellipse((cx-r*s, cy-r, cx+r*s, cy+r), outline=color, width=2)
    for lat in (-60, -35, -15, 15, 35, 60):
        a = math.radians(lat)
        y, dx = cy+r*math.sin(a), r*math.cos(a)
        draw.arc((cx-dx, y-18, cx+dx, y+18), 6, 174, fill=color, width=2)
    for dx, dy in ((-136, -108), (-47, 28), (68, 87), (-72, 152)):
        x, y = cx+dx, cy+dy
        draw.ellipse((x-5, y-5, x+5, y+5), fill=(168, 251, 218))


def render_card(headline, demo=False):
    image = Image.new("RGB", SIZE, "#101c28")
    draw = ImageDraw.Draw(image)
    for y in range(SIZE[1]):
        t = y / (SIZE[1]-1)
        draw.line((0, y, SIZE[0], y), fill=(int(15+4*t), int(35-13*t), int(46-15*t)))
    globe(draw)
    draw.rounded_rectangle((39, 38, 1161, 637), radius=25, outline="#4d6971", width=2)
    draw.rounded_rectangle((70, 67, 87, 116), radius=6, fill="#a8fbda")
    draw.text((108, 91), "МИР, КОРОТКО", fill="#f3fbf9", font=font(36), anchor="lm")
    draw.line((70, 152, 1130, 152), fill="#759b9b", width=2)
    face, lines, step = headline_layout(headline)
    top = 211 + (350 - len(lines)*step)//2
    # The dark panel separates text from the line art, even for long headlines.
    draw.rounded_rectangle((57, top-22, 1143, top+len(lines)*step+12), radius=18, fill="#12242e")
    for n, line in enumerate(lines):
        draw.text((71, top+n*step), line, font=face, fill="#f3fbf9", anchor="lt")
    draw.line((70, 567, 1130, 567), fill="#759b9b", width=2)
    draw.text((72, 603), "МАКЕТ • ВЫМЫШЛЕННЫЙ ПРИМЕР" if demo else "МИРОВЫЕ НОВОСТИ",
              fill="#a8fbda", font=font(24), anchor="lm")
    draw.text((1128, 602), "●", fill="#a8fbda", font=font(25), anchor="rm")
    output = io.BytesIO()
    image.save(output, "JPEG", quality=91, optimize=True, progressive=False)
    return output.getvalue()


def write_preview(directory, headline, caption, demo=False):
    dest = Path(directory)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "mir-card.jpg").write_bytes(render_card(headline, demo=demo))
    (dest / "mir-caption.txt").write_text(caption + "\n", encoding="utf-8")
