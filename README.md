# Calm Commute Tokyo

> Not the fastest route — the calmest one that still gets you there on time.

A working demo of the Calm Commute concept: you say where you need to be and by
when, and it finds the departure, route and train car with the lowest **sensory
load** that still meets your deadline — then shows you exactly what that costs
you in time.

Built from the project brief and the mockup screens (teal palette, chat screen,
trip plan with the load-by-departure chart and the door-to-destination timeline).

---

## Quick start

```bash
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000
# open http://127.0.0.1:8000
```

No API key is needed to run it. Tests:

```bash
python tests/test_app.py
```

---

## What is real, and what is modelled

This matters more than the demo itself, so the app states it in the footer of
every page and in `GET /api/status`.

| Layer | Status | Source |
|---|---|---|
| Station order, line structure | **Real** | Operator published line orders; replaced by live `odpt:Railway` when a key is set |
| Peak congestion by line | **Real survey data** | 国土交通省 (MLIT) 都市鉄道の混雑率調査結果, FY2025/FY2024 figures, per line and most-congested section |
| Congestion by time of day | **Modelled** | A commute curve scaling the surveyed peak. Not measured. |
| Congestion by position on the line | **Modelled** | Graph distance to the CBD, computed by BFS over the real network |
| Per-car crowding, seat chance | **Modelled heuristic** | Car position vs. stairs; terminus boarding bonus |
| Noise | **Proxy** | Crowding plus a per-line coefficient. The brief's plan is crowdsourced dB levels (level only, no audio). |
| Delay risk | **Modelled baseline**, live with a key | Through-running exposure per line; replaced by live `odpt:TrainInformation` |
| Timetables | **Modelled headways**, real with a key | Replaced by `odpt:StationTimetable` |
| Destination busyness | **Demo data** | `data/venues.json`, hand-written. See the honesty note below. |

**Nothing here is presented to the user as a measurement.** Sensory load is
always shown as a band with a word (low / medium / high), never a bare number
or colour, and the footer says which layers are live.

### On live crowding data

There is **no public live occupancy feed for Tokyo rail.** Specifically:

- Google Maps' transit crowdedness comes from aggregated device Location
  History and is **not exposed in any Google API** — "Popular Times" is not in
  the Places API either.
- GTFS-Realtime does define an `OccupancyStatus` field, and ODPT hosts GTFS-RT
  feeds — but Tokyo Metro's rail feed
  (`gtfs/realtime/tokyometro_odpt_train_alert`) is **service alerts only**.
- Toei publishes 列車ロケーション情報 (live train *locations*), not occupancy.
- BestTime.app and the docomo/SoftBank people-flow products are paid.

So per-car crowding has to be modelled, and the moat the brief describes —
crowdsourced after-trip ratings — is the right plan. What *is* freely available
and genuinely useful is **live delay information**, which drives the
`delay_risk` term and the proactive alert.

---

## ODPT licence tiers — what you get on plain registration

Audited against <https://ckan.odpt.org> on 2026-12-10. This was the open
question in the brief, and the answer is good:

| Operator | Licence | Available on ordinary registration? |
|---|---|---|
| **Tokyo Metro** (all 10 datasets) | 公共交通オープンデータ基本ライセンス | **Yes** |
| **Toei / 東京都交通局** (all rail datasets) | CC BY 4.0 | **Yes** — most permissive tier |
| JR East realtime | 公共交通オープンデータチャレンジ限定ライセンス | **No** — Challenge participants only |
| Keio, Tobu realtime | チャレンジ限定ライセンス | **No** |

Tokyo Metro's Basic-licence datasets include everything this app needs:
railway/station info, **station timetable**, train timetable, **train status
(delays)**, passenger survey, and GTFS-RT alerts. Toei adds live train
locations under CC BY.

**Conclusion: Tokyo Metro + Toei alone cover the full feature set at the lowest
permission tier.** The app therefore routes on those two operators by default.
JR lines are present in the graph but marked `licence: "challenge"` and
**excluded from routing** unless you set `ODPT_ALLOW_CHALLENGE=1`, which you
should only do if your account actually holds that licence.

### Switching on live data

1. Register at <https://developer.odpt.org/signup> (the form is Japanese only;
   `/en/signup` 404s) and get an access token. Approval is normally within
   about 2 business days, though the site currently warns it is running slower
   than usual. The site states that applications using an organisation's email
   address, postal address and phone number are approved faster than personal
   ones — worth doing if this is university or company work.
2. Put it in `.env`:
   ```
   ODPT_KEY=your-token-here
   ```
3. Restart. `GET /api/status` will report `live_odpt: true`, and the footer
   changes from "Demo data" to "Live ODPT data".

The key is passed as the query parameter `acl:consumerKey`, confirmed from a
catalogue resource URL. Responses are cached on disk (24h for static data,
60s for live delays) so you stay well inside polite usage.

**Attribution is required** by the Public Transportation Open Data Basic
License and by CC BY 4.0. The app renders it in the footer; do not remove it.

---

## How the route is chosen

```
sensory_load = w_crowd  * crowding            # MLIT survey x time x centrality x car
             + w_noise  * noise_proxy         # crowding + per-line coefficient
             + w_xfer   * transfer_complexity # count, walk length, corridor load
             + w_uncert * delay_risk          # live where available
                                              # weights normalised, per user

cost = time_commitment + lambda_user * sensory_load
```

