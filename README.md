# Channel Radar (youtube-trend-scout)

[한국어](README_KO.md)

Find **rising YouTube channels by topic and creator conditions** — for example *"rising vibe-coding YouTubers"* — and turn the same data into **"TOP10" ranking videos** and an **evidence website**.

**Live site:** https://channel-radar-one.vercel.app

> Status: M1–M6 done; M7 (content, monthly reports) and M9 (video tools) in progress. The site runs in **"before acceptance" mode**: rankings, averages and other derived metrics are hidden until the YouTube API Services *derived metrics* policy request is accepted.

**Why this exists** — Some channels in topics I care about never show up in my YouTube recommendations, because recommendations lean toward what I have already watched. This project checks, outside the recommendation feed, whether I am missing channels in my areas of interest that YouTube does not suggest to me — by searching topics and conditions directly.

![Home](docs/images/readme-home.png)

## Features

- **Topics × conditions** — 27 topics in 7 fields (outdoor, fitness, food, travel, tech/AI, daily life, money). Filter by subscriber range, new channels, long-form focus, and creator attributes.
- **Self-expressed attributes only** — gender, age and group tags appear only when the creator says so themselves, with the quoted phrase as evidence. No AI inference.
- **Episode pages** — each TOP10 episode lists its channels (alphabetical before acceptance) with thumbnails loaded from YouTube's servers.
- **Channel pages** — public subscriber and view counts, a 30-day subscriber series, recent-video views (Chart.js plus the same numbers as a table), popular videos.
- **Monthly reports** — one report per topic each month (the first issue covers January 2027).
- **Video tools** (`video/`) — HTML card screens recorded frame by frame with puppeteer, local TTS narration and ffmpeg, all driven by the same episode bundle.
- Planned: a topic request form and an opt-out request path.

![Episode](docs/images/readme-episode.png)

## How it works

```
daily (YouTube Data API only, API key)
  channels.list / videos.list snapshots → metrics (recent 10 videos)
  then discovery: search.list per topic keyword (topics rotate within the daily quota)
    → candidate channels → channels.list (about text → self tags)
              └──────────── SQLite outside the repo ────────────┘
                        → python -m pipeline.export_site (checks)
                        → static JSON outside the repo
                        → Next.js static export (web/)
```

- Raw responses, snapshots and unconfirmed candidate lists stay outside the repository (`~/.cache/youtube-trend-scout/`). API data is deleted on a 30-day rolling basis.
- `pipeline/publish_check.py` blocks the export if a derived metric, a never-public key, an unlisted channel or a contact detail would be published.
- The site never calls the YouTube API; thumbnails are not stored, and playback links go to YouTube.

## Tech stack

| Part | Stack |
|------|-------|
| Pipeline | Python 3.11+ (standard library only), SQLite, YouTube Data API v3 (discovery and numbers), ego lite browser only for Google Trends and the Gemini web app (summaries and script drafts) |
| Web | Next.js 16 static export, React 19, TypeScript, Tailwind CSS 4, Chart.js |
| Tests | pytest, Vitest + Testing Library |

## Getting started

```bash
# pipeline
python3 -m venv venv && source venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env            # YOUTUBE_API_KEY=...
python -m pipeline.snapshot --topic hiking
python -m pipeline.export_site  # writes ~/.cache/youtube-trend-scout/site/

# web
cd web && npm ci
SITE_DATA=fixture npm run dev   # fake fixture data
npm run build                   # real data from the export folder → web/out/
```

Run every check at once:

```bash
bash scripts/verify.sh   # ruff · mypy · pytest · leaks · web lint/test/build
```

## Project structure

```
pipeline/     collection, metrics, episode bundle, site export and checks
config/       topics, topic catalog, episodes, site mode
tests/        pytest
video/        TOP10 video screens, recorder and thumbnail (fake fixture data)
web/          Next.js site (src/app pages, src/components, fixtures/ fake data)
scripts/      verify.sh, check_leaks.py
docs/         SPEC · PLAN · DESIGN · TASKS · MEASURE (Korean)
```

## Notes

- Counts are YouTube public figures aggregated by this project — not an official platform ranking.
- Screenshots in this README use fake fixture data.
