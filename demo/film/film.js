// The film as a pure function of time: draw(t) paints the whole frame. Colours mean something:
// pale is the live system, dark green is the copy, red is the breakpoint and what fails, yellow is where a program stands.
const { S, D, C, R } = window.TIMING;
const PALE = "#E3EADF", INK = "#10241D", GREY = "#6E7F76", LINE = "#B9C6B8", CARD = "#F2F6EF";
const PINE = "#0B2821", CREAM = "#E9F0E4", DIM = "#8FB0A2", EDGE = "#2B5447", DEEP = "#12352C";
const RED = "#E5402A", HOT = "#FF6A52", YEL = "#F6C944";
const cv = document.getElementById("film"), g = cv.getContext("2d");
const photo = (id) => document.getElementById(id);
const M = (s, w = 400) => `${w} ${s}px "IBM Plex Mono"`, G = (s) => `400 ${s}px "League Gothic"`;
const at = (n, x = 0) => S[n] + x;
const cl = (x) => Math.max(0, Math.min(1, x)), mix = (a, b, p) => a + (b - a) * p;
const io = (p) => (p < 0.5 ? 8 * p ** 4 : 1 - (-2 * p + 2) ** 4 / 2), out = (p) => 1 - (1 - p) ** 4, soft = (p) => p * p * (3 - 2 * p);
const E = (t, a, d, e = out) => e(cl((t - a) / d));
const span = (t, a, b, i = 0.25, o = 0.2) => Math.min(soft(cl((t - a) / i)), 1 - soft(cl((t - b + o) / o)));
function txt(s, x, y, f, c, o = {}) {
  if ((o.a ?? 1) <= 0) return 0;
  g.save(); g.globalAlpha *= o.a ?? 1; g.font = f; g.fillStyle = c; g.textAlign = o.al || "left"; g.textBaseline = o.base || "alphabetic";
  if (o.ls) g.letterSpacing = o.ls;
  g.fillText(s, x, y); const w = g.measureText(s).width; g.restore(); return w;
}
function box(x, y, w, h, r, fill, stroke, lw = 2) {
  g.beginPath(); g.roundRect(x, y, w, h, r); if (fill) { g.fillStyle = fill; g.fill(); } if (stroke) { g.strokeStyle = stroke; g.lineWidth = lw; g.stroke(); }
}
function seg(x1, y1, x2, y2, c, w = 3, dash) { g.save(); g.beginPath(); g.setLineDash(dash || []); g.lineCap = dash ? "butt" : "round"; g.moveTo(x1, y1); g.lineTo(x2, y2); g.strokeStyle = c; g.lineWidth = w; g.stroke(); g.restore(); }
function dot(x, y, r, c) { g.beginPath(); g.arc(x, y, r, 0, 7); g.fillStyle = c; g.fill(); }
function alpha(a, f) { if (a <= 0) return; g.save(); g.globalAlpha *= a; f(); g.restore(); }
function clip(y1, y2, f) { if (y2 <= y1) return; g.save(); g.beginPath(); g.rect(0, y1, 1920, y2 - y1); g.clip(); f(); g.restore(); }

// The shop's real checkout, lines 15 to 23 of shop/app.py.
const CODE = [
  "def checkout(db, customer, product):",
  '    discount = db.execute("SELECT discount FROM customers WHERE id = %s", (customer,)).fetchone()[0]',
  '    price = db.execute("SELECT price FROM products WHERE id = %s", (product,)).fetchone()[0]',
  "    total = price * (1 - discount)",
  "    order = db.execute(",
  '        "INSERT INTO orders (customer, product, total) VALUES (%s, %s, %s) RETURNING id",',
  "        (customer, product, total),",
  "    ).fetchone()[0]",
  '    return {"order": order, "total": str(total.quantize(Decimal("0.01")))}',
];
const LY = (n) => 112 + (n - 15) * 57;                    // where a line stands in the pair's own coordinates

