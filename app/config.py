# -*- coding: utf-8 -*-
"""Runtime configuration.

The only switch that matters: ODPT_KEY. Unset -> the app runs on the bundled
network/congestion files and says so in every response. Set -> the ODPT client
fetches the real network, timetables and live delay info.
"""
import os
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _load_dotenv() -> None:
    """Read .env next to the project root, without adding a dependency.

    Docker gets these through env_file and systemd through EnvironmentFile, so
    this exists for running locally: `python -m uvicorn app.main:app` should
    pick up the same .env those two use. Real environment variables always
    win, so exporting one still overrides the file.
    """
    path = ROOT / ".env"
    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv()
DATA = ROOT / "data"
WEB = ROOT / "web"
CACHE = ROOT / "cache"
CACHE.mkdir(exist_ok=True)

# --- ODPT -------------------------------------------------------------------
ODPT_KEY = os.environ.get("ODPT_KEY", "").strip()
ODPT_BASE = os.environ.get("ODPT_BASE", "https://api.odpt.org/api/v4").rstrip("/")
# Confirmed from the ODPT data catalogue resource URL:
#   https://api.odpt.org/api/v4/gtfs/realtime/tokyometro_odpt_train_alert?acl:consumerKey=...
ODPT_KEY_PARAM = "acl:consumerKey"

# Cache lifetimes (seconds). Static data changes at timetable revisions;
# live delay info must be polled, but politely.
TTL_STATIC = int(os.environ.get("ODPT_TTL_STATIC", 24 * 3600))
TTL_LIVE = int(os.environ.get("ODPT_TTL_LIVE", 60))

# --- LLM for free-text parsing (all optional) -------------------------------
# Used only to parse requests more flexibly than the built-in rule-based
# parser. The app works fully without any of these; the rules stay as the
# fallback so a model outage can never take planning down.
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "").strip()
ANTHROPIC_MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-opus-5")

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")

# Which provider to try first: "claude", "gemini", or "auto" (whichever has a
# key, Gemini first since it is the cheaper call for a parse this small).
LLM_PROVIDER = os.environ.get("LLM_PROVIDER", "auto").strip().lower()


def llm_order() -> list:
    """Providers to try, in order. Empty means rules only."""
    have = []
    if LLM_PROVIDER == "claude":
        have = ["claude", "gemini"]
    elif LLM_PROVIDER == "gemini":
        have = ["gemini", "claude"]
    else:
        have = ["gemini", "claude"]
    keyed = {"claude": bool(ANTHROPIC_API_KEY), "gemini": bool(GEMINI_API_KEY)}
    return [p for p in have if keyed[p]]

# --- Live delay source ------------------------------------------------------
# auto  : ODPT when a key is set, otherwise no live data
# odpt  : force ODPT (needs ODPT_KEY)
# yahoo : scrape the public 運行情報 summary page. Opt-in. Intended for your
#         own use; think before serving it to other people from a public host.
# none  : baseline per-line estimates only
DELAY_PROVIDER = os.environ.get("DELAY_PROVIDER", "auto").strip().lower()

# --- Server -----------------------------------------------------------------
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8000"))

ATTRIBUTION = (
    "Transit data: 公共交通オープンデータセンター / Public Transportation Open Data Center "
    "(Public Transportation Open Data Basic License; Toei datasets CC BY 4.0). "
    "Static network derived from nagix/mini-tokyo-3d (MIT). "
    "Congestion: 国土交通省 都市鉄道の混雑率調査結果. "
    "Sensory load is a model estimate, not a measurement."
)


def live_mode() -> bool:
    return bool(ODPT_KEY)


def _delay_source_text() -> str:
    from .delays import describe_provider
    try:
        return describe_provider()
    except Exception:
        return "per-line baseline estimate"


def data_status() -> dict:
    """Shown in the UI so nobody mistakes modelled numbers for measured ones."""
    return {
        "live_odpt": live_mode(),
        "network_source": ("ODPT live" if live_mode() else
                           "Tokyo Metro + Toei, 16 lines / 339 stations (ODPT-derived static)"),
        "timetable_source": "ODPT station timetables" if live_mode() else "modelled headways",
        "delay_source": _delay_source_text(),
        "crowding_source": "MLIT congestion survey + time-of-day model (no live occupancy feed exists)",
        "parser": "+".join(llm_order() + ["rules"]),
        "attribution": ATTRIBUTION,
    }
