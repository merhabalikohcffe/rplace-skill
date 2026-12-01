#!/usr/bin/env python3
"""
rp.py - rplace.live template planner.

Turns a template image into a colour-accurate, ordered build plan for the
rplace.live canvas (2000x2000, 32 colours) and keeps track of what has been
placed. It never talks to the site: a human places the pixels.

Commands:
    analyze   image -> plan.json + preview.png + guide.html
    next      show the next pixels to place
    done      mark pixels as placed (or skipped)
    status    progress summary
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

try:
    import numpy as np
    from PIL import Image
except ImportError:  # pragma: no cover
    sys.exit("Pillow and numpy are required: pip install -r requirements.txt")

HERE = Path(__file__).resolve().parent
DEFAULT_PALETTE = HERE.parent / "palette.json"
MAX_GUIDE_PIXELS = 120_000


# --------------------------------------------------------------------------- #
# palette helpers
# --------------------------------------------------------------------------- #
def load_palette(path: Path | None) -> tuple[dict, np.ndarray, np.ndarray]:
    data = json.loads((path or DEFAULT_PALETTE).read_text(encoding="utf-8"))
    rgb = np.array(
        [[int(c["hex"][i : i + 2], 16) for i in (1, 3, 5)] for c in data["colours"]],
        dtype=np.float64,
    )
    lin = srgb_to_linear(rgb / 255.0)
    return data, rgb, lin


def srgb_to_linear(c: np.ndarray) -> np.ndarray:
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def nearest_indices(rgb_block: np.ndarray, palette_lin: np.ndarray) -> np.ndarray:
    """rgb_block: (h, w, 3) uint8 -> (h, w) palette index."""
    lin = srgb_to_linear(rgb_block.astype(np.float64) / 255.0)
    # weights approximate human sensitivity; keeps greens/reds from washing out
    weights = np.array([2.0, 4.0, 3.0])
    best = np.full(lin.shape[:2], 0, dtype=np.uint8)
    best_d = np.full(lin.shape[:2], np.inf, dtype=np.float64)
    for i in range(palette_lin.shape[0]):
        d = ((lin - palette_lin[i]) ** 2 * weights).sum(axis=2)
        better = d < best_d
        best[better] = i
        best_d[better] = d[better]
    return best


# --------------------------------------------------------------------------- #
# analyze
# --------------------------------------------------------------------------- #
def cmd_analyze(args: argparse.Namespace) -> int:
    palette, palette_rgb, palette_lin = load_palette(args.palette)
    canvas_w, canvas_h = palette.get("canvas", [2000, 2000])

    img = Image.open(args.image).convert("RGBA")
    if args.trim:
        bbox = img.getbbox()
        if bbox:
            img = img.crop(bbox)
    if args.fit:
        img.thumbnail(args.fit, Image.Resampling.NEAREST)
    if args.scale and args.scale > 1:
        img = img.resize(
            (img.width * args.scale, img.height * args.scale),
            Image.Resampling.NEAREST,
        )

    w, h = img.size
    if args.x + w > canvas_w or args.y + h > canvas_h:
        sys.exit(
            f"Template {w}x{h} at ({args.x},{args.y}) does not fit on the "
            f"{canvas_w}x{canvas_h} canvas."
        )

    arr = np.array(img.convert("RGBA"))
    alpha = arr[..., 3]
    rgb = arr[..., :3]

    indices = np.zeros((h, w), dtype=np.uint8)
    block = 128
    for y0 in range(0, h, block):
        y1 = min(h, y0 + block)
        indices[y0:y1] = nearest_indices(rgb[y0:y1], palette_lin)

    pixels: list[list[int]] = []
    for y in range(h):
        for x in range(w):
            if alpha[y, x] >= args.alpha:
                pixels.append([args.x + x, args.y + y, int(indices[y, x])])

    if not pixels:
        sys.exit("Template has no visible pixels (check the alpha channel).")

    if args.order == "color":
        counts: dict[int, int] = {}
        for _, _, c in pixels:
            counts[c] = counts.get(c, 0) + 1
        rank = {c: i for i, c in enumerate(sorted(counts, key=lambda k: -counts[k]))}
        pixels.sort(key=lambda p: (rank[p[2]], p[1], p[0]))
    else:
        pixels.sort(key=lambda p: (p[1], p[0]))

    per_colour: dict[str, int] = {}
    for _, _, c in pixels:
        key = palette["colours"][c]["hex"]
        per_colour[key] = per_colour.get(key, 0) + 1

    digest = hashlib.sha1(
        json.dumps([args.x, args.y, w, h, len(pixels), pixels[:50]]).encode()
    ).hexdigest()[:10]

    plan = {
        "version": 1,
        "id": digest,
        "canvas": [canvas_w, canvas_h],
        "anchor": [args.x, args.y],
        "size": [w, h],
        "cooldown_seconds": palette.get("cooldown_seconds", 10),
        "order": args.order,
        "pixels": pixels,
    }

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(plan, separators=(",", ":")), encoding="utf-8")

    # palette-snapped preview (transparent stays transparent)
    prev = np.zeros((h, w, 4), dtype=np.uint8)
    prev[..., :3] = palette_rgb[indices].astype(np.uint8)
    prev[..., 3] = np.where(alpha >= args.alpha, 255, 0)
    preview_path = out.with_name(out.stem + "_preview.png")
    Image.fromarray(prev, "RGBA").save(preview_path)

    state_path = out.with_name(out.stem + ".state.json")
    if not state_path.exists():
        state_path.write_text(
            json.dumps({"plan": digest, "done": []}), encoding="utf-8"
        )

    print(f"plan      : {out}")
    print(f"preview   : {preview_path}")
    print(f"state     : {state_path}")
    print(f"template  : {w}x{h} at ({args.x},{args.y})")
    print(f"pixels    : {len(pixels):,}")
    eta_min = len(pixels) * plan["cooldown_seconds"] / 60
    print(f"eta       : ~{eta_min:,.0f} min at {plan['cooldown_seconds']}s/pixel")
    print("colours   :")
    for hexv, n in sorted(per_colour.items(), key=lambda kv: -kv[1]):
        name = next(c["name"] for c in palette["colours"] if c["hex"] == hexv)
        print(f"  {hexv}  {n:6,}  {name}")

    if args.guide and len(pixels) <= MAX_GUIDE_PIXELS:
        guide_path = out.with_name("guide.html")
        guide_path.write_text(render_guide(plan, palette), encoding="utf-8")
        print(f"guide     : {guide_path}")
    elif args.guide:
        print(
            f"guide     : skipped ({len(pixels):,} px > {MAX_GUIDE_PIXELS:,}); "
            "use `rp.py next` instead"
        )
    return 0


# --------------------------------------------------------------------------- #
# next / done / status
# --------------------------------------------------------------------------- #
def read_plan(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def state_path_for(plan_path: Path) -> Path:
    return plan_path.with_name(plan_path.stem + ".state.json")


def read_state(path: Path, plan: dict) -> dict:
    if path.exists():
        state = json.loads(path.read_text(encoding="utf-8"))
        if state.get("plan") == plan["id"]:
            return state
    return {"plan": plan["id"], "done": []}


def save_state(path: Path, state: dict) -> None:
    path.write_text(json.dumps(state, separators=(",", ":")), encoding="utf-8")


def cmd_next(args: argparse.Namespace) -> int:
    plan_path = Path(args.plan)
    plan = read_plan(plan_path)
    state = read_state(state_path_for(plan_path), plan)
    done = set(state["done"])
    palette, _, _ = load_palette(args.palette)

    todo = [p for p in plan["pixels"] if f"{p[0]},{p[1]}" not in done]
    if not todo:
        print("Tamamlandı: yerleştirilecek piksel kalmadı.")
        return 0

    for i, (x, y, c) in enumerate(todo[: args.count], 1):
        col = palette["colours"][c]
        print(f"{i:>3}.  x={x:<5} y={y:<5}  {col['hex']}  index={c:<2}  {col['name']}")

    remaining = len(todo)
    eta = remaining * plan["cooldown_seconds"] / 60
    print(
        f"\nkalan: {remaining:,} piksel  |  ~{eta:,.0f} dk "
        f"({plan['cooldown_seconds']}s bekleme)"
    )
    return 0


def parse_points(values: list[str]) -> list[str]:
    out: list[str] = []
    for v in values:
        for part in v.split():
            x, _, y = part.partition(",")
            out.append(f"{int(x)},{int(y)}")
    return out


def cmd_done(args: argparse.Namespace) -> int:
    plan_path = Path(args.plan)
    plan = read_plan(plan_path)
    spath = state_path_for(plan_path)
    state = read_state(spath, plan)
    done = set(state["done"])

    if args.advance:
        todo = [p for p in plan["pixels"] if f"{p[0]},{p[1]}" not in done]
        points = [f"{p[0]},{p[1]}" for p in todo[: args.advance]]
    else:
        points = parse_points(args.points)
        if not points:
            sys.exit("No coordinates given. Use --point x,y or --advance N.")

    done.update(points)
    state["done"] = sorted(
        done, key=lambda s: (int(s.split(",")[1]), int(s.split(",")[0]))
    )
    save_state(spath, state)
    print(f"{len(points)} piksel işaretlendi. toplam: {len(done):,}/{len(plan['pixels']):,}")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    plan_path = Path(args.plan)
    plan = read_plan(plan_path)
    state = read_state(state_path_for(plan_path), plan)
    total = len(plan["pixels"])
    done = len(set(state["done"]))
    pct = 100.0 * done / total if total else 0.0
    bar_len = 24
    filled = int(round(bar_len * done / total)) if total else 0
    print(f"[{'█' * filled}{'·' * (bar_len - filled)}] {pct:5.1f}%  {done:,}/{total:,}")
    return 0


# --------------------------------------------------------------------------- #
# guide.html
# --------------------------------------------------------------------------- #
def render_guide(plan: dict, palette: dict) -> str:
    payload = json.dumps(
        {
            "plan": plan,
            "palette": [
                {"hex": c["hex"], "name": c["name"]} for c in palette["colours"]
            ],
        },
        separators=(",", ":"),
    )
    return """<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>rplace.live rehberi</title>
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; }
  body { margin: 0; font: 14px/1.45 system-ui, sans-serif; background: #12141a; color: #e8ebf2; }
  header { display: flex; gap: 16px; align-items: center; padding: 12px 16px; border-bottom: 1px solid #262b36; flex-wrap: wrap; }
  h1 { font-size: 15px; margin: 0; font-weight: 600; }
  .muted { color: #98a1b3; }
  main { display: grid; grid-template-columns: minmax(0, 1fr) 320px; gap: 16px; padding: 16px; }
  @media (max-width: 860px) { main { grid-template-columns: 1fr; } }
  .stage { background: #0b0d12; border: 1px solid #262b36; border-radius: 10px; padding: 10px; overflow: auto; }
  canvas { image-rendering: pixelated; display: block; margin: auto; }
  aside { display: flex; flex-direction: column; gap: 12px; }
  .card { background: #171b23; border: 1px solid #262b36; border-radius: 10px; padding: 12px; }
  .next { display: flex; align-items: center; gap: 12px; }
  .swatch { width: 44px; height: 44px; border-radius: 8px; border: 1px solid #3a4152; }
  .coord { font: 600 20px/1.2 ui-monospace, monospace; }
  button { background: #2f6fed; color: #fff; border: 0; border-radius: 8px; padding: 9px 12px; font: inherit; cursor: pointer; }
  button.ghost { background: #232936; color: #cfd6e4; }
  button:disabled { opacity: .45; cursor: default; }
  ol { margin: 0; padding-left: 0; list-style: none; display: grid; gap: 6px; }
  li { display: flex; gap: 8px; align-items: center; font: 12px/1.3 ui-monospace, monospace; }
  li i { width: 14px; height: 14px; border-radius: 3px; border: 1px solid #3a4152; flex: none; }
  .bar { height: 8px; background: #232936; border-radius: 99px; overflow: hidden; }
  .bar span { display: block; height: 100%; background: #2f6fed; width: 0; }
  .row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
</style>
</head>
<body>
<header>
  <h1>rplace.live inşa rehberi</h1>
  <span class="muted" id="meta"></span>
  <div class="row" style="margin-left:auto">
    <button class="ghost" id="export">Durumu indir</button>
    <button class="ghost" id="reset">Sıfırla</button>
  </div>
</header>
<main>
  <div class="stage"><canvas id="cv"></canvas></div>
  <aside>
    <div class="card">
      <div class="muted" style="margin-bottom:8px">Sıradaki piksel</div>
      <div class="next">
        <div class="swatch" id="sw"></div>
        <div>
          <div class="coord" id="xy">–</div>
          <div class="muted" id="cname"></div>
        </div>
      </div>
      <div class="row" style="margin-top:12px">
        <button id="ok">Yerleştirdim</button>
        <button class="ghost" id="skip">Atla</button>
      </div>
    </div>
    <div class="card">
      <div class="row" style="justify-content:space-between">
        <span class="muted">İlerleme</span><span id="pct">0%</span>
      </div>
      <div class="bar" style="margin:8px 0 10px"><span id="fill"></span></div>
      <div class="muted" id="counts"></div>
    </div>
    <div class="card">
      <div class="muted" style="margin-bottom:8px">Sonraki 12</div>
      <ol id="queue"></ol>
    </div>
  </aside>
</main>
<script id="data" type="application/json">__PAYLOAD__</script>
<script>
const {plan, palette} = JSON.parse(document.getElementById('data').textContent);
const KEY = 'rp-guide-' + plan.id;
let done = new Set(JSON.parse(localStorage.getItem(KEY) || '[]'));
const pixels = plan.pixels;

const cv = document.getElementById('cv');
const ctx = cv.getContext('2d');
const [ax, ay] = plan.anchor;
const [w, h] = plan.size;
const px = 4; // template pixel size on screen, adjusted below
const scale = Math.max(2, Math.min(12, Math.floor(900 / Math.max(w, h))));
cv.width = w * scale; cv.height = h * scale;

const hit = new Map();
for (const [x, y, c] of pixels) hit.set((x - ax) + ',' + (y - ay), c);

function draw() {
  ctx.fillStyle = '#0b0d12';
  ctx.fillRect(0, 0, cv.width, cv.height);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const c = hit.get(x + ',' + y);
      if (c === undefined) continue;
      ctx.fillStyle = done.has((x + ax) + ',' + (y + ay)) ? '#3a4152' : palette[c].hex;
      ctx.fillRect(x * scale, y * scale, scale, scale);
    }
  }
  const n = nextPixels(1)[0];
  if (n) {
    ctx.strokeStyle = '#fff';
    ctx.lineWidth = Math.max(2, scale / 2);
    ctx.strokeRect((n[0] - ax) * scale, (n[1] - ay) * scale, scale, scale);
  }
}

function nextPixels(n) {
  const out = [];
  for (const p of pixels) {
    if (!done.has(p[0] + ',' + p[1])) out.push(p);
    if (out.length >= n) break;
  }
  return out;
}

function render() {
  draw();
  const total = pixels.length, d = done.size;
  const pct = total ? (100 * d / total) : 0;
  document.getElementById('pct').textContent = pct.toFixed(1) + '%';
  document.getElementById('fill').style.width = pct + '%';
  document.getElementById('counts').textContent = d.toLocaleString('tr-TR') + ' / ' + total.toLocaleString('tr-TR') + ' piksel';
  const n = nextPixels(1)[0];
  if (n) {
    const c = palette[n[2]];
    document.getElementById('sw').style.background = c.hex;
    document.getElementById('xy').textContent = 'x=' + n[0] + '  y=' + n[1] + '  (' + c.hex + ')';
    document.getElementById('cname').textContent = c.name + ' · index ' + n[2];
  } else {
    document.getElementById('sw').style.background = 'transparent';
    document.getElementById('xy').textContent = 'Bitti';
    document.getElementById('cname').textContent = '';
  }
  const q = document.getElementById('queue');
  q.innerHTML = '';
  for (const p of nextPixels(12)) {
    const li = document.createElement('li');
    const i = document.createElement('i');
    i.style.background = palette[p[2]].hex;
    li.append(i, document.createTextNode('x=' + p[0] + ' y=' + p[1] + '  ' + palette[p[2]].hex));
    q.append(li);
  }
}

function save() { localStorage.setItem(KEY, JSON.stringify([...done])); }
function complete(advance) {
  const n = nextPixels(1)[0];
  if (!n) return;
  done.add(n[0] + ',' + n[1]);
  save(); render();
}
document.getElementById('ok').onclick = () => complete();
document.getElementById('skip').onclick = () => complete();
cv.onclick = (e) => {
  const r = cv.getBoundingClientRect();
  const x = Math.floor((e.clientX - r.left) / scale) + ax;
  const y = Math.floor((e.clientY - r.top) / scale) + ay;
  if (hit.has((x - ax) + ',' + (y - ay))) { done.add(x + ',' + y); save(); render(); }
};
document.getElementById('reset').onclick = () => {
  if (confirm('İlerleme silinsin mi?')) { done = new Set(); save(); render(); }
};
document.getElementById('export').onclick = () => {
  const blob = new Blob([JSON.stringify({plan: plan.id, done: [...done]}, null, 0)], {type: 'application/json'});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'state.json';
  a.click();
};
document.addEventListener('keydown', (e) => {
  if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); complete(); }
});
document.getElementById('meta').textContent =
  plan.size[0] + '×' + plan.size[1] + ' @ (' + ax + ',' + ay + ') · ' +
  plan.cooldown_seconds + ' sn/piksel';
render();
</script>
</body>
</html>
""".replace("__PAYLOAD__", payload)


# --------------------------------------------------------------------------- #
# cli
# --------------------------------------------------------------------------- #
def main() -> int:
    ap = argparse.ArgumentParser(prog="rp.py", description=__doc__)
    ap.add_argument("--palette", type=Path, help="palette.json (default: bundled)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("analyze", help="image -> plan + preview + guide")
    a.add_argument("image", type=Path)
    a.add_argument("--x", type=int, required=True, help="left edge on the canvas")
    a.add_argument("--y", type=int, required=True, help="top edge on the canvas")
    a.add_argument("--scale", type=int, default=1, help="integer upscale before snapping")
    a.add_argument("--fit", type=lambda s: tuple(int(v) for v in s.lower().split("x")),
                   help="shrink to fit, e.g. 120x90 (aspect preserved)")
    a.add_argument("--trim", action="store_true", help="crop transparent margins")
    a.add_argument("--alpha", type=int, default=128, help="alpha threshold (default 128)")
    a.add_argument("--order", choices=["row", "color"], default="color",
                   help="build order: big colour areas first (color) or scanlines (row)")
    a.add_argument("--out", default="plan.json")
    a.add_argument("--guide", action="store_true", default=True)
    a.add_argument("--no-guide", dest="guide", action="store_false")
    a.set_defaults(func=cmd_analyze)

    n = sub.add_parser("next", help="show the next pixels")
    n.add_argument("plan", type=Path)
    n.add_argument("--count", type=int, default=10)
    n.set_defaults(func=cmd_next)

    d = sub.add_parser("done", help="mark pixels as placed")
    d.add_argument("plan", type=Path)
    d.add_argument("--point", dest="points", action="append", default=[],
                   help="x,y (repeatable)")
    d.add_argument("--advance", type=int, default=0, help="mark the first N pixels done")
    d.set_defaults(func=cmd_done)

    s = sub.add_parser("status", help="progress")
    s.add_argument("plan", type=Path)
    s.set_defaults(func=cmd_status)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