// The live system's clock: it stands still between the pause and the resume.
const PAUSE = at("N04", 1.62), GO = at("N04", 4.72), SPLIT = at("N04", 3.3);
const live = (t) => (t < PAUSE ? t : t < GO ? PAUSE : t - (GO - PAUSE));
const V = 250, TOP = -30;
const HER = [at("N01", 4.62) - (LY(20) - TOP) / V, PAUSE - (LY(18) - TOP) / V];
const CROWD = []; for (let i = 0, s = -3; s < 40; i++, s += 0.62 + 0.22 * Math.sin(i * 2.4)) if (HER.every((h) => Math.abs(h - s) > 0.42)) CROWD.push([s, i % 2 ? "ben" : "ada"]);

// Shop and database side by side, 1720 by 640, as they are at the moment `c` of the live clock.
function pair(x, y, k, c, o) {
  const dark = o.dark, ink = dark ? CREAM : INK, grey = dark ? DIM : GREY, card = dark ? DEEP : CARD, edge = dark ? EDGE : LINE;
  g.save(); g.translate(x, y); g.scale(k, k); const H = o.h || 640;
  seg(1200, LY(17), 1300, LY(17), edge, 4);
  box(0, 0, 1200, H, 14, card, edge); box(1300, 0, 420, H, 14, card, edge);
  txt("shop", 150, 50, G(42), ink); txt("database", 1330, 50, G(42), ink);
  if (o.bp) { box(140, LY(18) - 29, 1046, 57, 6, dark ? "rgba(246,201,68,.18)" : "rgba(229,64,42,.10)"); }
  seg(96, 14, 96, H - 14, edge, 2);
  g.save(); g.beginPath(); g.rect(110, 60, 1080, H - 70); g.clip();
  CODE.forEach((l, i) => { txt(String(15 + i), 212, LY(15 + i) + 8, M(22), grey, { al: "right" }); txt(l, 234, LY(15 + i) + 8, M(24, i === 3 && o.bp ? 600 : 400), ink); });
  const fade = g.createLinearGradient(1040, 0, 1186, 0); fade.addColorStop(0, dark ? "rgba(18,53,44,0)" : "rgba(242,246,239,0)"); fade.addColorStop(1, card);
  g.fillStyle = fade; g.fillRect(1040, 78, 146, H - 92); g.restore();
  if (o.bp) { const r = 15 * o.bp; dot(160, LY(18), r, RED); }
  txt("customers", 1330, 118, M(22), grey); txt("discount", 1690, 118, M(22), grey, { al: "right" });
  ["ada", "ben", "mira"].forEach((n, i) => {
    const yy = 176 + i * 58; seg(1330, yy - 38, 1690, yy - 38, edge, 1.5); txt(n, 1330, yy, M(26), ink);
    box(1690 - [40, 62, 40][i], yy - 20, [40, 62, 40][i], 22, 4, o.look ? (dark ? "#3F6B5C" : "#A9BBAC") : edge);
  });
  if (o.look) box(1316, 82, 388, 224, 8, null, RED, 3 * o.look);
  // Orders: down through the code, and across to the database where a line asks it something.
  const go = (s, name, her, nr) => {
    const yy = TOP + V * (c - s); if (yy < TOP || yy > H + 60) return;
    const bad = her && yy > LY(20), a = Math.min(1, (yy - TOP) / 40, (H + 60 - yy) / 40);
    alpha(a, () => {
      const col = bad ? RED : her ? (dark ? YEL : INK) : dark ? DIM : "#8AA093";
      dot(96, yy, her ? 15 : 9, col);
      if (her) txt("mira", 76, yy + 9, M(26, 600), bad ? RED : ink, { al: "right" });
      else txt(name, 78, yy + 7, M(20), grey, { al: "right" });
      for (const n of [16, 17, 20]) { const q = (yy - LY(n)) / V / 0.11; if (q > 0 && q < 2) { const p = q < 1 ? q : 2 - q; dot(mix(1200, 1300, p), LY(17), 6, col); } }
    });
  };
  CROWD.forEach(([s, n]) => go(s, n)); HER.forEach((s) => go(s, "mira", true));
  g.restore();
}
function stream(y, t, c, r = 7, gap = 74, still) { const sh = still ? 31 : (t * 90) % gap; for (let x = -gap; x < 1920 + gap; x += gap) dot(x + sh, y, r, c); }
function machine(x, y, w, h, name, dark) { box(x, y, w, h, 12, dark ? DEEP : CARD, dark ? EDGE : LINE); txt(name, x + 24, y + 46, G(40), dark ? CREAM : INK); }
function typed(s, x, y, f, c, p) { const n = Math.floor(s.length * cl(p)); const w = txt(s.slice(0, n), x, y, f, c); if (p > 0 && p < 1) { g.fillStyle = c; g.fillRect(x + w + 3, y - 22, 12, 27); } }

