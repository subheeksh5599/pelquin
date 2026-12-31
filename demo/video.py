"""Makes demo/session.mp4 from what tests/record_demo.py recorded: python3 demo/video.py OUT.mp4 [VOICE.wav]

It opens with two parts of the animation in demo/pelquin.mp4, with their own sound. VOICE.wav begins with the recording's title.

The terminal and the VS Code window play at the speed they had. Only VS Code's start is left out. The title, the closing page,
the line of explanation and the strip about the other customers are drawn; the strip's numbers are recorded ones, in
demo/recording/orders.jsonl. Needs ffmpeg, Pillow and the font Menlo, so a Mac.
"""
import json
import os
import re
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.realpath(__file__))
SIZE, COLUMNS, ROWS, RATE = (1920, 1080), 120, 28, 30
MENLO = "/System/Library/Fonts/Menlo.ttc"
MONO, BOLD = ImageFont.truetype(MENLO, 24, 0), ImageFont.truetype(MENLO, 24, 1)
SAYS, BIG, MIDDLE, SMALL = (ImageFont.truetype(MENLO, size, face) for size, face in ((30, 0), (88, 1), (34, 0), (21, 0)))
WIDE, HIGH, LEFT, TOP = MONO.getlength("M"), 30, 92, 22
STRIP, FOOT = 880, 972  # where the strip and the line of explanation begin
BACK, BAR, TEXT, DIM, GREEN, BLUE, AMBER = "#0f1419", "#1b2530", "#d8dee6", "#8a96a4", "#7fd18b", "#8cc4ff", "#e8b45a"
OPENING = [(0, 37.0, 0), (63.2, 84.0, 0.3)]  # seconds of the animation: from, to, and how long the first picture stands, over the end of a change of scene
TITLE, HOLD, CLOSING = 4.0, 2.5, 18.0  # seconds: the title, the end of the terminal session, the closing page
SKIP, CROP = 10.0, 48  # seconds of VS Code's start, and pixels of its menu, that are left out
# What appears in the session, in this order, and what is explained from then on.
TERMINAL = [
    ("", "A live shop on one machine, its database on another. Everybody can buy, except mira."),
    ("HTTP 500", "Her order fails. The cause is in the live data, not on a developer's laptop."),
    ("Getting ready", "Pelquin sets a breakpoint in the running shop, for mira only. Nothing is restarted."),
    ("A request is there", "Her request is there. virtax captures both machines at one moment, and they go on."),
    ("->   18", "The copy, stopped inside her request. Her discount is stored as 15. It should be 0.15."),
    ("(copy) try", "Three fixes at once, each in copies of its own, against her real data."),
    ("as it is: raised", "0.15 gives the right total. 1.5 fails too, and 0 charges her too much."),
    ("(copy) discount", "The right value goes into this copy."),
    ("(copy) n", "One step, and the total is right: 187.00."),
    ("(copy) b", "Step back: both machines return to where they were, the database included."),
    ("(copy) n", "Forward again."),
    ("(copy) o", "The rest of the function runs, and the order is written into the copied database."),
    ("the function returned", "The order works in the copy. Leaving removes every copy."),
    ("# What the live shop", "The live shop gave her its own answer. Its database has no order of hers."),
]
WINDOW = {  # by the names in marks.json
    "": "The same in VS Code, with the same two live machines.",
    "stopped": "Another order of mira's stops in a copy. Her discount is corrected in the window.",
    "step over": "One step, and the total is right: 187.00.",
    "step back": "Step back: line 18 again, and the total is gone.",
    "step over again": "Forward again.",
    "step out": "Her order goes through, in the copy.",
}


def middle(draw, y, text, font, fill):
    width = draw.textlength(text, font=font)
    if width > SIZE[0] - 40:
        raise SystemExit(f"too long for the screen: {text}")
    draw.text(((SIZE[0] - width) / 2, y), text, font=font, fill=fill)


