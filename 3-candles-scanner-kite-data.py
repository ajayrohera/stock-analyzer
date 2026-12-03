#!/usr/bin/env python3
"""
Intraday 3-Candle High/Low Breakout Scanner — Kite Data Edition
──────────────────────────────────────────────────────────────
Live scanner (run after ~09:30 AM IST once the first 3 candles of the day exist).
For each stock in SYMBOLS, pulls today's 5-min candles via Kite Connect and checks:

  - Candle 3's CLOSE vs the HIGH/LOW of candles 1 & 2:
      Bullish breakout → candle 3 close > max(high1, high2)
      Bearish breakout → candle 3 close < min(low1, low2)
  - Volume confirmation: candle 3's volume must be >= 1.2x the higher of
    candle 1 & 2's volume (VOLUME_MULTIPLIER, same rule as the backtester)

Prints:
  - Summary stats (scanned / bullish / bearish / volume-confirmed counts)
  - ALL bullish/bearish candidates, sorted by breakout strength
  - PRIORITY trades: only the volume-confirmed ones, separated out

This mirrors the logic of 3-candles-scanner.py (the yfinance version) but:
  - Uses Kite Connect instead of yfinance (reuses your existing token/login flow)
  - Uses HIGH/LOW of candle 1 & 2 (not close) as the breakout reference level,
    per your preference — same as the reference script
  - Applies the 1.2x volume multiplier from the backtester (stricter than the
    reference script's plain "v3 > v1 and v3 > v2" check)

Setup (one time):
  pip install kiteconnect pandas

Daily workflow:
  1. python nse_fno_screener.py --login     ← if you don't already have a valid token today
  2. python 3candle-scanner-kite-data.py    ← run any time after ~09:30 AM IST

TO CHANGE THE WATCHLIST:
  Edit the SYMBOLS list below.
"""

import os, json, time as time_module
import pandas as pd
from datetime import datetime, timedelta, time
from kiteconnect import KiteConnect

# ================================================================
#  CONFIG
# ================================================================

API_KEY    = "tpwjbkqec6xshvau"              # kite.trade → Apps → API key  (same one used in nse_fno_screener.py)
TOKEN_FILE = "kite_token.json"

VOLUME_MULTIPLIER = 1.2      # candle 3 volume must be >= this × max(candle1_vol, candle2_vol)
MARKET_OPEN = time(9, 15)
RATE_LIMIT_SLEEP = 0.35      # seconds between Kite calls (Kite allows ~3 req/sec)

SYMBOLS = [
    "360ONE","ABB","ABCAPITAL","ADANIENSOL","ADANIENT","ADANIGREEN","ADANIPORTS","ADANIPOWER",
    "ALKEM","AMBER","AMBUJACEM","ANGELONE","APLAPOLLO","APOLLOHOSP","ASHOKLEY","ASIANPAINT",
    "ASTRAL","AUBANK","AUROPHARMA","AXISBANK","BAJAJ-AUTO","BAJAJFINSV","BAJFINANCE","BAJAJHLDNG",
    "BANDHANBNK","BANKBARODA","BANKINDIA","BDL","BEL","BHARATFORG","BHARTIARTL","BHEL","BIOCON",
    "BLUESTARCO","BOSCHLTD","BPCL","BRITANNIA","BSE","CAMS","CANBK","CDSL","CGPOWER","CHOLAFIN",
    "CIPLA","COALINDIA","COCHINSHIP","COFORGE","COLPAL","CONCOR","CROMPTON","CUMMINSIND",
    "DABUR","DALBHARAT","DELHIVERY","DIVISLAB","DIXON","DLF","DMART","DRREDDY",
    "EICHERMOT","ETERNAL","EXIDEIND",
    "FEDERALBNK","FORTIS","FORCEMOT",
    "GAIL","GLENMARK","GMRAIRPORT","GODREJCP","GODREJPROP","GRASIM","GODFRYPHLP",
    "HAL","HAVELLS","HCLTECH","HDFCAMC","HDFCBANK","HDFCLIFE","HEROMOTOCO","HINDALCO",
    "HINDPETRO","HINDUNILVR","HINDZINC","HYUNDAI",
    "ICICIBANK","ICICIGI","ICICIPRULI","IDEA","IDFCFIRSTB","IEX","IIFL","INDHOTEL","INDIANB",
    "INDIGO","INDUSINDBK","INDUSTOWER","INFY","INOXWIND","IOC","IREDA","IRFC","ITC",
    "JINDALSTEL","JIOFIN","JSWENERGY","JSWSTEEL","JUBLFOOD",
    "KALYANKJIL","KAYNES","KEI","KFINTECH","KOTAKBANK","KPITTECH",
    "LAURUSLABS","LICHSGFIN","LICI","LODHA","LT","LTF","LTM","LUPIN",
    "M&M","MANAPPURAM","MANKIND","MARICO","MARUTI","MAXHEALTH","MAZDOCK","MCX","MFSL",
    "MOTHERSON","MPHASIS","MUTHOOTFIN",
    "NATIONALUM","NAUKRI","NBCC","NESTLEIND","NHPC","NMDC","NTPC","NUVAMA","NYKAA",
    "OBEROIRLTY","OFSS","OIL","ONGC",
    "PAGEIND","PATANJALI","PAYTM","PERSISTENT","PETRONET","PFC","PGEL","PHOENIXLTD",
    "PIDILITIND","PIIND","PNB","PNBHOUSING","POLICYBZR","POLYCAB","POWERGRID","POWERINDIA",
    "PPLPHARMA","PREMIERENE","PRESTIGE",
    "RBLBANK","RECLTD","RELIANCE","RVNL",
    "SAIL","SAMMAANCAP","SBICARD","SBILIFE","SBIN","SHREECEM","SHRIRAMFIN","SIEMENS",
    "SOLARINDS","SONACOMS","SRF","SUNPHARMA","SUPREMEIND","SUZLON","SWIGGY",
    "TATACONSUM","TATAELXSI","TMPV","TATAPOWER","TATASTEEL","TATATECH","TCS","TECHM",
    "TIINDIA","TITAN","TORNTPHARM","TORNTPOWER","TRENT","TVSMOTOR",
    "ULTRACEMCO","UNIONBANK","UNITDSPR","UNOMINDA","UPL",
    "VBL","VEDL","VOLTAS",
    "WAAREEENER","WIPRO",
    "YESBANK",
    "ZYDUSLIFE",
]