// Where the live world ends and the copy begins, from the top of the frame.
const TITLE = at("N06", -0.35), DIVE = at("N07", -0.55), BOTH = at("N10", 2.65), LANES = at("N11", -0.55), OPEN = at("N13", -0.3), CHART = at("N14", -0.55), CODEV = at("N16", -0.45), END = at("N17", -0.45);
function divider(t) {
  let y = 1080;
  for (const [a, d, to] of [[SPLIT, 1.05, 540], [DIVE, 0.8, 92], [BOTH, 0.8, 540], [LANES, 0.8, 1080], [OPEN, 0.7, 92], [CHART, 0.8, 1080], [CODEV, 0.7, 92], [END, 0.8, 540]]) y = mix(y, to, E(t, a, d, io));
  return y;
}
function band(t, y) { const a = cl((200 - y) / 60); alpha(a, () => { g.fillStyle = PALE; g.fillRect(0, 0, 560, y); stream(y / 2, t, "#8AA093"); g.fillStyle = PALE; g.fillRect(0, 0, 500, y); txt("LIVE", 120, y / 2 + 17, G(48), INK); txt("still selling", 208, y / 2 + 10, M(26), GREY); }); }

function opening(t, y) {
  if (t > TITLE + 0.3) return;
  const p = E(t, SPLIT, 1.05, io), a = 1 - E(t, TITLE, 0.25, soft), c = live(t), bp = E(t, at("N03", 1.3), 0.35), look = span(t, at("N02", 1.5), at("N03", 0.2)), k = mix(0.96, 0.76, p), h = mix(640, 446, p);
  alpha(a, () => {
    clip(0, y, () => {
      pair(mix(170, 230, p), mix(150, 104, p), k, c, { bp, look, h });
      txt("LIVE", mix(170, 60, p), mix(118, 200, p), G(mix(84, 104, p)), INK);
      alpha(1 - p, () => txt("a shop and its database, on two virtax machines", 296, 112, M(26), GREY));
      alpha(1 - E(t, SPLIT, 0.3), () => {
        const w = E(t, at("N03", 0.1), 0.3);
        alpha(w, () => { txt("$", 170, 850, M(27, 600), RED); typed(`pelquin debug $SHOP /srv/shop/app.py:18 --if "customer == 'mira'" --with $DATABASE`, 200, 850, M(27), INK, (t - at("N03", 0.5)) / 2.6); });
        alpha(E(t, at("N04", -0.2), 0.3), () => txt("Waiting for a request to reach /srv/shop/app.py:18.", 200, 896, M(27), GREY));
        alpha(span(t, at("N01", 4.7), at("N03", 0.05)), () => txt('HTTP 500 {"error": "CheckViolation"}', 170, 850, M(30, 600), RED));
      });
      const still = span(t, PAUSE, GO, 0.15, 0.15);
      alpha(still, () => { const kx = mix(170, 230, p), ky = mix(150, 104, p); box(kx - 14, ky - 14, 1720 * k + 28, h * k + 28, 20, null, INK, 5); });
      alpha(still * (1 - p), () => txt("both stand still", 1821, 118, G(56), INK, { al: "right" }));
      alpha(E(t, at("N05", 0.7), 0.3), () => { txt("her answer", 1580, 250, M(24), GREY); txt("HTTP 500", 1580, 322, G(84), RED); txt("as it always was", 1580, 366, M(24), GREY); });
    });
    clip(y, 1080, () => {
      pair(mix(170, 230, p), mix(150, 612, p), k, PAUSE, { bp: 1, dark: true, h });
      alpha(E(t, SPLIT + 0.5, 0.4), () => txt("COPY", 60, 708, G(104), CREAM));
      alpha(E(t, at("N05", 4.6), 0.3), () => { txt("stands at", 1580, 758, M(24), DIM); txt("line 18", 1580, 830, G(84), YEL); txt("inside her order", 1580, 874, M(24), DIM); });
    });
  });
}
function title(t, y, end) {
  const a0 = end ? END + 0.25 : TITLE + 0.2, a = end ? 1 : 1 - E(t, DIVE + 0.15, 0.45, soft); if (t < a0 || a <= 0) return;
  const p = E(t, a0, 0.6), n = "PELQUIN", f = G(520), cy = end ? 700 : 727;
  const word = (dx, c) => txt(n, 960 + dx, cy, f, c, { al: "center", ls: "8px" });
  alpha(a * p, () => {
    clip(0, y, () => { word(0, INK); if (!end) stream(150, t, "#8AA093"); });
    clip(y, 1080, () => { word(mix(0, 34, E(t, a0 + 0.35, 0.6, io)), CREAM); if (!end) stream(930, t, "#3F6B5C", 7, 74, true); });
  });
  if (end) {
    alpha(E(t, END + 0.8, 0.5), () => { txt("Stop the request. Keep the shop open.", 960, 190, G(74), INK, { al: "center" }); });
    alpha(E(t, at("N17", 1.6), 0.5), () => { txt("pip install git+https://github.com/subheeksh5599/pelquin", 960, 850, M(32), YEL, { al: "center" }); txt("Open source, MIT. Runs on virtax as it is.", 960, 905, M(26), DIM, { al: "center" }); });
  }
}
const ROW = (i) => 236 + i * 66;
function source(from, n, stand, x0 = 120) {   // code in the copy, `stand` is the line where the program is, and may lie between two
  box(x0 - 24, ROW(stand - from) - 45, 1720, 62, 6, "rgba(246,201,68,.17)"); g.fillStyle = YEL; g.fillRect(x0 - 24, ROW(stand - from) - 45, 8, 62);
  for (let i = 0; i < n; i++) { const l = CODE[from - 15 + i].slice(4), on = 1 - cl(Math.abs(stand - from - i)); txt(String(from + i), x0 + 50, ROW(i), M(28), DIM, { al: "right" }); txt(l, x0 + 84, ROW(i), M(28, on > 0.5 ? 600 : 400), on > 0.5 ? CREAM : "#A9C3B7"); }
}
function values(t, x, y, list) { list.forEach(([k, v, a, c], i) => alpha(a, () => { txt(k, x, y + i * 52, M(30), DIM); txt("= " + v, x + 190, y + i * 52, M(30, 600), c || CREAM); })); }
function reason(t, y) {
  const a = span(t, DIVE + 0.42, at("N08", 0.05), 0.3); if (a <= 0) return;
  alpha(a, () => {
    source(16, 4, 18);
    const w = E(t, at("N07", 1.55), 0.35), z = E(t, at("N07", 3.3), 0.35);
    values(t, 170, 566, [["customer", "'mira'", 1], ["product", "'desk'", 1], ["price", "Decimal('220')", 1], ["discount", "Decimal('15')", 1, w > 0.3 ? HOT : CREAM]]);
    alpha(w, () => { const e = txt("220 × (1 − 15)", 1000, 610, G(104), CREAM); txt("= −3080", 1024 + e, 610, G(104), HOT); txt("the database refuses a total below 0", 1003, 656, M(26), DIM); });
    alpha(z, () => { const e = txt("220 × (1 − 0.15)", 1000, 800, G(104), CREAM); txt("= 187", 1024 + e, 800, G(104), YEL); });
  });
}
function fixes(t) {
  const a = span(t, at("N08", -0.12), at("N09", -0.2), 0.2); if (a <= 0) return;
  const F = [["discount = Decimal('0.15')", "187.00", "the right total", YEL, 4.35], ["discount = Decimal('1.5')", "CheckViolation", "fails again, at −110", HOT, 5.5], ["discount = 0", "220.00", "the full price", CREAM, 6.75]];
  alpha(a, () => {
    g.save(); box(120, 420, 420, 210, 12, DEEP, EDGE); txt("the copy", 144, 468, G(42), CREAM); dot(156, 545, 13, RED); txt("line 18", 184, 556, M(32, 600), YEL); txt("mira, desk", 144, 604, M(26), DIM); g.restore();
    F.forEach(([ch, r, why, c, w], i) => {
      const yy = 200 + i * 246, p = E(t, at("N08", 0.15 + i * 0.16), 0.75, io), q = E(t, at("N08", w), 0.35);
      if (p > 0) {
        g.save(); g.beginPath(); g.setLineDash([900 * p, 9999]); g.moveTo(540, 525); g.bezierCurveTo(690, 525, 660, yy + 105, 800, yy + 105); g.strokeStyle = "#4E8371"; g.lineWidth = 4; g.stroke(); g.restore();
        alpha(cl(p * 2 - 1), () => { box(800, yy, 1000, 210, 12, DEEP, q > 0.5 ? c : EDGE, q > 0.5 ? 4 : 2); txt(ch, 834, yy + 52, M(30), CREAM); });
        alpha(q, () => { txt(r, 834, yy + 172, G(112), c); txt(why, 1766, yy + 172, M(28), c === CREAM ? DIM : c, { al: "right" }); });
      }
    });
    alpha(E(t, at("N08", 2.6), 0.4), () => { txt("with the unchanged one,", 120, 690, M(24), DIM); txt("4 copies in 10.2 s", 120, 724, M(24), DIM); });
  });
}
function steps(t) {
  const a = span(t, at("N09", -0.36), BOTH + 0.42, 0.25, 0.2); if (a <= 0) return;
  const f = E(t, at("N09", 0.3), 0.45, io), b = E(t, at("N09", 2.05), 0.55, io), o = E(t, at("N10", 0.9), 0.35, io), pos = 18 + f - b + 0;
  alpha(a, () => {
    alpha(1 - o, () => source(16, 5, pos));
    const total = Math.max(0, E(t, at("N09", 1.0), 0.25) - E(t, at("N09", 2.3), 0.25));
    alpha(1 - o, () => {
      values(t, 170, 640, [["price", "Decimal('220')", 1], ["discount", "Decimal('0.15')", 1], ["total", "Decimal('187.00')", total, YEL]]);
      const s = E(t, at("N09", 0.1), 0.35), back = E(t, at("N09", 2.05), 0.3);
      alpha(s, () => {
        txt("captured before the step", 1000, 606, M(26), DIM);
        [["program", "line 18", 3.25], ["database", "as it was", 3.88]].forEach(([n, v, w], i) => { const q = E(t, at("N09", w), 0.25), x = 1000 + i * 400; box(x, 634, 370, 150, 12, DEEP, q > 0.4 ? YEL : EDGE, q > 0.4 ? 5 : 2); txt(n, x + 26, 684, G(44), CREAM); txt(v, x + 26, 744, M(30, 600), q > 0.4 ? YEL : DIM); });
      });
    });
    alpha(o, () => { txt("(copy) o", 120, 330, M(34, 600), DIM); txt("the function returned {'order': 2, 'total': '187.00'}", 120, 390, M(38, 600), CREAM); alpha(E(t, at("N10", 1.4), 0.3), () => { txt("187.00", 112, 700, G(330), YEL); txt("her order, with the right discount", 122, 770, M(30), DIM); }); });
  });
}
function never(t, y) {
  const a = span(t, BOTH + 0.3, LANES + 0.34, 0.3, 0.25); if (a <= 0) return;
  alpha(a, () => {
    clip(0, y, () => { txt("LIVE", 120, 150, G(104), INK); txt("SELECT count(*) FROM orders WHERE customer = 'mira'", 300, 134, M(32), GREY); alpha(E(t, at("N10", 3.6), 0.3), () => { txt("0", 116, 460, G(330), INK); txt("orders of hers", 270, 452, M(34), INK); }); });
    clip(y, 1080, () => { txt("COPY", 120, 690, G(104), CREAM); txt("{'order': 2, 'total': '187.00'}", 310, 674, M(32), DIM); txt("1", 122, 960, G(270), YEL); txt("order of hers, in a copy that is thrown away.", 270, 952, M(34), CREAM); });
  });
}
function lanes(t) {
  const a = span(t, LANES + 0.32, OPEN + 0.5, 0.3, 0.14); if (a <= 0) return;
  const X0 = 330, X1 = 1790, YS = 360, YD = 700, A = "N11", B = "N12";
  const run = mix(X0, X1, E(t, LANES + 0.4, 2.2, soft)), s1 = E(t, at(A, 3.55), 0.3), d1 = E(t, at(A, 2.8), 0.3), al = E(t, at(B, 0.9), 0.8, io);
  const xs = mix(1330, 1010, al), xd = mix(860, 1010, al), still = E(t, at(B, 1.5), 0.4), w = 90 * still;
  alpha(a, () => {
    alpha(1 - al, () => txt("ONE AFTER THE OTHER", 120, 150, G(84), INK)); alpha(cl(al * 2 - 1), () => txt("AT ONE MOMENT", 120, 150, G(84), INK));
    txt("shop", 120, YS + 14, G(56), INK); txt("database", 120, YD + 14, G(56), INK);
    if (still > 0) { g.fillStyle = "rgba(16,36,29,.10)"; g.fillRect(xs, YS - 90, w, YD - YS + 180); txt("both still", xs + w / 2, YS - 112, M(26), INK, { al: "center", a: still }); }
    for (const [yy, x, q] of [[YS, xs, s1], [YD, xd, d1]]) {
      seg(X0, yy, run, yy, LINE, 10); if (q > 0) seg(X0, yy, Math.min(x, mix(X0, x, q)), yy, PINE, 14);
      alpha(q, () => { box(x - 5, yy - 62, 10, 124, 3, PINE); if (al < 0.05) txt("captured", x, yy + (yy === YS ? -82 : 100), M(28, 600), PINE, { al: "center" }); });
    }
    const arrow = (x1, y1, x2, y2, c, p, dash) => { if (p <= 0) return; const x = mix(x1, x2, p), y = mix(y1, y2, p); seg(x1, y1, x, y, c, 5, dash); if (p < 1) dot(x, y, 10, c); else { const r = Math.atan2(y2 - y1, x2 - x1); g.beginPath(); g.moveTo(x2, y2); g.lineTo(x2 - 24 * Math.cos(r - 0.4), y2 - 24 * Math.sin(r - 0.4)); g.lineTo(x2 - 24 * Math.cos(r + 0.4), y2 - 24 * Math.sin(r + 0.4)); g.fillStyle = c; g.fill(); } };
    arrow(560, YS + 12, 700, YD - 12, GREY, E(t, at(A, 0.7), 0.6, soft)); alpha(E(t, at(A, 0.8), 0.3), () => txt("asks", 610, 540, M(28), GREY, { al: "right" }));
    const bad = E(t, at(A, 4.7), 0.3) * (1 - E(t, at(B, 0.7), 0.4)), cut = E(t, at(B, 4.5), 0.3), col = bad > 0.5 || cut > 0.5 ? RED : GREY;
    if (cut < 0.5) arrow(930, YD - 12, 1100, YS + 12, col, E(t, at(A, 1.4), 0.6, soft));
    else { arrow(930, YD - 12, 930 + 170 * 0.45, mix(YD - 12, YS + 12, 0.45), RED, 1, [16, 10]); }
    alpha(E(t, at(A, 1.5), 0.3) * (1 - cut), () => txt("answers", 1080, 560, M(28), col));
    alpha(cut * 1, () => { const cx = 1028, cy = 528; seg(cx - 18, cy - 18, cx + 18, cy + 18, RED, 7); seg(cx + 18, cy - 18, cx - 18, cy + 18, RED, 7); txt("lost on the way", 1124, 540, M(28, 600), RED); });
    alpha(bad, () => { txt("this copy has the answer", 1360, YS + 74, M(30, 600), RED); txt("this copy has not given it", 960, YD + 100, M(30, 600), RED); });
    const ag = E(t, at(B, 6.0), 0.6, soft); arrow(1360, YD - 12, 1530, YS + 12, PINE, ag); alpha(E(t, at(B, 6.2), 0.3), () => txt("sent again, by TCP", 1512, 560, M(28, 600), PINE));
  });
}
function open(t) {
  const a = span(t, OPEN + 0.25, CHART + 0.75, 0.3, 0.05); if (a <= 0) return;
  const p = E(t, at("N13", 0.95), 0.8, io);
  alpha(a, () => {
    box(120, 330, 560, 330, 14, DEEP, EDGE); txt("shop", 156, 392, G(56), CREAM); txt("a copy", 156, 440, M(28), DIM); dot(172, 570, 13, RED); txt("line 18", 200, 581, M(32, 600), YEL);
    box(1240, 330, 560, 330, 14, DEEP, EDGE); txt("database", 1276, 392, G(56), CREAM); txt("a copy", 1276, 440, M(28), DIM); txt("her transaction", 1276, 540, M(30), CREAM); txt("is still open", 1276, 582, M(30), CREAM);
    seg(680, 495, mix(680, 1240, p), 495, YEL, 7); if (p === 1) { const q = (t * 0.9) % 2; dot(mix(700, 1220, q < 1 ? q : 2 - q), 495, 14, CREAM); }
    alpha(E(t, at("N13", 2.0), 0.4), () => { txt("db = <psycopg.Connection [INTRANS] (host=10.64.0.3 user=postgres database=shop)>", 960, 790, M(30), CREAM, { al: "center" }); txt("as the copied shop shows it", 960, 838, M(26), DIM, { al: "center" }); });
  });
}
function chart(t) {
  const a = span(t, CHART + 0.3, CODEV + 0.48, 0.3, 0.14); if (a <= 0) return;
  const A = "N14", B = "N15", base = 800, H = 540 / 2400, grow = E(t, at(B, 0.1), 1.3, io), n = Math.max(1, Math.floor(100 * E(t, at(A, -0.2), 3.0, soft)));
  alpha(a, () => {
    alpha(1 - E(t, at(B, 0), 0.3), () => {
      const w = txt(String(n), 112, 440, G(360), INK); txt("of 100 copies right", 140 + w, 440, G(90), INK, { a: E(t, at(A, 2.7), 0.35) });
      alpha(E(t, at(A, 4.6), 0.3), () => { const q = txt("72,000", 116, 650, G(150), INK); txt("live requests", 140 + q, 650, M(34), GREY); }); alpha(E(t, at(A, 6.6), 0.3), () => { const q = txt("0", 900, 650, G(150), INK); txt("failed", 924 + q, 650, M(34), GREY); });
    });
    alpha(E(t, at(B, 0.3), 0.4), () => {
      txt("THE SLOWEST LIVE REQUEST OF EACH ROUND", 120, 130, G(74), INK); txt("virtax on GitHub's small computers, 31 December 2026", 120, 176, M(24), GREY);
      const yy = base - 500 * H; seg(120, yy, 1800, yy, INK, 2.5, [12, 10]); txt("half a second", 460, yy - 16, M(26, 600), INK);
    });
    let i = 0;
    R.forEach((r, k) => {
      const x0 = 120 + k * 340, one = k === 1, hi = one ? E(t, at(B, 2.1), 0.3) : 0, oth = !one ? E(t, at(B, 5.45), 0.3) : 0;
      r.ms.forEach((ms, j) => {
        const p = i < n ? 1 : 0, h = mix(14, Math.max(14, ms * H), grow), late = ms >= 500;
        if (p) { g.fillStyle = grow > 0.4 && oth > 0.4 && late ? RED : grow > 0.4 && hi > 0.4 ? "#1D7A58" : PINE; g.globalAlpha = a * (grow > 0.4 && ((hi > 0.4 && !one && oth < 0.4) || (oth > 0.4 && one)) ? 0.35 : 1); g.fillRect(x0 + j * 15.4, base - h, 11, h); g.globalAlpha = a; }
        if (ms === 2381.5) alpha(E(t, at(B, 7.1), 0.25), () => { txt("2.4 s", x0 + j * 15.4 + 26, base - h + 62, G(96), RED); });
        i++;
      });
      alpha(E(t, at(B, 0.8), 0.4), () => { txt(r.cpu.replace(/^AMD |^Intel\(R\) |^INTEL\(R\) | 64-Core Processor$/g, "").replace(/X[eE][oO][nN]\(R\) (PLATINUM )?/, "Xeon ").trim(), x0, base + 42, M(24), INK); txt("20 rounds", x0, base + 76, M(22), GREY); });
    });
    seg(120, base, 1790, base, INK, 2.5);
    alpha(1 - E(t, at(B, 0.3), 0.3), () => txt("shop and database captured together, with customers buying", 120, base + 48, M(26), GREY));
  });
}
const SESSION = [["(copy) try discount = Decimal('0.15') ; discount = Decimal('1.5') ; discount = 0", 1], ["  as it is: raised CheckViolation('new row for relation \"orders\" violates check constraint", 0], ["  discount = Decimal('0.15'): returned {'order': 2, 'total': '187.00'}", 2], ["  discount = Decimal('1.5'): raised CheckViolation('new row for relation \"orders\" violates", 0], ["  discount = 0: returned {'order': 2, 'total': '220.00'}", 0], ["  4 copies, 10.2 s. The copy you are in has not changed.", 0], ["(copy) discount = Decimal('0.15')", 1], ["(copy) n", 1], ["  /srv/shop/app.py, line 19, in checkout", 0], ["       18      total = price * (1 - discount)", 0], ["  ->   19      order = db.execute(", 2], ["     discount = Decimal('0.15')", 0], ["     total = Decimal('187.00')", 2], ["(copy) b", 1]];
function editor(t) {
  const a = span(t, CODEV + 0.3, END + 0.3, 0.35); if (a <= 0) return;
  const x = 140, w = 1640, h = w * (1332 / 2720), y0 = 132, v = E(t, at("N16", 1.85), 0.55, io), q = E(t, at("N16", 4.0), 0.2);
  alpha(a, () => {
    g.save(); g.beginPath(); g.roundRect(x, y0, w, h, 14); g.clip(); g.fillStyle = "#061C17"; g.fillRect(x, y0, w, h);
    SESSION.forEach(([l, c], i) => txt(l, x + 40, y0 + 62 + i * 53, M(28, c ? 600 : 400), c === 1 ? CREAM : c === 2 ? YEL : DIM, { a: E(t, CODEV + 0.45 + i * 0.09, 0.12) }));
    if (v > 0) { const s = x + w * (1 - v); g.drawImage(photo("stop"), 0, 110, 2720, 1332, s, y0, w, h); alpha(q, () => g.drawImage(photo("step"), 0, 110, 2720, 1332, s, y0, w, h)); }
    g.restore(); box(x, y0, w, h, 14, null, EDGE, 3);
    alpha(v, () => txt("VS Code on a Mac, here with the shop in Docker in place of the copy", x, y0 + h + 36, M(22), DIM));
  });
}
function captions(t, y) {
  for (const [a, b, s] of C) { const v = span(t, a - 0.05, b, 0.12, 0.1); if (v > 0) txt(s, 960, 1040, M(32, 500), y > 1040 ? INK : CREAM, { al: "center", a: v }); }
}
window.draw = (t) => {
  const y = divider(t); g.globalAlpha = 1; g.clearRect(0, 0, 1920, 1080);
  g.fillStyle = PALE; g.fillRect(0, 0, 1920, y); g.fillStyle = PINE; g.fillRect(0, y, 1920, 1080 - y);
  opening(t, y); title(t, y, false); title(t, y, true); if (t > DIVE) band(t, y);
  clip(Math.min(y, 1079), 1080, () => { reason(t); fixes(t); steps(t); open(t); editor(t); });
  never(t, y); clip(0, y, () => { lanes(t); chart(t); }); captions(t, y);
};
