# BUILD-REPORT — news-image-20261129 v2 ("The World", entry 2)

## Goal
Beat v1 (dev rate 0.975944, outside top 200) and match the winning pattern from
the dev leaderboard: 40-50 dated stories, 10-15 regions, correct headline
numbers. Target: rank 1 (dev rate 0.990783).

## What changed vs v1
- Spain headline corrected: v1 said 178 projected seats; v2 says the real
  result, Spain's right (PP + Vox) wins **186 of 350**, Sánchez concedes.
- Stories: v1 had 10 briefs; v2 has **49 stories** (lead + 48 briefs).
- Coverage: v1 had 8 map pins; v2 has **19 coverage zones**, all used.
- Number strip widened to 8 figures (186/350, 1,246, M6.7, M5.0, $13.1bn,
  60+, 6,000+, >50%).

## Verification (independent, parent-run, 1 Dec 05:45 WIB)
- entry.png: 1024x1024 RGB, **211,452 bytes** (limit 1 MiB). SHA256
  8b71cef8cfe962f1f39e7a68d60ee3f3ebc6131b3901ac3f30a5005a1664a28a.
- Visually inspected: masthead THE WORLD, date SUNDAY 29 NOVEMBER 2026,
  Spain lead 186/350 with majority panel (176 needed), 48-brief grid in 3
  columns, schematic world map with 19 numbered zone pins, Day File, and the
  OFFICIAL / CONFIRMED / REPORTED / CLAIM legend. Legible.
- entry.png.b64 decodes byte-identically to entry.png (281,937 bytes, single
  canonical base64 line, valid PNG magic).
- content.py asserts: 48 briefs, 49 unique story keys, all 19 zones covered.
- verify.py (builder's): **PASS, exit 0** after regenerating entry.png.b64.
- main.ts decodes entry.png.b64 and writes entry.png to MAKEFUN_OUTPUT_DIR.
- README.md: 3 live make.fun badges (competition + rank + reward) for
  jihoonbaee/news-image-20261129-v2. LICENSE: MIT, SPDX first line.
- Owner wallet: 5htxBocFy4qjVYy8vM5SpERA6QXo5RFDLALuDoYkdLDe.

## Known limits (honest)
- The builder's harness run hit its 1500 s timeout; all deliverables were
  already written, but BUILD-REPORT.md was written by the parent from the
  verification above (its lines are not in the builder session).
- The shipped entry.png is the deterministic re-render from the shipped
  source (the builder's first render differed by 202 bytes because the source
  was edited after that render; the re-render is byte-stable across runs and
  is the image visually inspected here).
- Stories are dated 29 November 2026 (happened or first reported that day);
  no UTC times were invented. Attribution levels are conservative.
- No claim about the final jury outcome: the dev rate is provisional and the
  final ranking is decided by the jury (result due 15 Dec 08:00 UTC).

## Files
entry.png, entry.png.b64, main.ts, content.py, render.py, verify.py,
README.md, LICENSE, BUILD-REPORT.md, .makefun/owner.json.