# ================================================================
#  KITE AUTH  (reuses the same token file as nse_fno_screener.py)
# ================================================================

def get_kite() -> KiteConnect:
    if not API_KEY:
        raise RuntimeError(
            "Set API_KEY at the top of this script (same key used in nse_fno_screener.py)."
        )
    kite = KiteConnect(api_key=API_KEY)

    if not os.path.exists(TOKEN_FILE):
        raise RuntimeError(
            "No token file found. Run your existing login script first:\n"
            "  python nse_fno_screener.py --login"
        )

    with open(TOKEN_FILE) as f:
        data = json.load(f)

    saved_date = datetime.fromisoformat(data["generated_at"])
    now = datetime.now()
    token_valid = (
        saved_date.date() == now.date() and now.hour >= 6
        or saved_date.date() == now.date() - timedelta(days=1) and now.hour < 6
    )
    if not token_valid:
        raise RuntimeError(
            "Token expired. Run:\n  python nse_fno_screener.py --login"
        )

    kite.set_access_token(data["access_token"])
    return kite


# ================================================================
#  INSTRUMENT LOOKUP  (one bulk call, not per-symbol)
# ================================================================

def build_token_map(kite: KiteConnect, symbols: list) -> dict:
    """Return {symbol: instrument_token} for all NSE equity symbols requested."""
    print("  Loading instrument list from Kite...")
    instruments = kite.instruments("NSE")
    df = pd.DataFrame(instruments)
    df = df[(df["segment"] == "NSE") & (df["tradingsymbol"].isin(symbols))]
    return dict(zip(df["tradingsymbol"], df["instrument_token"]))


# ================================================================
#  FIRST-3-CANDLE FETCH
# ================================================================

def get_first3_today(kite: KiteConnect, token: int):
    """Fetch today's 5-min candles and return the first 3 (from market open), or None."""
    today = datetime.now().date()
    from_dt = datetime.combine(today, MARKET_OPEN)
    to_dt   = datetime.now()

    try:
        candles = kite.historical_data(
            instrument_token = token,
            from_date        = from_dt,
            to_date           = to_dt,
            interval          = "5minute",
        )
    except Exception as e:
        return None

    if not candles or len(candles) < 3:
        return None

    return candles[:3]


# ================================================================
#  MAIN SCAN
# ================================================================

