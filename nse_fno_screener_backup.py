#!/usr/bin/env python3
"""
NSE FNO Swing Trade Screener — Kite Connect Edition
────────────────────────────────────────────────────
F&O price + OI data : Kite Connect API  (same source as TradingView/Kite)
Delivery %          : NSE archive CDN   (no auth needed)

Setup (one time):
  pip install kiteconnect pandas requests

Daily workflow:
  1. python nse_fno_screener.py --login   ← do this once each morning
  2. python nse_fno_screener.py           ← run screener (after 6 PM for fresh data)

Update EXPIRY_DATE and PREV_EXPIRY_DATE at start of each new F&O series.
"""

import sys, os, json, time, io, warnings, webbrowser, requests, zipfile, html as html_lib
from pathlib import Path
import pandas as pd
from datetime import datetime, timedelta, date as _date
from kiteconnect import KiteConnect
warnings.filterwarnings("ignore")


# ================================================================
#  CONFIG  ← fill in your API credentials
# ================================================================

API_KEY    = "tpwjbkqec6xshvau"      # kite.trade → Apps → API key
API_SECRET = "ipku54f5br2gc75e1qxrpxfp5f3a71n6"  # kite.trade → Apps → API secret
TOKEN_FILE = "kite_token.json"        # saved access token (auto-managed)

EXPIRY_DATE      = "29-Sep-2026"   # ← UPDATE MONTHLY
PREV_EXPIRY_DATE = "25-Aug-2026"   # ← previous expiry to exclude (rolling noise)

OI_MIN_DAYS           = 2      # consecutive days needed for confirmed signal
LONG_DEL_MIN          = 55.0   # min delivery % for LONG confirmation
SHORT_DEL_MAX         = 45.0   # max delivery % for SHORT confirmation
TRADING_DAYS          = 8      # lookback traEnYkt8e7Ft51epmGSWybFhEL3V3nuXvLding days
OI_SIGNIFICANCE_PCT   = 0.5    # OI change must be > this % of avg OI
VOL_RATIO_MIN         = 0.7    # day's contracts must be > 70% of stock's avg
MIN_CONTRACTS_PER_DAY = 1000   # median daily contracts; below = thin, skip

# ── Unconfirmed 1-day spike detection (single strong day, not yet a
#    2-day confirmed LONG/SHORT) ──
UNCONFIRMED_OI_MULTIPLIER = 2.0   # today's OI rise must be >= this many
                                   # times the stock's OWN median day-to-day
                                   # OI move (self-scaling, not a fixed number)
UNCONFIRMED_VOL_MIN       = 1.0   # today's volume must be >= 100% of the
                                   # stock's own average daily contracts

# ── Cash-volume conviction filter (confirmed + unconfirmed only) ──
VOLUME_CONVICTION_MIN_RATIO = 0.9   # last day's CASH volume must be >= this
                                     # fraction of its own 5-day average to be
                                     # shown; if avg_vol is 0 (no data), let it
                                     # through rather than penalize missing data

def passes_volume_filter(avg_vol: float, last_vol: float) -> bool:
    if avg_vol <= 0:
        return True
    return last_vol >= avg_vol * VOLUME_CONVICTION_MIN_RATIO

WATCHLIST = {
    "Financials" : ["360ONE", "ABB", "ABCAPITAL", "ADANIENSOL", "ADANIENT", "ADANIGREEN", "ADANIPORTS", "ADANIPOWER", "ALKEM", "AMBER", "AMBUJACEM", "ANGELONE", "APLAPOLLO", "APOLLOHOSP", "ASHOKLEY", "ASIANPAINT", "ASTRAL", "AUBANK", "AUROPHARMA", "AXISBANK", "BAJAJ-AUTO", "BAJAJFINSV", "BAJAJHLDNG", "BAJFINANCE", "BANDHANBNK", "BANKBARODA", "BANKINDIA", "BDL", "BEL", "BHARATFORG", "BHARTIARTL", "BHEL", "BIOCON", "BLUESTARCO", "BOSCHLTD", "BPCL", "BRITANNIA", "BSE", "CAMS", "CANBK", "CDSL", "CGPOWER", "CHOLAFIN", "CIPLA", "COALINDIA", "COCHINSHIP", "COFORGE", "COLPAL", "CONCOR", "CROMPTON", "CUMMINSIND", "DABUR", "DELHIVERY", "DIVISLAB", "DIXON", "DLF", "DMART", "DRREDDY", "EICHERMOT", "ETERNAL", "FEDERALBNK", "FORCEMOT", "FORTIS", "GAIL", "GLENMARK", "GMRAIRPORT", "GODFRYPHLP", "GODREJCP", "GODREJPROP", "GRASIM", "GVT&D", "HAL", "HAVELLS", "HCLTECH", "HDFCAMC", "HDFCBANK", "HDFCLIFE", "HEROMOTOCO", "HINDALCO", "HINDPETRO", "HINDUNILVR", "HINDZINC", "HYUNDAI", "ICICIBANK", "ICICIGI", "ICICIPRULI", "IDEA", "IDFCFIRSTB", "IEX", "INDHOTEL", "INDIANB", "INDIGO", "INDUSINDBK", "INDUSTOWER", "INFY", "INOXWIND", "IOC", "IREDA", "IRFC", "ITC", "JINDALSTEL", "JIOFIN", "JSWENERGY", "JSWSTEEL", "JUBLFOOD", "KALYANKJIL", "KAYNES", "KEI", "KFINTECH", "KOTAKBANK", "KPITTECH", "LAURUSLABS", "LICHSGFIN", "LICI", "LODHA", "LT", "LTF", "LTM", "LUPIN", "M&M", "MANAPPURAM", "MANKIND", "MARICO", "MARUTI", "MAXHEALTH", "MAZDOCK", "MCX", "MFSL", "MOTHERSON", "MOTILALOFS", "MPHASIS", "MUTHOOTFIN", "NAM-INDIA", "NATIONALUM", "NAUKRI", "NBCC", "NESTLEIND", "NHPC", "NMDC", "NTPC", "NYKAA", "OBEROIRLTY", "OFSS", "OIL", "ONGC", "PAGEIND", "PATANJALI", "PAYTM", "PERSISTENT", "PETRONET", "PFC", "PGEL", "PHOENIXLTD", "PIDILITIND", "PIIND", "PNB", "PNBHOUSING", "POLICYBZR", "POLYCAB", "POWERGRID", "POWERINDIA", "PREMIERENE", "PRESTIGE", "RADICO", "RBLBANK", "RECLTD", "RELIANCE", "RVNL", "SAIL", "SBICARD", "SBILIFE", "SBIN", "SHREECEM", "SHRIRAMFIN", "SIEMENS", "SOLARINDS", "SONACOMS", "SRF", "SUNPHARMA", "SUPREMEIND", "SUZLON", "SWIGGY", "TATACONSUM", "TATAELXSI", "TATAPOWER", "TATASTEEL", "TCS", "TECHM", "TIINDIA", "TITAN", "TMPV", "TORNTPHARM", "TRENT", "TVSMOTOR", "ULTRACEMCO", "UNIONBANK", "UNITDSPR", "UNOMINDA", "UPL", "VBL", "VEDL", "VMM", "VOLTAS", "WAAREEENER", "WIPRO", "YESBANK", "ZYDUSLIFE"],
}


