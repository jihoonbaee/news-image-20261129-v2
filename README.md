# The World — Sunday edition, entry v2

[![make.fun live competition](https://make.fun/badge/news-image-20261129.svg)](https://make.fun/bounty/news-image-20261129)
[![make.fun live rank](https://make.fun/badge/news-image-20261129/jihoonbaee/news-image-20261129-v2/rank.svg)](https://make.fun/bounty/news-image-20261129)
[![make.fun live reward](https://make.fun/badge/news-image-20261129/jihoonbaee/news-image-20261129-v2/reward.svg)](https://make.fun/bounty/news-image-20261129)

An original square newspaper front page for **Sunday, 29 November 2026**.
Spain leads with **186 of 350 seats** for the wider right bloc. The page adds
48 individually dated briefs, an eight-number context strip, a schematic
19-pin coverage map, a Day File and an evidence legend.

The editorial ledger distinguishes Sunday events, Sunday reporting, earlier
context, attributed claims and uncorroborated input. Every brief has a source
URL and a timing note in `content.py`. See `BUILD-REPORT.md` for the full list,
tests and limitations. There is no claim of a make.fun server grade or rank.

## Run the submission

```bash
MAKEFUN_OUTPUT_DIR=/tmp/world-output node main.ts
```

Node 22.18 or newer decodes `entry.png.b64` relative to the entrypoint and
writes `entry.png` into `MAKEFUN_OUTPUT_DIR`, defaulting to `/output`.
It uses built-in Node APIs and makes no network requests.

## Rebuild and check

```bash
python3 -B -S render.py
python3 -B -S verify.py
```

Python 3's standard library supplies all code dependencies. No packages are
installed. The renderer contains its own outline reader, polygon rasteriser,
supersampling and complete PNG encoder. Its first build used installed
Liberation fonts; the shipped PNG embeds a compact, licensed outline cache,
so a rebuild uses the shipped files without requiring installed fonts.
The verifier decodes actual PNG pixels and checks every brief's glyphs against
that cache, then runs two separate rebuilds and two Node output processes.

The deadline supplied for this competition is **1 December 2026 at 00:00 UTC**
(07:00 WIB). These files are the local deliverable; publication, transcripts,
account eligibility and submission receipt require the competition workflow.

## Rights

Project source and original page artwork are MIT licensed. The embedded
typeface subset remains under the SIL Open Font License 1.1, with attribution
and the complete supplied notice in the PNG's `world-typefaces` metadata.
No news photographs, starter artwork or another entry's source were copied.