def run():
    print(f"Running 3-Candle High/Low Breakout Scanner (Kite data) at "
          f"{datetime.now().strftime('%H:%M:%S')}")
    print("=" * 80)

    kite = get_kite()
    token_map = build_token_map(kite, SYMBOLS)
    print(f"  Resolved {len(token_map)} / {len(SYMBOLS)} symbols to instrument tokens.\n")

    bullish_breakouts = []   # C3 close > high of C1 and C2
    bearish_breakouts = []   # C3 close < low of C1 and C2
    scanned = 0
    skipped_no_data = 0

    for name in SYMBOLS:
        token = token_map.get(name)
        if token is None:
            skipped_no_data += 1
            continue

        three = get_first3_today(kite, token)
        time_module.sleep(RATE_LIMIT_SLEEP)  # Kite rate limit: ~3 req/sec

        if three is None:
            skipped_no_data += 1
            continue

        scanned += 1

        c1, c2, c3 = three[0]["close"], three[1]["close"], three[2]["close"]
        h1, h2     = three[0]["high"],  three[1]["high"]
        l1, l2     = three[0]["low"],   three[1]["low"]
        v1, v2, v3 = three[0]["volume"], three[1]["volume"], three[2]["volume"]

        highest_high_c1c2 = max(h1, h2)
        lowest_low_c1c2   = min(l1, l2)
        max_vol_12 = max(v1, v2)

        vol_confirmed = v3 >= VOLUME_MULTIPLIER * max_vol_12
        move_from_c1  = ((c3 - c1) / c1) * 100 if c1 else 0

        if c3 > highest_high_c1c2:
            breakout_strength = ((c3 - highest_high_c1c2) / highest_high_c1c2) * 100
            bullish_breakouts.append((name, c3, highest_high_c1c2, breakout_strength,
                                       move_from_c1, vol_confirmed))
        elif c3 < lowest_low_c1c2:
            breakout_strength = ((lowest_low_c1c2 - c3) / lowest_low_c1c2) * 100
            bearish_breakouts.append((name, c3, lowest_low_c1c2, breakout_strength,
                                       move_from_c1, vol_confirmed))

    # ── Summary ──────────────────────────────────────────────
    print("\n" + "═" * 80)
    print("📊 SUMMARY STATISTICS")
    print("═" * 80)
    print(f"Total Symbols in List : {len(SYMBOLS)}")
    print(f"Successfully Scanned  : {scanned}")
    print(f"Skipped (no data)     : {skipped_no_data}")
    print(f"Bullish Breakouts     : {len(bullish_breakouts)}")
    print(f"Bearish Breakouts     : {len(bearish_breakouts)}")
    print(f"No Clear Breakout     : {scanned - len(bullish_breakouts) - len(bearish_breakouts)}")

    bull_vol_confirmed = len([b for b in bullish_breakouts if b[5]])
    bear_vol_confirmed = len([b for b in bearish_breakouts if b[5]])
    print(f"\nVolume Analysis (>= {VOLUME_MULTIPLIER}x rule):")
    print(f"  Bullish with Volume Confirmation : {bull_vol_confirmed} / {len(bullish_breakouts)}")
    print(f"  Bearish with Volume Confirmation : {bear_vol_confirmed} / {len(bearish_breakouts)}")

    # ── All candidates ───────────────────────────────────────
    print("\n" + "═" * 80)
    print("💡 ALL BREAKOUT CANDIDATES")
    print("═" * 80)

    if bullish_breakouts:
        bullish_breakouts.sort(key=lambda x: x[3], reverse=True)
        print("Bullish Breakout Candidates (sorted by strength):")
        for i, (name, c3, ref, strength, move, vol_ok) in enumerate(bullish_breakouts, 1):
            vol_tag = "✅ VOL" if vol_ok else "❌ LOW VOL"
            print(f"  {i}. {name}: Breakout +{strength:.2f}%, Move {move:+.2f}%, "
                  f"{vol_tag} (C3 ~₹{c3:.2f} vs ref ₹{ref:.2f})")
    else:
        print("No bullish breakout candidates")

    if bearish_breakouts:
        bearish_breakouts.sort(key=lambda x: x[3], reverse=True)
        print("\nBearish Breakdown Candidates (sorted by strength):")
        for i, (name, c3, ref, strength, move, vol_ok) in enumerate(bearish_breakouts, 1):
            vol_tag = "✅ VOL" if vol_ok else "❌ LOW VOL"
            print(f"  {i}. {name}: Breakdown +{strength:.2f}%, Move {move:+.2f}%, "
                  f"{vol_tag} (C3 ~₹{c3:.2f} vs ref ₹{ref:.2f})")
    else:
        print("\nNo bearish breakdown candidates")

    # ── Priority (volume-confirmed only) ─────────────────────
    print("\n" + "═" * 80)
    print("🎯 PRIORITY TRADES (BREAKOUT + VOLUME >= " + f"{VOLUME_MULTIPLIER}x CONFIRMED)")
    print("═" * 80)

    strong_bullish = [b for b in bullish_breakouts if b[5]]
    if strong_bullish:
        strong_bullish.sort(key=lambda x: x[3], reverse=True)
        print("Bullish (Volume Confirmed):")
        for i, (name, c3, ref, strength, move, vol_ok) in enumerate(strong_bullish, 1):
            print(f"  {i}. {name}: Breakout +{strength:.2f}%, Total Move {move:+.2f}%")
    else:
        print("No bullish candidates with volume confirmation")

    strong_bearish = [b for b in bearish_breakouts if b[5]]
    if strong_bearish:
        strong_bearish.sort(key=lambda x: x[3], reverse=True)
        print("\nBearish (Volume Confirmed):")
        for i, (name, c3, ref, strength, move, vol_ok) in enumerate(strong_bearish, 1):
            print(f"  {i}. {name}: Breakdown +{strength:.2f}%, Total Move {move:+.2f}%")
    else:
        print("\nNo bearish candidates with volume confirmation")

    print(f"\nScan completed at: {datetime.now().strftime('%H:%M:%S')}")


# ================================================================

if __name__ == "__main__":
    run()
