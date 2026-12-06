"""Draw the DMG window background (drag-to-Applications arrow + first-launch steps), 1x and 2x, joined into
background.tiff for Retina screens. Run once after a change; build_app.sh only uses the result.
Usage: .venv/bin/python app/dmg/make_background.py"""
import os, subprocess
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 720, 570                          # window content size (dmg_settings.py uses the same)
BG, CARD, LINE, TXT, DIM, ACC, BLUE = '#f4f5f7', '#ffffff', '#dfe2e7', '#1d2027', '#6b7280', '#d22f8a', '#2f7cf6'
SCR, KEY, WHITE = '#eceef2', '#d9dce2', '#ffffff'   # light: Finder writes icon names in black
FONT = '/System/Library/Fonts/HelveticaNeue.ttc'


def draw(s):
    im = Image.new('RGB', (W * s, H * s), BG); d = ImageDraw.Draw(im)
    f = lambda size, bold=False: ImageFont.truetype(FONT, size * s, index=1 if bold else 0)
    X = lambda v: v * s
    def text(x, y, t, size, col=TXT, bold=False, anchor='la'): d.text((X(x), X(y)), t, fill=col, font=f(size, bold), anchor=anchor)
    def box(x0, y0, x1, y1, fill=CARD, outline=None, r=8, w=1): d.rounded_rectangle((X(x0), X(y0), X(x1), X(y1)), X(r), fill=fill, outline=outline, width=X(w))

    # top: drag the app to Applications (icons sit at (180,115) and (540,115), the help file at (360,210): dmg_settings.py)
    text(W / 2, 26, 'Drag PhraseCraft to Applications', 17, bold=True, anchor='ma')
    y = 115
    d.line((X(270), X(y), X(440), X(y)), fill=ACC, width=X(4))
    d.polygon([(X(452), X(y)), (X(434), X(y - 11)), (X(434), X(y + 11))], fill=ACC)

    # bottom: first launch, three steps
    d.line((X(40), X(290), X(W - 40), X(290)), fill=LINE, width=X(1))
    text(40, 306, 'First launch only', 15, bold=True)
    text(40, 327, 'PhraseCraft is free and not signed by Apple, so macOS blocks it once. Then it opens normally.', 12, DIM)
    cw, gap, top = 200, 20, 356
    steps = [('1', 'Open PhraseCraft.', 'At the warning, click Done.'),
             ('2', 'System Settings ›', 'Privacy & Security.'),
             ('3', 'Click Open Anyway,', 'then your password.')]
    for i, (n, a, b) in enumerate(steps):
        x = 40 + i * (cw + gap)
        box(x, top, x + cw, top + 190, CARD, LINE, 10)
        d.ellipse((X(x + 12), X(top + 12), X(x + 36), X(top + 36)), fill=ACC)
        text(x + 24, top + 24, n, 13, WHITE, True, 'mm')
        text(x + 44, top + 13, a, 12, bold=True); text(x + 44, top + 29, b, 11, DIM)
        mx, my = x + 16, top + 54                                     # small picture of the screen
        box(mx, my, mx + cw - 32, my + 120, SCR, LINE, 8)
        if n == '1':
            d.rounded_rectangle((X(mx + 64), X(my + 12), X(mx + 104), X(my + 52)), X(8), fill=KEY)
            text(mx + 84, my + 32, '!', 18, '#e8a02a', True, 'mm')
            text(mx + 84, my + 60, '"PhraseCraft" Not Opened', 9, TXT, True, 'ma')
            box(mx + 16, my + 86, mx + 76, my + 106, KEY, None, 5); text(mx + 46, my + 96, 'Move to Bin', 8, DIM, anchor='mm')
            box(mx + 92, my + 86, mx + 152, my + 106, BLUE, ACC, 5, 2); text(mx + 122, my + 96, 'Done', 9, WHITE, True, 'mm')
        elif n == '2':
            for j, (lab, on) in enumerate([('Network', 0), ('Notifications', 0), ('Privacy & Security', 1), ('Desktop & Dock', 0)]):
                yy = my + 12 + j * 26
                box(mx + 10, yy, mx + cw - 42, yy + 22, BLUE if on else WHITE, ACC if on else LINE, 5, 2 if on else 1)
                d.rounded_rectangle((X(mx + 16), X(yy + 5), X(mx + 28), X(yy + 17)), X(3), fill='#5b88c7' if not on else '#ffffff')
                text(mx + 36, yy + 11, lab, 9, WHITE if on else DIM, bool(on), 'lm')
        else:
            text(mx + 10, my + 12, 'Security', 9, TXT, True)
            text(mx + 10, my + 30, '"PhraseCraft" was blocked to', 8, DIM); text(mx + 10, my + 42, 'protect your Mac.', 8, DIM)
            box(mx + 70, my + 60, mx + 156, my + 82, BLUE, ACC, 5, 2); text(mx + 113, my + 71, 'Open Anyway', 9, WHITE, True, 'mm')
            box(mx + 10, my + 92, mx + 156, my + 110, WHITE, LINE, 5); text(mx + 18, my + 101, '••••••', 9, DIM, anchor='lm')
    return im


for s, name in ((1, 'bg.png'), (2, 'bg@2x.png')): draw(s).save(os.path.join(HERE, name), dpi=(72 * s, 72 * s))
subprocess.run(['tiffutil', '-cathidpicheck', os.path.join(HERE, 'bg.png'), os.path.join(HERE, 'bg@2x.png'),
                '-out', os.path.join(HERE, 'background.tiff')], check=True, capture_output=True)
os.remove(os.path.join(HERE, 'bg.png')); os.rename(os.path.join(HERE, 'bg@2x.png'), os.path.join(HERE, 'background-preview.png'))
print('background.tiff written')