# ================================================================
#  KITE AUTHENTICATION
# ================================================================

def get_kite() -> KiteConnect:
    """
    Return authenticated KiteConnect instance.
    Loads saved token if valid (same day after 6 AM), else raises.
    Run --login first to generate today's token.
    """
    kite = KiteConnect(api_key=API_KEY)
    if os.path.exists(TOKEN_FILE):
        with open(TOKEN_FILE) as f:
            data = json.load(f)
        saved_date = datetime.fromisoformat(data["generated_at"])
        now = datetime.now()
        # Kite tokens expire at 6 AM next day
        token_valid = (
            saved_date.date() == now.date() and now.hour >= 6
            or saved_date.date() == now.date() - timedelta(days=1) and now.hour < 6
        )
        if token_valid:
            kite.set_access_token(data["access_token"])
            return kite
    raise RuntimeError("No valid token. Run:  python nse_fno_screener.py --login")


def do_login():
    """Interactive login — generates and saves today's access token."""
    kite = KiteConnect(api_key=API_KEY)
    url  = kite.login_url()
    print(f"\n  Opening Kite login in browser...")
    print(f"  URL: {url}\n")
    try:
        webbrowser.open(url)
    except Exception:
        pass
    print("  After logging in, you'll be redirected to your redirect URL.")
    print("  Copy the 'request_token' value from that URL and paste below.\n")
    request_token = input("  request_token: ").strip()
    data = kite.generate_session(request_token, api_secret=API_SECRET)
    token_data = {
        "access_token" : data["access_token"],
        "generated_at" : datetime.now().isoformat(),
    }
    with open(TOKEN_FILE, "w") as f:
        json.dump(token_data, f)
    print(f"\n  ✅  Token saved to {TOKEN_FILE}")
    print(f"  You can now run:  python nse_fno_screener.py\n")


# ================================================================
#  INSTRUMENTS  (futures tokens + lot sizes)
# ================================================================

_instruments_cache = None

def load_instruments(kite: KiteConnect) -> pd.DataFrame:
    """Load NFO instruments list (cached for the session)."""
    global _instruments_cache
    if _instruments_cache is None:
        print("  Loading instruments list from Kite...")
        instr = kite.instruments("NFO")
        _instruments_cache = pd.DataFrame(instr)
    return _instruments_cache


def get_futures_token(kite: KiteConnect, symbol: str, expiry_str: str):
    """
    Return (instrument_token, lot_size) for a FUTSTK contract.
    expiry_str format: "25-Aug-2026"
    """
    df     = load_instruments(kite)
    expiry = datetime.strptime(expiry_str, "%d-%b-%Y").date()
    mask   = (
        (df["name"]            == symbol)  &
        (df["instrument_type"] == "FUT")   &
        (df["expiry"]          == expiry)
    )
    rows = df[mask]
    if rows.empty:
        return None, None
    row = rows.iloc[0]
    return int(row["instrument_token"]), int(row["lot_size"])


# ================================================================
#  F&O HISTORICAL DATA  (price + OI per day via Kite)
# ================================================================