class Orders:
    """The strip: what the other customers saw, second by second."""

    def __init__(self, seconds, ahead):
        self.seconds = [(s["at"] + 1 - ahead, s) for s in seconds]  # when it was over, on the clock of the recording

    def draw(self, draw, now):
        over = [s for end, s in self.seconds if end <= now]
        draw.rectangle((0, STRIP, SIZE[0], FOOT), fill="#141c24")
        draw.text((LEFT, STRIP + 14), "OTHER CUSTOMERS, 20 ORDERS A SECOND", font=SMALL, fill=DIM)
        draw.text((LEFT, STRIP + 48), f"{sum(s['answered'] for s in over):>5} answered   {sum(s['failed'] for s in over)} failed", font=MONO, fill=GREEN)
        right, base = SIZE[0] - LEFT, FOOT - 10
        draw.text((730, STRIP + 14), "SLOWEST, EACH SECOND", font=SMALL, fill=DIM)
        draw.text((730, STRIP + 48), f"{over[-1]['slowest_ms']:>4} ms", font=MONO, fill=AMBER if over[-1]["slowest_ms"] >= 100 else TEXT)
        for i, s in enumerate(reversed(over[-80:])):
            x, high = right - i * 10, max(2, s["slowest_ms"] * 70 / 1000)
            draw.rectangle((x - 7, base - high, x, base), fill=AMBER if s["slowest_ms"] >= 100 else GREEN)


def foot(image, says, orders, now):
    draw = ImageDraw.Draw(image)
    orders.draw(draw, now)
    draw.rectangle((0, FOOT, *SIZE), fill=BAR)
    middle(draw, FOOT + 36, says, SAYS, BLUE)
    return image


def page(lines):
    image = Image.new("RGB", SIZE, BACK)
    draw = ImageDraw.Draw(image)
    for y, cells in enumerate(lines[-ROWS:]):
        x = 0
        while x < len(cells):
            style, start = cells[x][1], x
            while x < len(cells) and cells[x][1] == style:
                x += 1
            draw.text((LEFT + start * WIDE, TOP + y * HIGH), "".join(c for c, _ in cells[start:x]), font=BOLD if style == "1;32" else MONO,
                      fill={"1;32": GREEN, "2": DIM}.get(style, TEXT))
    return image


def card(title, lines):
    image = Image.new("RGB", SIZE, BACK)
    draw = ImageDraw.Draw(image)
    y = (SIZE[1] - 150 - 58 * len(lines)) / 2
    middle(draw, y, title, BIG, GREEN)
    for n, line in enumerate(lines):
        middle(draw, y + 150 + 58 * n, line, MIDDLE, TEXT)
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


def terminal(events, began, orders):
    screen, todo, says, new, base, drawn = Screen(), list(TERMINAL), "", "", None, None
    for frame in range(round((events[-1][0] + HOLD) * RATE)):
        t, changed = frame / RATE, base is None
        while events and events[0][0] <= t:
            text = events.pop(0)[2]
            screen.write(text)
            new, changed = new + text, True
            while todo and (at := new.find(todo[0][0])) >= 0:
                new, says = new[at + len(todo[0][0]):], todo.pop(0)[1]
        if changed:
            base = page(screen.lines)
        if changed or frame % 6 == 0:
            drawn = foot(base.copy(), says, orders, began + t).tobytes()
        yield drawn
    if todo:
        raise SystemExit(f"never appeared: {todo[0][0]!r}")


