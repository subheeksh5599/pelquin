"""Makes the demo video from a recorded session: python3 demo/video.py demo/pelquin.cast OUT.mp4 [2026-12-31]

The session plays at the speed it had, with nothing cut. Only the title, the closing page and the line of explanation at the
bottom are added. The voice in demo/pelquin.mp4 was mixed in afterwards. Needs ffmpeg, Pillow and the font Menlo, so a Mac.
"""
import json
import os
import re
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

SIZE, COLUMNS, ROWS, RATE = (1920, 1080), 120, 30, 30
MENLO = "/System/Library/Fonts/Menlo.ttc"
MONO, BOLD = ImageFont.truetype(MENLO, 24, 0), ImageFont.truetype(MENLO, 24, 1)
SAYS, BIG, MIDDLE = ImageFont.truetype(MENLO, 30, 0), ImageFont.truetype(MENLO, 88, 1), ImageFont.truetype(MENLO, 34, 0)
WIDE, HIGH, LEFT, TOP = MONO.getlength("M"), 30, 92, 36
BACK, BAR, TEXT, DIM, GREEN, BLUE = "#0f1419", "#1b2530", "#d8dee6", "#7f8b99", "#7fd18b", "#8cc4ff"
# What appears in the session, in this order, and what is explained from then on.
EXPLAINED = [
    ("", "A live shop on one machine, its database on another. Everybody can buy, except mira."),
    ("HTTP 500", "Her order fails. The cause is in the live data, so it does not show on a developer's laptop."),
    ("Getting ready", "Pelquin puts a breakpoint in the running shop, for mira only. The shop is not restarted."),
    ("Waiting for", "Mira tries again, from another terminal."),
    ("A request is there", "Her request reached the line. virtax captures both machines at one moment, and the live ones go on."),
    ("->   18", "This is the copy, stopped inside her request. Her discount is stored as 15. It should be 0.15."),
    ("(copy) try", "Three fixes at once, each in copies of its own, against her real data."),
    ("as it is: raised", "0.15 gives the right total. 1.5 fails too, and 0 charges her too much."),
    ("(copy) discount", "The right value goes into this copy, and the program takes one step."),
    ("(copy) b", "Step back: both machines return to where they were, the database included."),
    ("(copy) n", "Forward again."),
    ("(copy) o", "The rest of the function runs, and the order is written into the copied database."),
    ("the function returned", "The order works in the copy. Leaving removes every copy."),
    ("# What the live shop", "The live shop gave her its own answer. Its database has no order of hers."),
]


def page(lines, says=None):
    image = Image.new("RGB", SIZE, BACK)
    draw = ImageDraw.Draw(image)
    for y, cells in enumerate(lines[-ROWS:]):
        x = 0
        while x < len(cells):
            style, start = cells[x][1], x
            while x < len(cells) and cells[x][1] == style:
                x += 1
            text = "".join(c for c, _ in cells[start:x])
            draw.text((LEFT + start * WIDE, TOP + y * HIGH), text, font=BOLD if style == "1;32" else MONO,
                      fill={"1;32": GREEN, "2": DIM}.get(style, TEXT))
    if says:
        draw.rectangle((0, SIZE[1] - 116, *SIZE), fill=BAR)
        width = draw.textlength(says, font=SAYS)
        if width > SIZE[0] - 40:
            raise SystemExit(f"too long for the screen: {says}")
        draw.text(((SIZE[0] - width) / 2, SIZE[1] - 78), says, font=SAYS, fill=BLUE)
    return image


def card(title, lines):
    image = Image.new("RGB", SIZE, BACK)
    draw = ImageDraw.Draw(image)
    y = (SIZE[1] - 150 - 58 * len(lines)) / 2
    draw.text(((SIZE[0] - draw.textlength(title, font=BIG)) / 2, y), title, font=BIG, fill=GREEN)
    y += 150
    for line in lines:
        width = draw.textlength(line, font=MIDDLE)
        if width > SIZE[0] - 40:
            raise SystemExit(f"too long for the screen: {line}")
        draw.text(((SIZE[0] - width) / 2, y), line, font=MIDDLE, fill=TEXT)
        y += 58
    return image


class Screen:
    """As much of a terminal as the session needs: lines, two styles, and wrapping."""

    def __init__(self):
        self.lines, self.style = [[]], ""

    def write(self, text):
        for part in re.split(r"(\x1b\[[0-9;?]*[A-Za-z]|\r\n|\n|\r)", text):
            if part.startswith("\x1b["):
                self.style = part[2:-1] if part.endswith("m") and part != "\x1b[0m" else ""
            elif part in ("\n", "\r\n"):
                self.lines.append([])
            elif part != "\r":
                for c in part:
                    if len(self.lines[-1]) == COLUMNS:
                        self.lines.append([])
                    self.lines[-1].append((c, self.style))


def main():
    cast, out, day = sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None
    with open(cast) as f:
        _, *events = map(json.loads, f)
    shown = [(card("Pelquin", ["A breakpoint in your live server.", "It stops in a copy, and the live one goes on.", "", "",
                               "What follows is one real session on virtax" + (f", {day}." if day else "."), "It runs at the speed it had, with nothing cut."]), 9.0)]
    screen, todo, says, new = Screen(), list(EXPLAINED), None, ""
    for (at, _, text), following in zip(events, [*events[1:], None]):
        screen.write(text)
        new += text
        while todo and (at_ := new.find(todo[0][0])) >= 0:
            new, says = new[at_ + len(todo[0][0]):], todo.pop(0)[1]
        shown.append((page(screen.lines, says), following[0] - at if following else 7.0))
    if todo:
        raise SystemExit(f"never appeared: {todo[0][0]!r}")
    shown.append((card("Measured on virtax", CLOSING), 14.0))
    ffmpeg = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{SIZE[0]}x{SIZE[1]}", "-r", str(RATE),
                               "-i", "-", "-pix_fmt", "yuv420p", "-c:v", "libx264", "-crf", "20", "-movflags", "+faststart", out], stdin=subprocess.PIPE)
    at = sent = 0
    for image, seconds in shown:
        at += seconds
        frames = round(at * RATE) - sent  # none for a character that was replaced within one frame
        sent += frames
        data = image.tobytes() if frames else b""
        for _ in range(frames):
            ffmpeg.stdin.write(data)
    ffmpeg.stdin.close()
    if ffmpeg.wait():
        raise SystemExit("ffmpeg failed")
    print(f"{out}: {sum(s for _, s in shown):.0f} s, {os.path.getsize(out) / 1e6:.1f} MB")


CLOSING = [
    "Two machines copied at one moment: right in 100 of 100 rounds.",
    "72,000 live requests in those rounds, and none failed.",
    "Some waited: the slowest took 0.4 to 2.4 s on GitHub's small machines.",
    "",
    "Step back, try fixes, stop on error, VS Code or a terminal.",
    "virtax itself is not changed.",
    "",
    "github.com/subheeksh5599/pelquin",
]

if __name__ == "__main__":
    main()