Two choices worth knowing about:

**The time axis is departure, not arrival.** "Fastest" means *leave as late as
you can and still make it* — which is what people actually want. Arriving an
hour early is not a benefit, so the Pareto front is over *how early you must
set off* versus load.

**λ binds the recommendation.** The profile slider reads "extra minutes I'd
trade for calm". The planner will not suggest leaving 106 minutes early to a
person who said 40 — options outside the stated budget are filtered before the
calmest one is picked. Move the slider and the recommendation moves.

Route search is Dijkstra with a transfer penalty over a `(line, station_index)`
graph, re-run with each line of the best route banned in turn, which yields
structurally *different* alternatives rather than near-duplicates.

When calmest and fastest turn out to be the same train — which genuinely
happens if your deadline falls after the peak — the app says so instead of
printing one option three times.

---

## API

| Endpoint | Purpose |
|---|---|
| `GET /api/status` | Live vs modelled per layer, line list with licence tiers and MLIT congestion figures |
| `GET /api/stations` | Stations the planner knows |
| `POST /api/plan` | `{"text": "...", "profile": {...}, "user": "..."}` or explicit `{origin, destination, deadline}` |
| `POST /api/feedback` | `{"user": "...", "verdict": "too_loud"}` — nudges that person's weights |
| `GET /api/alerts` | Live disruptions (needs a key) |
| `GET /healthz` | Liveness |

```bash
curl -s localhost:8000/api/plan -H 'content-type: application/json' \
  -d '{"text":"Otemachi by 10:00, and a pharmacy. Loud trains are hard for me."}'
```

Free text is parsed in **English, Japanese and Chinese** by a rule-based parser
with no API key. If `ANTHROPIC_API_KEY` is set, Claude parses first and the
rules stay as the fallback, so a model outage never takes the app down.

---

## Deploying to a VPS

The one-liner, from your machine:

```bash
./deploy/deploy.sh user@your-vps.example.com
```

It checks SSH and Docker, rsyncs the project (never your local `.env`), builds,
restarts, and waits for `/healthz`. Then put nginx in front:

```bash
sudo cp /opt/calm-commute/deploy/nginx.conf /etc/nginx/sites-available/calm-commute
sudo ln -s /etc/nginx/sites-available/calm-commute /etc/nginx/sites-enabled/
# edit it: replace calm.example.com with your domain
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d your.domain
```

Use HTTPS if you can: the browser's voice input needs a secure context, so on
plain HTTP the microphone button disappears.

Prefer no Docker? `deploy/calm-commute.service` is a hardened systemd unit.

---

## Accessibility

The brief's principles, as implemented:

- **Colour is never the only signal.** Every load value carries a word.
- **Touch targets are ≥44px**, including the chart bars.
- **No surprise motion.** One 120ms fade, disabled under
  `prefers-reduced-motion`.
- **The layout does not reorder** between answers — the chart, breakdown and
  timeline stay in the same places.
- **Plain language**, short sentences, no jargon and no alarm.
- Full keyboard focus rings; screen-reader text on every chart bar.
- EN / 日本語 toggle covering both the interface and the generated advice.

---

## Privacy

- No accounts. A random id in `localStorage` keys the learned profile.
- The sensitivity profile and feedback live in `cache/` on your own server.
  Nothing is sent anywhere except ODPT (station/line queries only) and, if you
  enable it, the Claude API for parsing the request text.
- No analytics, no third-party embeds, no cookies. The only outbound request
  the page makes is to Google Fonts; self-host `Inter` if you want zero.
- Clearing site data resets the profile completely.

---

## Honest limitations

1. **Destination busyness is invented.** `data/venues.json` is hand-written
   demo data. Replace it with BestTime.app or crowdsourced reports before
   showing a venue's "quietest hour" to a real user.
2. **Noise is a proxy**, not decibels.
3. **Walking times are fixed constants** (13 min door-to-station). No walking
   router, so the "quiet back street" line is illustrative.
4. **Transfer times are modelled**, with hand-entered overrides for the
   interchanges that matter most (Otemachi, Shinjuku, Kudanshita).
5. **The bundled graph is a central-Tokyo subset** — 8 lines, 155 stations.
   An ODPT key replaces it with the full Tokyo Metro + Toei network.
6. **The feedback loop is a simple nudge**, not a trained model. It moves one
   weight per rating and is deliberately easy to reason about.
7. **Never framed as medical advice**, per the brief's risk note.

---

## Layout

```
app/
  config.py       env, the ODPT_KEY switch, provenance strings
  network.py      graph, station lookup, centrality, route search
  congestion.py   MLIT figures, time-of-day shape, cars, seats, noise, delays
  sensory.py      profile, weights, load, cost, Pareto, option selection
  planner.py      candidate departures, the three options, chart, timeline
  nlp.py          EN/JA/ZH request parsing (rules, optional Claude)
  odpt.py         ODPT API v4 client, licence tiers, live -> network conversion
  i18n.py         server-side EN/JA strings for the generated advice
  main.py         FastAPI endpoints and static hosting
data/
  congestion_rates.json   MLIT figures with sources and caveats
  network.json            generated by _build_network.py
  venues.json             DEMO destination busyness
web/                      the app: index.html, app.js, styles.css
deploy/                   nginx, systemd, deploy.sh
tests/test_app.py         48 checks, no pytest required
```