def window(marks, orders):
    film = subprocess.Popen(["ffmpeg", "-v", "error", "-ss", str(SKIP), "-i", f"{HERE}/recording/window.mp4", "-vf", f"crop=1920:{STRIP}:0:{CROP}",
                             "-r", "10", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    frame = 0
    while len(data := film.stdout.read(1920 * STRIP * 3)) == 1920 * STRIP * 3:
        now = marks["began"] + SKIP + frame / 10
        says = WINDOW[next((s["name"] for s in reversed(marks["steps"]) if s["at"] <= now), "")]
        image = Image.new("RGB", SIZE, BACK)
        image.paste(Image.frombytes("RGB", (1920, STRIP), data), (0, 0))
        yield from [foot(image, says, orders, now).tobytes()] * (RATE // 10)
        frame += 1
    if film.wait():
        raise SystemExit("ffmpeg could not read the window")


def open_with_the_animation(out):
    """Puts the parts of the animation in front of the video, and says how many frames they are."""
    parts, names = "", ""
    for n, (start, end, stands) in enumerate(OPENING):
        parts += f"[0:v]trim={start + stands}:{end},setpts=PTS-STARTPTS,tpad=start_mode=clone:start_duration={stands},fps={RATE},format=yuv420p,setsar=1[v{n}];"
        parts += f"[0:a]atrim={start}:{end},asetpts=PTS-STARTPTS,afade=t=in:d=0.02,afade=t=out:st={end - start - 0.15}:d=0.15[a{n}];"
        names += f"[v{n}][a{n}]"
    parts += f"[1:v]setsar=1,format=yuv420p[v];[1:a]aresample=48000[a];{names}[v][a]concat=n={len(OPENING) + 1}:v=1:a=1[picture][sound]"
    os.rename(out, out + ".recording.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", f"{HERE}/pelquin.mp4", "-i", out + ".recording.mp4", "-filter_complex", parts, "-map", "[picture]", "-map", "[sound]",
                    "-c:v", "libx264", "-crf", "19", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out], check=True)
    os.remove(out + ".recording.mp4")
    return round(sum(end - start for start, end, _ in OPENING) * RATE)


def main():
    out, voice = sys.argv[1], sys.argv[2:3]
    with open(f"{HERE}/recording/marks.json") as f:
        marks = json.load(f)
    with open(f"{HERE}/recording/orders.jsonl") as f:
        seconds = [json.loads(line) for line in f]
    with open(f"{HERE}/session.cast") as f:
        _, *events = map(json.loads, f)
    orders = Orders(seconds, marks["client_clock_ahead_s"])
    title = card("Now the real thing", ["Recorded on virtax, 31 December 2026.", "It runs at the speed it had. Only VS Code's start is left out."])
    closing = card("While that ran", [f"{sum(s['answered'] for s in seconds):,} orders of other customers were answered, and none failed.",
                                      f"The slowest took {max(s['slowest_ms'] for s in seconds)} ms.", "", *CLOSES])
    if any(s["failed"] for s in seconds):
        raise SystemExit("an order failed, so the closing page is wrong")
    ffmpeg = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "1920x1080", "-r", str(RATE), "-i", "-",
                               *(["-i", voice[0], "-c:a", "aac", "-b:a", "160k"] if voice else []), "-pix_fmt", "yuv420p", "-c:v", "libx264", "-crf", "20",
                               "-movflags", "+faststart", out], stdin=subprocess.PIPE)
    sent = 0
    for name, frames in (("title", [title.tobytes()] * round(TITLE * RATE)), ("terminal", terminal(events, marks["terminal_began"], orders)),
                         ("window", window(marks["window"], orders)), ("closing", [closing.tobytes()] * round(CLOSING * RATE))):
        print(f"{sent / RATE:6.1f} s  {name}")
        for data in frames:
            ffmpeg.stdin.write(data)
            sent += 1
    ffmpeg.stdin.close()
    if ffmpeg.wait():
        raise SystemExit("ffmpeg failed")
    if voice:
        sent += open_with_the_animation(out)
    print(f"{sent / RATE:6.1f} s  the end; {os.path.getsize(out) / 1e6:.1f} MB")


CLOSES = [
    "In seven full test runs: two machines copied together, right 140 of 140 times.",
    "104,000 live requests in those rounds, and none failed.",
    "Some waited: at worst 0.4 to 2.4 s in a run, on GitHub's small machines.",
    "",
    "github.com/subheeksh5599/pelquin",
]

if __name__ == "__main__":
    main()
