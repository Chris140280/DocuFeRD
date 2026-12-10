"""Erzeugt das DocuFeRD-Programmicon (PNG + Multi-Size-ICO).

SPDX-License-Identifier: MIT
Copyright (c) 2025 CHFDev - Christian Franke
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SIZE = 1024


def rounded_rect(draw, box, radius, fill):
    draw.rounded_rectangle(box, radius=radius, fill=fill)


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def build_icon() -> Image.Image:
    s = SIZE
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # Hintergrund: abgerundetes Quadrat mit vertikalem Blau-Verlauf
    margin = 28
    box = (margin, margin, s - margin, s - margin)
    radius = 210
    grad = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    top = (28, 60, 128)
    bottom = (12, 26, 56)
    for y in range(box[1], box[3]):
        t = (y - box[1]) / (box[3] - box[1])
        gd.line([(box[0], y), (box[2], y)], fill=lerp(top, bottom, t) + (255,))
    mask = Image.new("L", (s, s), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle(box, radius=radius, fill=255)
    img.paste(grad, (0, 0), mask)

    # Dezente diagonale Glanzlinie
    shine = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shine)
    sd.polygon([(margin, s * 0.55), (s - margin, s * 0.10),
                (s - margin, s * 0.38), (margin, s * 0.85)],
               fill=(255, 255, 255, 14))
    img = Image.alpha_composite(img, shine)
    d = ImageDraw.Draw(img)

    # Dokument-Blatt
    doc_w, doc_h = s * 0.40, s * 0.56
    dx0 = s / 2 - doc_w / 2 - s * 0.02
    dy0 = s / 2 - doc_h / 2
    dx1, dy1 = dx0 + doc_w, dy0 + doc_h
    fold = s * 0.11

    # Ecke oben rechts gefaltet
    d.polygon([(dx0, dy0), (dx1 - fold, dy0), (dx1, dy0 + fold),
               (dx1, dy1), (dx0, dy1)], fill=(245, 249, 255, 255))
    d.polygon([(dx1 - fold, dy0), (dx1, dy0 + fold), (dx1 - fold, dy0 + fold)],
              fill=(196, 210, 232, 255))

    # Textzeilen auf dem Dokument
    line_x0, line_x1 = dx0 + s * 0.05, dx1 - s * 0.05
    for i, frac in enumerate((0.18, 0.30, 0.42)):
        y = dy0 + doc_h * frac
        width = (line_x1 - line_x0) * (0.62 if i == 1 else 1.0)
        d.rounded_rectangle((line_x0, y, line_x0 + width, y + s * 0.022),
                            radius=s * 0.011, fill=(150, 168, 196, 255))

    # grünes Prüfsiegel mit "e" (E-Rechnung)
    seal_r = s * 0.145
    cx, cy = dx1 - s * 0.02, dy1 - s * 0.02
    d.ellipse((cx - seal_r, cy - seal_r, cx + seal_r, cy + seal_r),
              fill=(63, 185, 80, 255), outline=(20, 90, 40, 255), width=max(2, s // 200))
    font = _load_font(int(seal_r * 1.35))
    d.text((cx, cy), "e", font=font, fill=(255, 255, 255, 255), anchor="mm")

    # Akzentbalken unten (Datenstrom / Sortierung)
    bar_h = s * 0.045
    bar_y = box[3] - s * 0.075
    bar_x0, bar_x1 = box[0] + s * 0.08, box[2] - s * 0.08
    d.rounded_rectangle((bar_x0, bar_y, bar_x1, bar_y + bar_h),
                        radius=bar_h / 2, fill=(47, 129, 247, 255))
    # drei helle Segmente im Balken = sortierte Einträge
    seg_w = (bar_x1 - bar_x0 - 2 * bar_h * 0.9) / 3
    for i in range(3):
        sx0 = bar_x0 + bar_h * 0.45 + i * (seg_w + bar_h * 0.45)
        d.rounded_rectangle((sx0, bar_y + bar_h * 0.22,
                             sx0 + seg_w, bar_y + bar_h * 0.78),
                            radius=bar_h * 0.14, fill=(255, 255, 255, 210))

    # Rahmenlinie
    d.rounded_rectangle(box, radius=radius, outline=(255, 255, 255, 36),
                        width=max(2, s // 180))
    return img


def _load_font(size: int):
    for name in ("segoeuib.ttf", "arialbd.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def main():
    out_dir = Path(__file__).resolve().parent.parent / "assets"
    out_dir.mkdir(exist_ok=True)
    img = build_icon()

    png_path = out_dir / "docuferd_512.png"
    img.resize((512, 512), Image.LANCZOS).save(png_path)
    img.save(out_dir / "docuferd_1024.png")

    ico_sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64),
                 (128, 128), (256, 256)]
    img.resize((256, 256), Image.LANCZOS).save(
        out_dir / "docuferd.ico", format="ICO", sizes=ico_sizes)
    print(f"Icon geschrieben nach {out_dir}")


if __name__ == "__main__":
    main()
