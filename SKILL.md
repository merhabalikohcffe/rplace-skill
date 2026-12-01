---
name: rplace-template-builder
description: >
  Turn a pixel-art template image into a colour-accurate, ordered build plan
  for rplace.live (2000x2000 canvas, 32-colour palette, 10 s cooldown) and
  guide a human through placing it. Use when the user wants to reproduce a
  logo, flag, character or any image on rplace.live, asks how many colours or
  pixels a design needs, or wants a step-by-step placement guide. Triggers
  include "rplace.live", "rplace bot plan", "pixel art template", "tuvalde
  şablon", "rplace'e resim çiz".
---

# rplace.live template builder

Convert an image into an exact build plan for rplace.live, then walk the user
through placing it. The hard part is colour fidelity and ordering, not clicking:
the canvas only accepts 32 fixed colours, so every template has to be snapped
to that palette before anything else makes sense.

## What this skill does and does not do

It reads a template, snaps it to the official palette, computes canvas
coordinates, orders the pixels so the artwork appears in a sensible sequence,
and produces a guide (HTML + CLI) with progress tracking.

A human places the pixels on rplace.live. Do not build or suggest automation
that solves the site's placement captcha, hides automation from Cloudflare,
patches the site's scripts, or bypasses its devtools checks. Those are
anti-bot protections, not missing features, and skipping them gets accounts
and IPs banned. If the user asks for that, say so plainly and offer the
guide workflow instead.

## Facts about the canvas

- Canvas: 2000 x 2000, origin top-left, `index = y * 2000 + x`.
- Palette: 32 colours, indices 0-31 (`palette.json`).
- Cooldown: 10 s per pixel by default, so 1,000 px is roughly 3 hours of
  uninterrupted placing. Always report the ETA.
- The site shows a captcha before a placement; that is the human's step.

## Workflow

1. **Get the template.** Ask for a PNG (transparency supported) and the target
   position. If the user does not know the position, suggest a quiet area and
   let them confirm; never guess a location that would overwrite someone
   else's art.

2. **Analyse before building.**

   ```bash
   python3 scripts/rp.py analyze art.png --x 1200 --y 640
   ```

   Useful flags: `--scale 3` to enlarge tiny source art, `--fit 120x90` to
   shrink oversized images, `--trim` to strip transparent margins, `--order row`
   for scanline order instead of large-colour-first.

   Read the printed stats back to the user: pixel count, ETA, and the colour
   breakdown. If the palette collapsed two colours into one, say which ones and
   suggest a small palette-safe edit.

3. **Check the preview.** Open `plan_preview.png` and confirm the snapped
   result still reads correctly. Mention any colour that shifted noticeably.

4. **Build.** Give the user `guide.html` for a visual, click-to-check flow, or
   print the next batch:

   ```bash
   python3 scripts/rp.py next plan.json --count 10
   python3 scripts/rp.py done plan.json --point 1200,640 --point 1201,640
   python3 scripts/rp.py status plan.json
   ```

   Pace suggestions against the 10 s cooldown. For anything above a few hundred
   pixels, recommend recruiting friends or splitting the design into shifts;
   solo placement of 1,000+ px is a multi-hour job.

5. **Defend.** Once built, tell the user which pixels are most likely to be
   overwritten (edges, high-contrast details) and keep `status` as the source of
   truth if they re-place.

## Output contract

- `plan.json` — `{id, canvas, anchor, size, cooldown_seconds, pixels:[[x,y,index]]}`
- `plan_preview.png` — palette-snapped template with transparency preserved
- `plan.state.json` — placed coordinates
- `guide.html` — self-contained visual guide (localStorage progress + export)

Keep responses short: the plan, the ETA, the colour caveats, the next step.