def get_fo_history_kite(kite: KiteConnect, symbol: str,
                        token: int, lot_size: int,
                        from_dt: datetime, to_dt: datetime) -> list:
    """
    Fetch daily OHLCV + OI for a futures contract via Kite.
    Returns list of dicts: {date, close, oi_chg, day_contracts, avg_contracts}
    OI change = today's OI - yesterday's OI (in shares = OI × lot_size).

    NOTE: previously this excluded any row whose calendar date matched
    PREV_EXPIRY_DATE (meant to skip the OLD contract's own noisy expiry
    day). That filter was wrong: every row here already belongs to the
    CURRENT contract (fetched via its own token), so a date merely
    coinciding with a different contract's expiry is a perfectly valid
    trading day for this one and shouldn't be dropped. Removed.
    """
    try:
        raw = kite.historical_data(
            instrument_token = token,
            from_date        = from_dt,
            to_date          = to_dt,
            interval         = "day",
            oi               = True,
        )
    except Exception as e:
        return []

    if not raw:
        return []

    rows = raw

    if len(rows) < 2:
        return []

    # Kite OI is in number of contracts (lots) for equity futures
    # Multiply by lot_size to get shares (matches NSE FUTSTK page)
    all_contracts = [r["volume"] // lot_size if lot_size else r["volume"]
                     for r in rows]
    avg_contracts = sorted(all_contracts)[len(all_contracts)//2]  # median

    result = []
    for i, r in enumerate(rows):
        oi_today     = r.get("oi", 0) or 0
        oi_yesterday = rows[i-1].get("oi", 0) or 0 if i > 0 else oi_today
        oi_chg       = oi_today - oi_yesterday   # raw Kite OI diff (unit TBD)

        result.append({
            "date"          : r["date"].strftime("%d-%b"),
            "close"         : r["close"],
            "oi_chg"        : oi_chg,
            "day_contracts" : all_contracts[i],
            "avg_contracts" : avg_contracts,
        })

    return result


# ================================================================
#  EQUITY DELIVERY  (NSE archive — no auth needed)
# ================================================================

_HDR = {"User-Agent": "Mozilla/5.0"}

def get_eq_bhavcopy(d: _date) -> pd.DataFrame | None:
    """Fetch equity delivery bhavcopy from NSE archive CDN."""
    ddmmyyyy = d.strftime("%d%m%Y")
    for url in [
        f"https://archives.nseindia.com/products/content/sec_bhavdata_full_{ddmmyyyy}.csv",
        f"https://www.nseindia.com/products/content/sec_bhavdata_full_{ddmmyyyy}.csv",
    ]:
        try:
            r = requests.get(url, headers=_HDR, timeout=20)
            if r.status_code == 200 and len(r.content) > 500:
                df = pd.read_csv(io.StringIO(
                    r.content.decode("utf-8", errors="ignore")))
                df.columns = df.columns.str.strip()
                return df
        except Exception:
            pass
    return None


def get_delivery_pct(symbol: str, dates: list) -> tuple:
    """
    Return (avg_del, last_del) delivery % for a symbol across dates.
    """
    pcts = []
    for d in dates[-5:]:
        df = get_eq_bhavcopy(d)
        if df is None:
            continue
        sc  = next((c for c in df.columns if c.strip().upper() == "SYMBOL"), None)
        src = next((c for c in df.columns if c.strip().upper() == "SERIES"), None)
        dc  = next((c for c in df.columns
                    if "DELIV_PER" in c.upper()
                    or ("DLY" in c.upper() and "TRADED" in c.upper())), None)
        if not sc or not dc:
            continue
        sub = df[df[src].str.strip() == "EQ"] if src else df
        row = sub[sub[sc].str.strip() == symbol]
        if not row.empty:
            try:
                pcts.append(float(str(row.iloc[0][dc]).replace(",", "").replace("%", "")))
            except Exception:
                pass
    if not pcts:
        return 0.0, 0.0
    return round(sum(pcts)/len(pcts), 1), round(pcts[-1], 1)


# ================================================================
#  DATE HELPERS
# ================================================================

def trading_dates(n: int) -> list:
    """Last n Mon-Fri dates. Skip today if before 6 PM."""
    dates, d = [], datetime.now()
    if d.hour < 18:
        d -= timedelta(days=1)
    while len(dates) < n:
        if d.weekday() < 5:
            dates.append(d.date())
        d -= timedelta(days=1)
    return list(reversed(dates))


def add_trading_days(start_date: _date, n: int) -> _date:
    """Return the date that is n trading days (Mon-Fri) AFTER start_date."""
    d, added = start_date, 0
    while added < n:
        d += timedelta(days=1)
        if d.weekday() < 5:
            added += 1
    return d


def subtract_trading_days(end_date: _date, n: int) -> _date:
    """Return the date that is n trading days (Mon-Fri) BEFORE end_date."""
    d, subtracted = end_date, 0
    while subtracted < n:
        d -= timedelta(days=1)
        if d.weekday() < 5:
            subtracted += 1
    return d


EXPIRY_WINDOW_DAYS = 5   # trading days on each side where futures-volume
                         # checks are skipped (post-rollover thinness /
                         # pre-expiry roll-out thinness are both structural,
                         # not real liquidity problems)

def in_expiry_window(today: _date, prev_expiry_str: str, expiry_str: str,
                      window_days: int = EXPIRY_WINDOW_DAYS) -> bool:
    """
    True if `today` falls in any of:
      - BEFORE PREV_EXPIRY_DATE (unconditional -- the tracked contract
        isn't the front-month yet, so it's naturally thin regardless of
        how many days out; this is what actually caused CIPLA's median
        to be dragged down by 12-17 Aug data while EXPIRY_DATE was
        already rolled to Sept), or
      - the window_days trading days right AFTER PREV_EXPIRY_DATE
        (new contract still thin, most volume hasn't rolled in yet), or
      - the window_days trading days right BEFORE EXPIRY_DATE
        (current contract thinning out as volume rolls into next month)
    """
    try:
        prev_exp = datetime.strptime(prev_expiry_str, "%d-%b-%Y").date()
    except Exception:
        prev_exp = None
    try:
        exp = datetime.strptime(expiry_str, "%d-%b-%Y").date()
    except Exception:
        exp = None

    in_before_rollover = prev_exp is not None and today < prev_exp

    in_post = False
    if prev_exp is not None:
        post_start = add_trading_days(prev_exp, 1)
        post_end   = add_trading_days(prev_exp, window_days)
        in_post = post_start <= today <= post_end

    in_pre = False
    if exp is not None:
        pre_start = subtract_trading_days(exp, window_days)
        pre_end   = subtract_trading_days(exp, 1)
        in_pre = pre_start <= today <= pre_end

    return in_before_rollover or in_post or in_pre


# ================================================================
#  SIGNAL CLASSIFICATION
# ================================================================

def classify_oi(rows: list, skip_volume_check: bool = False,
                 rollover_exclude: str = None) -> tuple:
    """
    Three conditions per day (all must be met, UNLESS skip_volume_check
    is True -- see EXPIRY_WINDOW_DAYS / in_expiry_window() -- in which
    case volume is ignored and only OI + price decide the label):
      1. OI change is significant (> OI_SIGNIFICANCE_PCT of avg OI)
      2. Volume above 70% of this stock's own average
      3. Direction consistent for OI_MIN_DAYS consecutive days

    `rollover_exclude` (e.g. "24-Aug") is the trading day right before
    PREV_EXPIRY_DATE -- its OI change is a mechanical rollover spike, not
    multi-day conviction. Still shown in the returned display_rows, but
    excluded from the significance threshold and treated as NOISE in the
    per-day labeling so it can't skew every other day's reading.

    Returns: (signal, consecutive_days, display_rows)
    signal: LONG | SHORT | LU | SC | MIXED | INSUFFICIENT | THIN
    """
    if not rows or len(rows) < 2:
        return "INSUFFICIENT", 0, rows

    # Thin contract check -- skipped near expiry/rollover, since low
    # window-median volume there reflects timing, not real illiquidity
    avg_c = rows[0].get("avg_contracts", 9999)
    if not skip_volume_check and avg_c < MIN_CONTRACTS_PER_DAY:
        return "THIN", 0, rows

    # OI significance threshold -- rollover day excluded from the sum
    pos_oi      = sum(r["oi_chg"] for r in rows
                       if r["oi_chg"] > 0 and r["date"] != rollover_exclude) or 1
    oi_threshold = max(pos_oi * (OI_SIGNIFICANCE_PCT / 100), 1)
    avg_day_c   = max(avg_c, 1)

    labels = []
    for i in range(1, len(rows)):
        pu  = rows[i]["close"]  >= rows[i-1]["close"]
        chg = rows[i]["oi_chg"]
        vol = rows[i].get("day_contracts", 0)

        if rows[i]["date"] == rollover_exclude:
            # Mechanical rollover spike -- still displayed, but excluded
            # from streak-counting the same way a NOISE day is.
            labels.append("NOISE")
            continue

        oi_significant = abs(chg) >= oi_threshold
        vol_ok         = True if skip_volume_check else (vol >= avg_day_c * VOL_RATIO_MIN)

        if not oi_significant:
            # OI change too small to read — genuine noise, skip day
            labels.append("NOISE")
        elif pu and chg > 0:
            # Price UP + OI UP = Long buildup (full conviction if vol_ok, weak if not)
            labels.append("LONG" if vol_ok else "LONG_WEAK")
        elif not pu and chg > 0:
            # Price DOWN + OI UP = Short buildup
            labels.append("SHORT" if vol_ok else "SHORT_WEAK")
        elif pu:
            # Price UP + OI DOWN = Short covering
            labels.append("SC")
        else:
            # Price DOWN + OI DOWN = Long unwinding
            labels.append("LU")

    # WEAK signals (low volume) count for direction but need FULL days to confirm
    # Collapse LONG_WEAK→LONG and SHORT_WEAK→SHORT for streak counting
    # but a WEAK opposing signal still breaks the streak
    meaningful = [l for l in labels if l != "NOISE"]
    if not meaningful:
        return "MIXED", 0, rows[-5:]

    # For streak: use base direction (strip _WEAK suffix)
    def base(l): return l.replace("_WEAK","")

    latest_base = base(meaningful[-1])
    consec = 0
    for l in reversed(meaningful):
        if base(l) == latest_base:
            consec += 1
        else:
            break  # opposing or different signal breaks streak

    # Only confirm if streak includes at least one full-volume day
    streak_labels  = meaningful[-consec:]
    has_full_signal = any(l == latest_base for l in streak_labels)

    if latest_base in ("LONG","SHORT","LU","SC") and consec >= OI_MIN_DAYS and has_full_signal:
        return latest_base, consec, rows[-5:]
    return "MIXED", consec, rows[-5:]


def classify_del(avg_del: float, last_del: float,
                 direction: str) -> bool:
    if direction == "LONG":
        return avg_del >= LONG_DEL_MIN
    if direction == "SHORT":
        return avg_del <= SHORT_DEL_MAX
    return False


# ================================================================
#  DISPLAY
# ================================================================

W = 65
def sep(c="─"): print(c * W)


# ================================================================
#  RESULTS DATE LOOKUP  (NSE announcements API)
# ================================================================

_results_cache = {}

_nse_session = None   # curl_cffi session reused across all symbol lookups

def _get_nse_session():
    """Build a curl_cffi Chrome-impersonated session for NSE API calls."""
    global _nse_session
    if _nse_session is not None:
        return _nse_session
    try:
        from curl_cffi import requests as _cffi
        s = _cffi.Session(impersonate="chrome120")
        s.headers.update({
            "User-Agent"      : "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept"          : "application/json, text/plain, */*",
            "Accept-Language" : "en-US,en;q=0.9",
            "Referer"         : "https://www.nseindia.com/",
        })
        # Warm-up to establish cookies
        s.get("https://www.nseindia.com", timeout=10)
        time.sleep(1)
        _nse_session = s
        return s
    except Exception:
        return None


def get_next_result_date(symbol: str) -> str | None:
    """
    Fetch next results / board meeting date from NSE event-calendar API.
    Endpoint: /api/event-calendar?symbol=SYMBOL
    Response: list of {symbol, company, purpose, bm_desc, date}
    date format: DD-Mon-YYYY  e.g. "06-Aug-2026"
    Cached per session.
    """
    if symbol in _results_cache:
        return _results_cache[symbol]

    s = _get_nse_session()
    if s is None:
        _results_cache[symbol] = None
        return None

    url = f"https://www.nseindia.com/api/event-calendar?symbol={symbol}"
    try:
        r = s.get(url, timeout=12)
        if r.status_code == 200 and len(r.content) > 50:
            events  = r.json()   # list of event dicts
            today   = datetime.now().date()
            upcoming = []
            for e in events:
                dt_str  = (e.get("date") or "").strip()
                purpose = (e.get("purpose") or e.get("bm_desc") or "").lower()
                if not dt_str:
                    continue
                try:
                    dt = datetime.strptime(dt_str, "%d-%b-%Y").date()
                except Exception:
                    continue
                if dt < today:
                    continue
                if any(k in purpose for k in
                       ["result", "financial result", "quarterly", "q1","q2","q3","q4",
                        "accounts", "earnings"]):
                    upcoming.append((dt, dt_str))
            if upcoming:
                upcoming.sort()
                _results_cache[symbol] = upcoming[0][1]
                return _results_cache[symbol]
        time.sleep(0.3)
    except Exception:
        pass

    _results_cache[symbol] = None
    return None


def results_alert(symbol: str, direction: str) -> str:
    """
    Return a results warning string if board meeting is within 7 days.
    Empty string if no upcoming results found or date is far away.
    """
    rd = get_next_result_date(symbol)
    if rd is None:
        return ""
    try:
        dt = datetime.strptime(rd[:11].strip(), "%d-%b-%Y").date()
    except Exception:
        return ""
    days_away = (dt - datetime.now().date()).days
    if days_away < 0:
        return ""
    if days_away == 0:
        return f"  ⚠️  RESULTS TODAY ({rd}) — event risk, do not enter"
    if days_away <= 3:
        return f"  ⚠️  RESULTS IN {days_away}d ({rd}) — high event risk, wait for post-results signal"
    if days_away <= 7:
        return f"  ⚠️  RESULTS IN {days_away}d ({rd}) — reduce position size / wait"
    return ""


def show_result(r: dict):
    icon  = {"LONG": "✅", "SHORT": "🔴",
             "LU"  : "↘ ", "SC"   : "↗ "}.get(r["dir"], "⚠ ")
    # classify_del() only evaluates a real threshold for LONG/SHORT — for
    # LU/SC it always returns False, so the confirmed/weak-delivery label
    # would be misleading there. Only show the verdict where it's meaningful.
    if r["dir"] in ("LONG", "SHORT"):
        label = "confirmed" if r["del_ok"] else "weak delivery"
        label_str = f"  [{label}]"
    else:
        label_str = ""
    vol_str = f"  |  vol avg={r.get('avg_vol',0)}L  last={r.get('last_vol',0)}L"
    print(f"\n  {icon}  {r['sym']:<13} {r['dir']} ×{r['n']}d "
          f"│ del avg={r['avg_del']}%  last={r['last_del']}%{label_str}{vol_str}")

    # Net OI over displayed window
    net_oi = sum(row["oi_chg"] for row in r["oi_rows"])
    net_arrow = "↑" if net_oi > 0 else "↓"
    net_label = "net OI positive ✅" if net_oi > 0 else "net OI negative ⚠️  (more positions closed than opened)"
    print(f"       Net OI (5d): {net_oi:>+15,} {net_arrow}  {net_label}")

    alert = results_alert(r["sym"], r["dir"])
    if alert:
        print(alert)
    print("       OI trend  (vol = futures contracts traded that day — "
          "can be deceptive around expiry, reference only):")
    prev = None
    for row in r["oi_rows"]:
        a = "↑" if row["oi_chg"] > 0 else "↓"
        p = ("▲" if row["close"] >= prev else "▼") if prev else " "
        prev = row["close"]
        vol = row.get("day_contracts", 0)
        print(f"         {row['date']:7s}  ₹{row['close']:>8.2f}{p}  "
              f"OI chg {row['oi_chg']:>+13,} {a}  vol {vol:>8,}")


def detect_unconfirmed_signal(rows: list, skip_volume_check: bool = False,
                               rollover_exclude: str = None):
    """
    Check if the MOST RECENT day alone shows a very strong OI buildup —
    OI rising by at least UNCONFIRMED_OI_MULTIPLIER times this stock's own
    typical (median) daily OI move, with volume at/above its own average
    (UNLESS skip_volume_check is True near expiry/rollover, in which case
    only the OI multiplier + price direction decide it).
    This is a single-day, unconfirmed read (unlike LONG/SHORT which need
    OI_MIN_DAYS consecutive days) — used only to flag stocks worth
    watching for a possible 2nd confirming day tomorrow.

    `rollover_exclude` (e.g. "24-Aug", the trading day right before
    PREV_EXPIRY_DATE) is excluded from the historical median -- its OI
    change is a mechanical rollover spike, not typical daily movement,
    and would otherwise inflate the baseline every other day is judged
    against. If `rollover_exclude` IS today, this returns None outright
    (a rollover-day spike isn't genuine single-day conviction either).

    Returns a dict describing the spike, or None if it doesn't qualify.
    Direction is inferred from today's price move: price up -> "LONG",
    price down -> "SHORT" (fresh buildup only; OI must be RISING).
    """
    if not rows or len(rows) < 3:
        return None   # need at least a couple of history days for a median

    if rollover_exclude is not None and rows[-1]["date"] == rollover_exclude:
        return None   # today IS the rollover day -- not genuine conviction

    history   = rows[:-1]
    hist_chgs = [abs(r["oi_chg"]) for r in history
                 if r["oi_chg"] != 0 and r["date"] != rollover_exclude]
    if not hist_chgs:
        return None
    hist_chgs.sort()
    median_chg = hist_chgs[len(hist_chgs)//2]
    if median_chg <= 0:
        return None

    today     = rows[-1]
    yesterday = rows[-2]
    oi_chg    = today["oi_chg"]
    if oi_chg <= 0:
        return None   # only interested in fresh OI BUILDUP, not unwinding

    ratio = oi_chg / median_chg
    if ratio < UNCONFIRMED_OI_MULTIPLIER:
        return None

    avg_c = today.get("avg_contracts", 0)
    day_c = today.get("day_contracts", 0)
    if not skip_volume_check:
        if avg_c <= 0:
            return None
        vol_ratio = day_c / avg_c
        if vol_ratio < UNCONFIRMED_VOL_MIN:
            return None
    else:
        vol_ratio = (day_c / avg_c) if avg_c > 0 else 0.0

    price_up  = today["close"] >= yesterday["close"]
    price_pct = (
        (today["close"] - yesterday["close"]) / yesterday["close"] * 100
    ) if yesterday["close"] else 0.0

    return dict(
        direction     = "LONG" if price_up else "SHORT",
        date          = today["date"],
        close         = today["close"],
        price_pct     = price_pct,
        oi_chg        = oi_chg,
        ratio         = ratio,
        day_contracts = day_c,
        vol_pct       = vol_ratio * 100,
    )


def show_unconfirmed(u: dict):
    icon  = "🔻" if u["direction"] == "SHORT" else "🔹"
    arrow = "▼"  if u["direction"] == "SHORT" else "▲"
    vol_str = f"  |  vol avg={u.get('avg_vol',0)}L  last={u.get('last_vol',0)}L"
    print(f"\n  {icon}  {u['sym']:<13} {u['direction']} (1d, unconfirmed) "
          f"│ del avg={u['avg_del']}%  last={u['last_del']}%{vol_str}")
    print(f"       {u['date']:7s}  ₹{u['close']:>10.2f}{arrow} "
          f"({u['price_pct']:+.2f}%)  OI chg {u['oi_chg']:>+13,} ↑  "
          f"({u['ratio']:.1f}x stock's own median day move)")
    print(f"       Volume: {u['day_contracts']:,} contracts "
          f"({u['vol_pct']:.0f}% of avg — passes)")

    if u.get("chain"):
        print()
        print(u["chain"])


def show_watch(r: dict):
    print(f"  ⚠   {r['sym']:<13} {r['dir']} ×{r['n']}d "
          f"│ del avg={r['avg_del']}%")


# ================================================================
#  MAIN SCREENER
# ================================================================

def debug_kite(symbol="POWERGRID"):
    """Print raw Kite historical data for one stock to diagnose OI units."""
    try:
        kite = get_kite()
    except RuntimeError as e:
        print(f"  ❌  {e}"); return

    token, lot_size = get_futures_token(kite, symbol, EXPIRY_DATE)
    if token is None:
        print(f"  ❌  {symbol} not found"); return

    print(f"\n  {symbol}  token={token}  lot_size_from_kite={lot_size}\n")
    dates   = trading_dates(TRADING_DAYS)
    from_dt = datetime.combine(dates[0], datetime.min.time())
    to_dt   = datetime.combine(dates[-1], datetime.min.time())
    raw     = kite.historical_data(token, from_dt, to_dt, "day", oi=True)

    print(f"  {'Date':<12} {'Close':>10} {'Volume':>15} {'OI raw':>18}  OI chg")
    prev_oi = None
    for r in raw:
        chg = (r["oi"] - prev_oi) if prev_oi is not None else 0
        print(f"  {str(r['date'])[:10]:<12} {r['close']:>10.2f} "
              f"{r['volume']:>15,} {r['oi']:>18,}  {chg:>+15,}")
        prev_oi = r["oi"]

    print(f"\n  lot_size from kite.instruments = {lot_size}")
    print(f"  First raw OI = {raw[0]['oi']:,}")
    print(f"  First raw OI / lot_size = {raw[0]['oi'] / max(lot_size,1):,.1f}")
    print("\n  Compare OI chg column with NSE FUTSTK page to confirm units.")


# ================================================================
#  HTML REPORT  (replaces console text dump for the RESULTS section)
# ================================================================

def _esc(x) -> str:
    return html_lib.escape(str(x))


def _oi_trend_html(oi_rows: list) -> str:
    lines = []
    prev = None
    for row in oi_rows:
        arrow_oi = "up" if row["oi_chg"] > 0 else "down"
        sym_oi   = "&uarr;" if row["oi_chg"] > 0 else "&darr;"
        p_sym    = ("&#9650;" if row["close"] >= prev else "&#9660;") if prev is not None else ""
        prev = row["close"]
        vol = row.get("day_contracts", 0)
        rollover_tag = (
            ' <span class="note">(rollover day &mdash; excluded from streak/threshold calcs)</span>'
            if row.get("is_rollover") else ""
        )
        lines.append(
            f'<div>{_esc(row["date"])}&nbsp; &#8377;{row["close"]:.2f}{p_sym}&nbsp; '
            f'OI chg&nbsp;<span class="{arrow_oi}">{row["oi_chg"]:+,} {sym_oi}</span>&nbsp; '
            f'vol&nbsp;{vol:,}{rollover_tag}</div>'
        )
    return "\n".join(lines)


def _confirmed_card_html(r: dict) -> str:
    dir_cls  = "short" if r["dir"] == "SHORT" else "long"
    label    = "confirmed" if r["del_ok"] else "weak delivery"
    net_oi   = sum(row["oi_chg"] for row in r["oi_rows"])
    net_cls  = "pos" if net_oi > 0 else "neg"
    net_note = "net OI positive" if net_oi > 0 else "net OI negative (more positions closed than opened)"
    alert    = results_alert(r["sym"], r["dir"])
    alert_html = f'<div class="alert">{_esc(alert.strip())}</div>' if alert else ""
    trend = _oi_trend_html(r["oi_rows"])

    return (
        '\n      <div class="stock">\n'
        '        <div class="row1">\n'
        f'          <span><span class="sym">{_esc(r["sym"])}</span>'
        f'<span class="dir {dir_cls}">{r["dir"]} &times;{r["n"]}d</span></span>\n'
        f'          <span class="del">del avg {r["avg_del"]}% &middot; last {r["last_del"]}% &middot; {label}'
        f' &nbsp;|&nbsp; vol avg {r.get("avg_vol",0)}L &middot; last {r.get("last_vol",0)}L</span>\n'
        '        </div>\n'
        f'        {alert_html}\n'
        f'        <div class="netoi {net_cls}">Net OI (5d): {net_oi:+,} &mdash; {net_note}</div>\n'
        '        <div class="oitrend">\n'
        f'          {trend}\n'
        '        </div>\n'
        '      </div>'
    )


def _lu_sc_card_html(r: dict) -> str:
    dir_cls = "short" if r["dir"] == "SC" else "long"
    note = ("Price falling, longs exiting. No fresh short conviction either."
            if r["dir"] == "LU" else
            "Price rising but shorts closing. Possible short-covering bounce, not fresh long conviction.")
    return (
        '\n      <div class="stock">\n'
        '        <div class="row1">\n'
        f'          <span><span class="sym">{_esc(r["sym"])}</span>'
        f'<span class="dir {dir_cls}">{r["dir"]} &times;{r["n"]}d</span></span>\n'
        f'          <span class="del">del avg {r["avg_del"]}% &middot; last {r["last_del"]}%</span>\n'
        '        </div>\n'
        f'        <div class="oitrend"><div class="note">{_esc(note)}</div></div>\n'
        '      </div>'
    )


def _unconfirmed_card_html(u: dict) -> str:
    dir_cls = "short" if u["direction"] == "SHORT" else "long"
    arrow   = "&#9660;" if u["direction"] == "SHORT" else "&#9650;"
    return (
        '\n      <div class="stock">\n'
        '        <div class="row1">\n'
        f'          <span><span class="sym">{_esc(u["sym"])}</span>'
        f'<span class="dir {dir_cls}">{u["direction"]} (1d, unconfirmed)</span></span>\n'
        f'          <span class="del">del avg {u["avg_del"]}% &middot; last {u["last_del"]}%'
        f' &nbsp;|&nbsp; vol avg {u.get("avg_vol",0)}L &middot; last {u.get("last_vol",0)}L</span>\n'
        '        </div>\n'
        '        <div class="oitrend">\n'
        f'          <div>{_esc(u["date"])}&nbsp; &#8377;{u["close"]:.2f}{arrow} ({u["price_pct"]:+.2f}%)&nbsp;\n'
        f'          OI chg <span class="up">{u["oi_chg"]:+,} &uarr;</span>&nbsp;\n'
        f'          ({u["ratio"]:.1f}x own median)</div>\n'
        f'          <div>Volume(fut): {u["day_contracts"]:,} contracts ({u["vol_pct"]:.0f}% of avg &mdash; passes)</div>\n'
        '        </div>\n'
        '      </div>'
    )


def _watch_card_html(r: dict) -> str:
    return (f'<div class="stock"><span class="sym">{_esc(r["sym"])}</span> '
            f'<span class="del">del avg {r["avg_del"]}%</span></div>')


def _section_html(title: str, tag: str, cards_html: str,
                   note: str = "", empty_msg: str = "", open_default: bool = False) -> str:
    if not cards_html:
        if not empty_msg:
            return ""
        return f'<div class="empty-msg">{_esc(empty_msg)}</div>'
    open_attr = " open" if open_default else ""
    note_html = f'<div class="section-note">{_esc(note)}</div>' if note else ""
    return (
        f'\n  <details{open_attr}><summary>{title} <span class="tag">{_esc(tag)}</span></summary>\n'
        '    <div class="body-inner">\n'
        f'      {note_html}\n'
        f'      {cards_html}\n'
        '    </div>\n'
        '  </details>'
    )


def build_html_report(now: datetime, expiry: str, total: int,
                       confirmed_long: list, confirmed_short: list,
                       lu_list: list, sc_list: list,
                       unconfirmed_short: list, unconfirmed_long: list,
                       watch: list, nodata: list,
                       skip_volume_check: bool = False,
                       volume_excluded: int = 0) -> str:
    """Assemble the full self-contained HTML report (no external assets)."""

    long_cards  = "".join(_confirmed_card_html(r) for r in confirmed_long)
    short_cards = "".join(_confirmed_card_html(r) for r in confirmed_short)
    uns_cards   = "".join(_unconfirmed_card_html(u) for u in unconfirmed_short)
    unl_cards   = "".join(_unconfirmed_card_html(u) for u in unconfirmed_long)
    nodata_html = (f'<div class="empty-msg">Skipped: {_esc(", ".join(nodata))}</div>'
                   if nodata else "")
    # lu_list / sc_list / watch are still computed upstream (for internal
    # bookkeeping) but are no longer rendered in the report.

    sections = []
    sections.append(_section_html("&#9989; SWING LONG", f"{len(confirmed_long)} confirmed",
                                   long_cards,
                                   empty_msg="No confirmed swing long setups.",
                                   open_default=True))
    sections.append(_section_html("&#128308; SWING SHORT", f"{len(confirmed_short)} confirmed",
                                   short_cards,
                                   empty_msg="No confirmed swing short setups.",
                                   open_default=True))
    sections.append(_section_html(
        "&#9888;&#65039; UNCONFIRMED SWING SHORT",
        f"1-day spike &middot; {len(unconfirmed_short)} stocks",
        uns_cards,
        note=(f"Single-day OI surge >= {UNCONFIRMED_OI_MULTIPLIER:.0f}x stock's own "
              "typical daily move. Not yet confirmed - needs a 2nd SHORT day to graduate."),
        empty_msg="No unconfirmed swing short spikes."))
    sections.append(_section_html(
        "&#9888;&#65039; UNCONFIRMED SWING LONG",
        f"1-day spike &middot; {len(unconfirmed_long)} stocks",
        unl_cards,
        note=(f"Single-day OI surge >= {UNCONFIRMED_OI_MULTIPLIER:.0f}x stock's own "
              "typical daily move. Not yet confirmed - needs a 2nd LONG day to graduate."),
        empty_msg="No unconfirmed swing long spikes."))

    sections_html = "\n".join(s for s in sections if s)
    meta_time = now.strftime("%d %b %Y") + " \u00b7 " + now.strftime("%H:%M IST")

    css = (
        ":root{--bg:#12151a;--panel:#1a1e26;--line:#2a2f3a;--ink:#e7e5df;--dim:#8b93a3;"
        "--amber:#d4a24c;--green:#4caf7d;--red:#e0644f;"
        "--mono:ui-monospace,\"SFMono-Regular\",\"JetBrains Mono\",Consolas,monospace;"
        "--sans:system-ui,-apple-system,\"Segoe UI\",Roboto,sans-serif;}"
        "*{box-sizing:border-box;}"
        "body{margin:0;background:var(--bg);color:var(--ink);font-family:var(--sans);"
        "line-height:1.5;padding:24px 16px 80px;}"
        ".wrap{max-width:900px;margin:0 auto;}"
        "header{display:flex;flex-wrap:wrap;gap:10px 22px;align-items:baseline;"
        "border-bottom:1px solid var(--line);padding-bottom:16px;margin-bottom:18px;}"
        "header h1{font-family:var(--mono);font-size:15px;letter-spacing:.06em;"
        "text-transform:uppercase;color:var(--amber);margin:0;font-weight:600;}"
        "header .meta{font-family:var(--mono);font-size:12.5px;color:var(--dim);}"
        ".expiry-banner{font-family:var(--mono);font-size:13px;font-weight:700;"
        "color:#ffffff;background:var(--red);border:1px solid var(--red);"
        "border-radius:6px;padding:10px 14px;margin-bottom:18px;letter-spacing:.02em;}"
        ".strip{display:grid;grid-template-columns:repeat(auto-fit,minmax(128px,1fr));"
        "gap:1px;background:var(--line);border:1px solid var(--line);border-radius:6px;"
        "overflow:hidden;margin-bottom:28px;}"
        ".strip div{background:var(--panel);padding:12px 14px;}"
        ".strip .n{font-family:var(--mono);font-size:22px;font-weight:600;}"
        ".strip .l{font-size:11px;color:var(--dim);text-transform:uppercase;"
        "letter-spacing:.05em;margin-top:2px;}"
        ".strip .short .n{color:var(--red);} .strip .long .n{color:var(--green);} "
        ".strip .unc .n{color:var(--amber);}"
        ".excluded-note{font-family:var(--mono);font-size:11.5px;color:var(--dim);"
        "padding:8px 12px;margin-bottom:18px;border:1px dashed var(--line);"
        "border-radius:6px;}"
        "details{margin-bottom:10px;}"
        "details > summary{cursor:pointer;list-style:none;padding:11px 14px;"
        "background:var(--panel);border:1px solid var(--line);border-radius:6px;"
        "display:flex;justify-content:space-between;align-items:center;"
        "font-family:var(--mono);font-size:13px;}"
        "details > summary::-webkit-details-marker{display:none;}"
        "details > summary .tag{color:var(--dim);font-weight:400;}"
        "details[open] > summary{border-radius:6px 6px 0 0;border-bottom:none;}"
        ".body-inner{border:1px solid var(--line);border-top:none;"
        "border-radius:0 0 6px 6px;padding:4px 14px 12px;}"
        ".section-note{font-family:var(--mono);font-size:11.5px;color:var(--dim);"
        "padding:8px 0 4px;border-bottom:1px solid var(--line);margin-bottom:4px;}"
        ".stock{padding:12px 0;border-top:1px solid var(--line);}"
        ".stock:first-child{border-top:none;}"
        ".row1{display:flex;justify-content:space-between;align-items:baseline;"
        "flex-wrap:wrap;gap:6px;}"
        ".sym{font-family:var(--mono);font-weight:600;font-size:14px;}"
        ".dir{font-family:var(--mono);font-size:12px;margin-left:8px;}"
        ".dir.short{color:var(--red);} .dir.long{color:var(--green);}"
        ".del{font-family:var(--mono);font-size:11.5px;color:var(--dim);}"
        ".alert{font-family:var(--mono);font-size:11.5px;color:var(--amber);margin-top:4px;}"
        ".oitrend{font-family:var(--mono);font-size:12px;color:var(--dim);"
        "margin-top:6px;display:grid;gap:2px;}"
        ".oitrend .up{color:var(--green);} .oitrend .down{color:var(--red);}"
        ".oitrend .note{color:var(--ink);}"
        ".netoi{font-family:var(--mono);font-size:12px;margin-top:4px;}"
        ".netoi.neg{color:var(--red);} .netoi.pos{color:var(--green);}"
        ".empty-msg{font-family:var(--mono);font-size:12.5px;color:var(--dim);padding:8px 2px;}"
        "footer{text-align:center;color:var(--dim);font-family:var(--mono);"
        "font-size:11px;margin-top:36px;}"
    )

    html_out = (
        '<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="UTF-8">\n'
        f'<title>NSE F&amp;O Screener - {_esc(now.strftime("%d %b %Y"))}</title>\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f'<style>{css}</style>\n</head>\n<body>\n<div class="wrap">\n'
        '  <header>\n    <h1>NSE F&amp;O Screener</h1>\n'
        f'    <span class="meta">{_esc(meta_time)}</span>\n'
        f'    <span class="meta">Expiry {_esc(expiry)}</span>\n'
        f'    <span class="meta">{total} stocks scanned</span>\n  </header>\n\n'
        + (f'  <div class="expiry-banner">&#9888; EXPIRY WINDOW ACTIVE &mdash; futures '
           f'volume NOT used for classification (OI + Price + Delivery only). Volume is '
           f'still shown below for reference, but it can be deceptive around expiry.</div>\n\n'
           if skip_volume_check else '')
        + '  <div class="strip">\n'
        f'    <div class="long"><div class="n">{len(confirmed_long)}</div><div class="l">Confirmed long</div></div>\n'
        f'    <div class="short"><div class="n">{len(confirmed_short)}</div><div class="l">Confirmed short</div></div>\n'
        f'    <div class="unc"><div class="n">{len(unconfirmed_short)+len(unconfirmed_long)}</div><div class="l">Unconfirmed spikes</div></div>\n'
        '  </div>\n\n'
        + (f'  <div class="excluded-note">{volume_excluded} stock'
           f'{"s" if volume_excluded != 1 else ""} excluded &mdash; last volume '
           f'below {VOLUME_CONVICTION_MIN_RATIO*100:.0f}% of average</div>\n\n'
           if volume_excluded > 0 else '')
        + f'  {sections_html}\n'
        f'  {nodata_html}\n\n'
        '  <footer>Generated locally from Kite Connect + NSE archive data &middot; not investment advice</footer>\n'
        '</div>\n</body>\n</html>'
    )
    return html_out


def run():
    now     = datetime.now()
    symbols = [s for ss in WATCHLIST.values() for s in ss]
    dates   = trading_dates(TRADING_DAYS)

    skip_volume_check = in_expiry_window(dates[-1], PREV_EXPIRY_DATE, EXPIRY_DATE)

    # The trading day right before PREV_EXPIRY_DATE sees a mechanical
    # rollover OI spike on the CURRENT contract (everyone closing out the
    # old contract and opening this one at once) -- not multi-day
    # conviction. Still displayed in the OI trend, but excluded from the
    # significance threshold, per-day labeling, and unconfirmed-spike
    # median calculations so it doesn't skew every other day's reading.
    try:
        prev_exp = datetime.strptime(PREV_EXPIRY_DATE, "%d-%b-%Y").date()
        rollover_exclude = subtract_trading_days(prev_exp, 1).strftime("%d-%b")
    except Exception:
        rollover_exclude = None

    sep("═")
    print(f"  NSE FNO SCREENER  │  {now.strftime('%d %b %Y  %H:%M')}  │  Expiry: {EXPIRY_DATE}")
    print(f"  Lookback: {', '.join(d.strftime('%d %b') for d in dates)}")
    if now.hour < 18:
        print("  ⚠  Before 6 PM — today's data not yet included. Rerun after 6 PM.")
    if skip_volume_check:
        print("\033[1;31m  ⚠ EXPIRY WINDOW ACTIVE — futures volume NOT used for "
              "classification (OI + Price + Delivery only). Volume is still shown "
              "below for reference, but it can be deceptive around expiry.\033[0m")
    sep("═")

    # Authenticate
    print("\n  Connecting to Kite...")
    try:
        kite = get_kite()
        print("  ✅  Authenticated\n")
    except RuntimeError as e:
        print(f"  ❌  {e}")
        return

    from_dt = datetime.combine(dates[0],  datetime.min.time())
    to_dt   = datetime.combine(dates[-1], datetime.min.time())

    # Download delivery data quietly
    print("  Loading data...", end="", flush=True)
    del_cache = {}
    for d in dates:
        df = get_eq_bhavcopy(d)
        if df is not None:
            del_cache[d] = df
    print(f" delivery ✓  |  scanning {len(symbols)} stocks...", flush=True)

    # Build delivery lookup
    def delivery_for(sym):
        """
        Returns (avg_del%, last_del%, avg_vol_lakhs, last_vol_lakhs) over the
        same 5-day cash-market window. Volume is CASH-market total traded
        quantity (TTL_TRD_QNTY from the NSE bhavcopy) -- informational only,
        no threshold attached, shown alongside delivery for reference.
        """
        pcts = []
        vols  = []
        sc_name = dc_name = sr_name = vc_name = None
        for d in dates[-5:]:
            df = del_cache.get(d)
            if df is None:
                continue
            if sc_name is None:
                sc_name = next((c for c in df.columns
                                if c.strip().upper() == "SYMBOL"), None)
                sr_name = next((c for c in df.columns
                                if c.strip().upper() == "SERIES"), None)
                dc_name = next((c for c in df.columns
                                if "DELIV_PER" in c.upper()
                                or ("DLY" in c.upper() and "TRADED" in c.upper())), None)
                vc_name = next((c for c in df.columns
                                if "TRD_QNTY" in c.upper()), None)
            if not sc_name or not dc_name:
                continue
            sub = df[df[sr_name].str.strip() == "EQ"] if sr_name else df
            row = sub[sub[sc_name].str.strip() == sym]
            if not row.empty:
                try:
                    pcts.append(float(str(row.iloc[0][dc_name])
                                .replace(",","").replace("%","")))
                except Exception:
                    pass
                if vc_name:
                    try:
                        vols.append(float(str(row.iloc[0][vc_name]).replace(",","")))
                    except Exception:
                        pass
        avg_del  = round(sum(pcts)/len(pcts), 1) if pcts else 0.0
        last_del = round(pcts[-1], 1)            if pcts else 0.0
        avg_vol  = round((sum(vols)/len(vols)) / 1e5, 1) if vols else 0.0   # lakhs
        last_vol = round(vols[-1] / 1e5, 1)              if vols else 0.0   # lakhs
        return avg_del, last_del, avg_vol, last_vol

    # Scan F&O signals (quiet)
    confirmed_long, confirmed_short = [], []
    lu_list, sc_list, watch, nodata = [], [], [], []
    unconfirmed_short, unconfirmed_long = [], []
    volume_excluded = 0
    cur_sec = ""

    for sector, sym in [(s, x) for s, xs in WATCHLIST.items() for x in xs]:
        if sector != cur_sec:
            cur_sec = sector

        # Get futures token + lot size from Kite instruments
        token, lot_size = get_futures_token(kite, sym, EXPIRY_DATE)
        if token is None:
            nodata.append(sym)
            continue

        # Fetch historical data (price + OI)
        rows = get_fo_history_kite(kite, sym, token, lot_size,
                                   from_dt, to_dt)
        time.sleep(0.35)   # Kite rate limit: 3 req/sec

        # Tag the rollover day directly on each row dict (mutated in place,
        # so the tag survives into oi_rows/display_rows below without
        # needing to thread rollover_exclude through the HTML renderers)
        if rollover_exclude:
            for r in rows:
                r["is_rollover"] = (r["date"] == rollover_exclude)

        # Classify only the most recent 5 days so display = classification window
        signal, consec, oi_rows = classify_oi(rows[-5:] if len(rows) > 5 else rows,
                                                   skip_volume_check=skip_volume_check,
                                                   rollover_exclude=rollover_exclude)

        if signal == "INSUFFICIENT":
            print("  ⚠  no data")
            nodata.append(sym)
            continue
        if signal == "THIN":
            avg_c = rows[0].get("avg_contracts", 0) if rows else 0
            nodata.append(sym)
            continue
        # Single-day unconfirmed spike check — only meaningful for stocks
        # that HAVEN'T already cleared the stronger 2-day LONG/SHORT bar
        # (MIXED / LU / SC are all "not yet 2-day confirmed" territory)
        if signal in ("MIXED", "LU", "SC"):
            spike = detect_unconfirmed_signal(rows, skip_volume_check=skip_volume_check,
                                               rollover_exclude=rollover_exclude)
            if spike:
                avg_del_u, last_del_u, avg_vol_u, last_vol_u = delivery_for(sym)
                if passes_volume_filter(avg_vol_u, last_vol_u):
                    urec = dict(sym=sym, avg_del=avg_del_u, last_del=last_del_u,
                                avg_vol=avg_vol_u, last_vol=last_vol_u, **spike)
                    if spike["direction"] == "SHORT":
                        unconfirmed_short.append(urec)
                    else:
                        unconfirmed_long.append(urec)
                else:
                    volume_excluded += 1

        if signal == "MIXED":
            continue

        # Delivery check
        avg_del, last_del, avg_vol, last_vol = delivery_for(sym)
        del_ok = classify_del(avg_del, last_del, signal)

        rec = dict(sym=sym, dir=signal, n=consec, oi_rows=oi_rows,
                   avg_del=avg_del, last_del=last_del, del_ok=del_ok,
                   avg_vol=avg_vol, last_vol=last_vol)

        if signal == "LONG" and del_ok:
            if passes_volume_filter(avg_vol, last_vol):
                confirmed_long.append(rec)
            else:
                volume_excluded += 1
        elif signal == "SHORT" and del_ok:
            if passes_volume_filter(avg_vol, last_vol):
                confirmed_short.append(rec)
            else:
                volume_excluded += 1
        elif signal == "LU":
            lu_list.append(rec)
        elif signal == "SC":
            sc_list.append(rec)
        else:
            watch.append(rec)

    # ── Results ────────────────────────────────────────────────
    total = len(confirmed_long)+len(confirmed_short)+len(lu_list)+len(sc_list)+len(watch)+len(nodata)
    print(f"  Done. {total} stocks scanned. Building report...")

    report_html = build_html_report(
        now, EXPIRY_DATE, total,
        confirmed_long, confirmed_short,
        lu_list, sc_list,
        unconfirmed_short, unconfirmed_long,
        watch, nodata,
        skip_volume_check=skip_volume_check,
        volume_excluded=volume_excluded
    )
    script_label = os.path.splitext(os.path.basename(__file__))[0]
    report_path  = os.path.abspath(f"screener_report_{script_label}_{now:%Y%m%d_%H%M}.html")
    report_url  = Path(report_path).as_uri()   # proper file:// URL — safe with
                                                # spaces/backslashes, pasteable
                                                # into any browser's address bar
    with open(report_path, "w", encoding="utf-8") as rf:
        rf.write(report_html)

    print(f"  ✅  Report saved: {report_path}")
    print(f"  🔗  Reopen anytime at: {report_url}")
    try:
        webbrowser.open(report_url)
        print("  Opening in browser...")
    except Exception:
        print("  Could not auto-open browser — open the URL above manually.")

    print()
    sep("═")
    print("  NEXT → TradingView daily chart  RSI 14")
    print("  LONG  → enter RSI 50–70  │  wait if RSI > 75")
    print("  SHORT → enter RSI 30–50  │  wait if RSI < 25")
    sep("═")
    print()


# ================================================================

if __name__ == "__main__":
    if "--login" in sys.argv:
        do_login()
    elif "--debug" in sys.argv:
        sym = next((a for a in sys.argv[1:] if not a.startswith("-")), "POWERGRID")
        debug_kite(sym)
    elif "--debug-results" in sys.argv:
        sym = next((a for a in sys.argv[1:] if not a.startswith("-")), "LUPIN")
        print(f"\n  Testing NSE endpoints for {sym}...")
        s = _get_nse_session()
        if s is None:
            print("  ❌ No curl_cffi session"); sys.exit()
        from datetime import date as _d
        today   = _d.today().strftime("%d-%m-%Y")
        future  = (_d.today().replace(year=_d.today().year+1)).strftime("%d-%m-%Y")
        urls = [
            f"https://www.nseindia.com/api/quote-equity?symbol={sym}&section=corp_info",
            f"https://www.nseindia.com/api/corporateActions?index=equities&symbol={sym}&from={today}&to={future}",
            f"https://www.nseindia.com/api/event-calendar?symbol={sym}",
            f"https://www.nseindia.com/api/corp-info?symbol={sym}&market=capital&corpType=boardMeeting",
            f"https://www.nseindia.com/api/events?symbol={sym}&category=board-meeting",
            f"https://www.nseindia.com/api/company-corp-announcements?symbol={sym}&issuer=&subject=Board+Meeting&from=&to=&csvDownload=false&legacyData=false",
        ]
        for url in urls:
            print(f"\n  → {url}")
            try:
                r = s.get(url, timeout=10)
                print(f"     status={r.status_code}  size={len(r.content)}")
                if r.status_code == 200 and len(r.content) > 100:
                    print(f"     body  : {r.text[:400]}")
                    print("     ✅ HIT — this URL works")
                else:
                    print(f"     body  : {r.text[:150]}")
            except Exception as e:
                print(f"     error : {e}")
    else:
        run()
