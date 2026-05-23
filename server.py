"""
KickCall Backend Server
=======================
Fetches live soccer data from API-Football and generates
AI-powered betting recommendations via Claude API.

Setup:
  pip install flask requests anthropic

Run:
  python server.py

Then open http://localhost:5000
"""

import json
import os
import time
import math
from flask import Flask, jsonify, request, send_from_directory
from urllib.request import urlopen, Request
from urllib.error import URLError
import urllib.parse

app = Flask(__name__, static_folder='.')

# ── CONFIG ────────────────────────────────────────────────────
# Get free API key at: https://dashboard.api-football.com/register
APIFOOTBALL_KEY = os.environ.get("APIFOOTBALL_KEY", "YOUR_API_FOOTBALL_KEY_HERE")

# Get key at: https://console.anthropic.com
ANTHROPIC_KEY = os.environ.get("ANTHROPIC_KEY", "YOUR_ANTHROPIC_KEY_HERE")

API_FOOTBALL_BASE = "https://v3.football.api-sports.io"

# Leagues to monitor (API-Football league IDs)
TRACKED_LEAGUES = {
    # Europe
    39:  "Premier League",
    140: "La Liga",
    78:  "Bundesliga",
    135: "Serie A",
    61:  "Ligue 1",
    88:  "Eredivisie",
    94:  "Primeira Liga",
    144: "Belgian Pro League",
    179: "Scottish Premiership",
    203: "Super Lig (Turkey)",
    2:   "UEFA Champions League",
    3:   "UEFA Europa League",
    848: "UEFA Conference League",
    # Americas
    253: "MLS",
    71:  "Brazilian Serie A",
    128: "Argentine Primera",
    262: "Liga MX",
    13:  "Copa Libertadores",
    11:  "Copa Sudamericana",
    # Africa & Middle East
    233: "South African PSL",
    323: "Saudi Pro League",
    # Asia
    292: "South Korean K League",
    169: "Japanese J1 League",
    # International
    1:   "World Cup",
    9:   "Copa America",
    10:  "FIFA Friendlies",
}

# ── API-FOOTBALL HELPER ───────────────────────────────────────
def api_football(endpoint, params=None):
    """Call API-Football v3. Returns parsed JSON or None on error."""
    if APIFOOTBALL_KEY == "YOUR_API_FOOTBALL_KEY_HERE":
        return None  # Demo mode — use mock data

    url = f"{API_FOOTBALL_BASE}/{endpoint}"
    if params:
        url += "?" + urllib.parse.urlencode(params)

    req = Request(url, headers={
        "x-apisports-key": APIFOOTBALL_KEY,
    })
    try:
        with urlopen(req, timeout=8) as r:
            return json.loads(r.read().decode())
    except Exception as e:
        print(f"API-Football error: {e}")
        return None


# ── MOCK DATA (used when no API key is set) ───────────────────
MOCK_MATCHES = [
    {
        "id": "mock_1",
        "league": "UCL · Group B",
        "home": "Liverpool",
        "away": "Man City",
        "score_home": 1,
        "score_away": 1,
        "minute": 67,
        "status": "live",
        "xg_home": 1.80,
        "xg_away": 0.90,
        "shots_home": 8,
        "shots_away": 4,
        "shots_on_target_home": 5,
        "shots_on_target_away": 1,
        "corners_home": 6,
        "corners_away": 3,
        "possession_home": 63,
        "possession_away": 37,
        "cards_home": 1,
        "cards_away": 2,
        "odds_over25": 1.85,
        "odds_btts": 1.55,
        "odds_home_win": 2.10,
        "odds_draw": 3.20,
        "odds_away_win": 3.40,
    },
    {
        "id": "mock_2",
        "league": "La Liga · MD 34",
        "home": "Barcelona",
        "away": "Atletico",
        "score_home": 2,
        "score_away": 0,
        "minute": 54,
        "status": "live",
        "xg_home": 2.10,
        "xg_away": 0.40,
        "shots_home": 11,
        "shots_away": 2,
        "shots_on_target_home": 6,
        "shots_on_target_away": 1,
        "corners_home": 7,
        "corners_away": 2,
        "possession_home": 71,
        "possession_away": 29,
        "cards_home": 0,
        "cards_away": 1,
        "odds_over25": 1.30,
        "odds_btts": 2.90,
        "odds_home_win": 1.15,
        "odds_draw": 5.50,
        "odds_away_win": 12.0,
    },
    {
        "id": "mock_3",
        "league": "EPL · GW 36",
        "home": "Arsenal",
        "away": "Chelsea",
        "score_home": 0,
        "score_away": 0,
        "minute": 82,
        "status": "live",
        "xg_home": 1.40,
        "xg_away": 0.30,
        "shots_home": 14,
        "shots_away": 3,
        "shots_on_target_home": 6,
        "shots_on_target_away": 1,
        "corners_home": 8,
        "corners_away": 2,
        "possession_home": 66,
        "possession_away": 34,
        "cards_home": 1,
        "cards_away": 2,
        "odds_over25": 3.40,
        "odds_btts": 4.20,
        "odds_home_win": 1.62,
        "odds_draw": 3.10,
        "odds_away_win": 5.50,
    },
]


# ── LIVE DATA FETCHER ─────────────────────────────────────────
def fetch_live_matches():
    """Fetch live matches from API-Football. Falls back to mock data."""
    if APIFOOTBALL_KEY == "YOUR_API_FOOTBALL_KEY_HERE":
        print("📌 Demo mode — using mock match data")
        return MOCK_MATCHES

    data = api_football("fixtures", {"live": "all"})
    if not data or not data.get("response"):
        print("⚠️  No live data returned — using mock")
        return MOCK_MATCHES

    matches = []
    for f in data["response"]:
        league_id = f["league"]["id"]
        if league_id not in TRACKED_LEAGUES:
            continue

        fixture = f["fixture"]
        teams   = f["teams"]
        goals   = f["goals"]
        status  = f["fixture"]["status"]

        # Only include truly live matches
        if status["short"] not in ["1H", "HT", "2H", "ET", "BT", "P"]:
            continue

        # Fetch detailed stats
        stats_data = api_football("fixtures/statistics", {"fixture": fixture["id"]})
        stats = parse_stats(stats_data)

        # Fetch odds
        odds_data = api_football("odds/live", {"fixture": fixture["id"]})
        odds = parse_odds(odds_data)

        matches.append({
            "id": str(fixture["id"]),
            "league": f"{f['league']['name']} · Round {f['league']['round']}",
            "home": teams["home"]["name"],
            "away": teams["away"]["name"],
            "score_home": goals["home"] or 0,
            "score_away": goals["away"] or 0,
            "minute": status.get("elapsed", 0),
            "status": "live",
            **stats,
            **odds,
        })

    return matches if matches else MOCK_MATCHES


def parse_stats(data):
    """Extract useful stats from API-Football statistics response."""
    defaults = {
        "xg_home": 0.0, "xg_away": 0.0,
        "shots_home": 0, "shots_away": 0,
        "shots_on_target_home": 0, "shots_on_target_away": 0,
        "corners_home": 0, "corners_away": 0,
        "possession_home": 50, "possession_away": 50,
        "cards_home": 0, "cards_away": 0,
    }
    if not data or not data.get("response"):
        return defaults

    def get_stat(team_stats, name):
        for s in team_stats.get("statistics", []):
            if s["type"] == name:
                val = s["value"]
                if val is None:
                    return 0
                if isinstance(val, str) and val.endswith("%"):
                    return int(val[:-1])
                return val if isinstance(val, (int, float)) else 0
        return 0

    home_stats = data["response"][0] if len(data["response"]) > 0 else {}
    away_stats = data["response"][1] if len(data["response"]) > 1 else {}

    return {
        "xg_home": float(get_stat(home_stats, "expected_goals") or 0),
        "xg_away": float(get_stat(away_stats, "expected_goals") or 0),
        "shots_home": int(get_stat(home_stats, "Total Shots") or 0),
        "shots_away": int(get_stat(away_stats, "Total Shots") or 0),
        "shots_on_target_home": int(get_stat(home_stats, "Shots on Goal") or 0),
        "shots_on_target_away": int(get_stat(away_stats, "Shots on Goal") or 0),
        "corners_home": int(get_stat(home_stats, "Corner Kicks") or 0),
        "corners_away": int(get_stat(away_stats, "Corner Kicks") or 0),
        "possession_home": int(get_stat(home_stats, "Ball Possession") or 50),
        "possession_away": int(get_stat(away_stats, "Ball Possession") or 50),
        "cards_home": int((get_stat(home_stats, "Yellow Cards") or 0) + (get_stat(home_stats, "Red Cards") or 0)),
        "cards_away": int((get_stat(away_stats, "Yellow Cards") or 0) + (get_stat(away_stats, "Red Cards") or 0)),
    }


def parse_odds(data):
    """Extract live odds from API-Football odds response."""
    defaults = {
        "odds_over25": 1.85,
        "odds_btts": 1.65,
        "odds_home_win": 2.10,
        "odds_draw": 3.20,
        "odds_away_win": 3.40,
    }
    if not data or not data.get("response"):
        return defaults
    # Simplified — full implementation parses bookmaker odds
    return defaults


# ── AI RECOMMENDATION ENGINE ──────────────────────────────────
def odds_to_prob(odds):
    """Convert decimal odds to implied probability."""
    if not odds or odds <= 1:
        return 0.0
    return 1.0 / odds


def calculate_value(ai_prob, odds):
    """Return edge percentage. Positive = value bet."""
    implied = odds_to_prob(odds)
    if implied == 0:
        return 0
    return round((ai_prob - implied) * 100, 1)


def build_match_context(m):
    """Build a structured match state string for the AI prompt."""
    total_goals = m["score_home"] + m["score_away"]
    xg_total    = m["xg_home"] + m["xg_away"]
    mins_left   = max(0, 90 - m["minute"])

    return f"""
LIVE MATCH STATE
================
Match: {m['home']} vs {m['away']}
League: {m['league']}
Score: {m['score_home']} - {m['score_away']}
Minute: {m['minute']}'
Minutes remaining: ~{mins_left}

STATS
-----
xG (Expected Goals): {m['home']} {m['xg_home']} | {m['away']} {m['xg_away']}
Shots: {m['shots_home']} | {m['shots_away']}
Shots on target: {m['shots_on_target_home']} | {m['shots_on_target_away']}
Corners: {m['corners_home']} | {m['corners_away']}
Possession: {m['possession_home']}% | {m['possession_away']}%
Cards: {m['cards_home']} | {m['cards_away']}
Total goals scored so far: {total_goals}
Total xG so far: {xg_total:.2f}

CURRENT LIVE ODDS
-----------------
Over 2.5 goals: {m['odds_over25']}
BTTS (both score): {m['odds_btts']}
{m['home']} win: {m['odds_home_win']}
Draw: {m['odds_draw']}
{m['away']} win: {m['odds_away_win']}
""".strip()


def get_ai_recommendation(m):
    """
    Call Claude API to analyse match state and return a recommendation.
    Returns a dict with market, confidence, reason, and value edge.
    """
    if ANTHROPIC_KEY == "YOUR_ANTHROPIC_KEY_HERE":
        # Demo mode — return pre-built recommendations
        return get_demo_recommendation(m)

    match_context = build_match_context(m)
    prompt = f"""You are KickCall's AI betting analyst. Analyse this live soccer match and determine the single best value bet available right now, if one exists.

{match_context}

INSTRUCTIONS:
1. Calculate the true probability for each available market based on the match state (xG, momentum, time remaining, score).
2. Compare your probability to the implied probability from the live odds.
3. Only recommend a bet if you find a genuine edge of 7% or more (your probability - implied probability > 0.07).
4. If no edge exists, return NO_BET with a brief explanation.
5. Be decisive. One recommendation only.

Respond ONLY with valid JSON in this exact format (no markdown, no explanation outside the JSON):

If you found a value bet:
{{"bet": true, "market": "Over 2.5 goals", "confidence": 73, "reason": "Liverpool dominating with xG 1.8 vs 0.9. City defence stretched. 23 mins remain — value at current odds.", "odds": 1.85, "book": "bet365", "edge": 12, "alternatives": [{{"market": "Liverpool next goal", "confidence": 61, "odds": 1.72}}, {{"market": "Over 9.5 corners", "confidence": 58, "odds": 1.90}}]}}

If no value bet exists:
{{"bet": false, "reason": "Barcelona fully priced in at 2-0 — no edge found across current markets. Monitoring for corners if Atletico get a red card."}}"""

    try:
        import urllib.request
        payload = json.dumps({
            "model": "claude-sonnet-4-5",
            "max_tokens": 500,
            "messages": [{"role": "user", "content": prompt}]
        }).encode()

        req = urllib.request.Request(
            "https://api.anthropic.com/v1/messages",
            data=payload,
            headers={
                "Content-Type": "application/json",
                "x-api-key": ANTHROPIC_KEY,
                "anthropic-version": "2023-06-01",
            }
        )
        with urllib.request.urlopen(req, timeout=15) as r:
            resp = json.loads(r.read().decode())
            text = resp["content"][0]["text"].strip()
            # Strip any markdown fences
            text = text.replace("```json", "").replace("```", "").strip()
            return json.loads(text)

    except Exception as e:
        print(f"Claude API error: {e}")
        return get_demo_recommendation(m)


def get_demo_recommendation(m):
    """Pre-computed recommendations for demo mode (no API key needed)."""
    demos = {
        "mock_1": {
            "bet": True,
            "market": "Over 2.5 goals",
            "confidence": 73,
            "reason": "Liverpool dominating with xG 1.8 vs 0.9. City defence is stretched and chasing the game. 23 minutes remain — strong value at current odds.",
            "odds": 1.85,
            "book": "bet365",
            "edge": 12,
            "alternatives": [
                {"market": "Liverpool to score next", "confidence": 61, "odds": 1.72},
                {"market": "Over 9.5 corners", "confidence": 58, "odds": 1.90},
            ]
        },
        "mock_2": {
            "bet": False,
            "reason": "Barcelona fully priced in at 2-0. No meaningful edge found across current markets. Monitoring for corners opportunity if Atletico get a red card."
        },
        "mock_3": {
            "bet": True,
            "market": "Arsenal to score (next goal)",
            "confidence": 68,
            "reason": "0-0 at minute 82 but Arsenal xG is 1.4 — significantly overdue. 6 shots on target, Chelsea parking the bus. Late goal probability high, odds have not caught up.",
            "odds": 1.62,
            "book": "William Hill",
            "edge": 9,
            "alternatives": [
                {"market": "Over 0.5 goals remaining", "confidence": 64, "odds": 1.48},
                {"market": "Arsenal win", "confidence": 52, "odds": 2.20},
            ]
        },
    }
    return demos.get(m["id"], {"bet": False, "reason": "Insufficient data to generate recommendation."})


# ── MOMENTUM SCORE ────────────────────────────────────────────
def calc_momentum(m):
    """Simple momentum score for home team (0-100)."""
    shots_share = m["shots_home"] / max(m["shots_home"] + m["shots_away"], 1)
    sot_share   = m["shots_on_target_home"] / max(m["shots_on_target_home"] + m["shots_on_target_away"], 1)
    poss_share  = m["possession_home"] / 100
    score = (shots_share * 0.35 + sot_share * 0.40 + poss_share * 0.25) * 100
    return round(score)


# ── ROUTES ────────────────────────────────────────────────────
@app.route("/")
def index():
    """Serve the frontend."""
    return send_from_directory(".", "index.html")


@app.route("/api/matches")
def get_matches():
    """Return all live matches with basic state (no AI yet)."""
    matches = fetch_live_matches()
    result = []
    for m in matches:
        result.append({
            "id": m["id"],
            "league": m["league"],
            "home": m["home"],
            "away": m["away"],
            "score": f"{m['score_home']} – {m['score_away']}",
            "minute": m["minute"],
            "xg_home": m["xg_home"],
            "xg_away": m["xg_away"],
            "shots_home": m["shots_home"],
            "shots_away": m["shots_away"],
            "shots_on_target_home": m["shots_on_target_home"],
            "shots_on_target_away": m["shots_on_target_away"],
            "corners_home": m["corners_home"],
            "corners_away": m["corners_away"],
            "possession_home": m["possession_home"],
            "cards_home": m["cards_home"],
            "cards_away": m["cards_away"],
            "momentum": calc_momentum(m),
            "odds_over25": m["odds_over25"],
            "odds_btts": m["odds_btts"],
            "odds_home_win": m["odds_home_win"],
            "odds_draw": m["odds_draw"],
            "odds_away_win": m["odds_away_win"],
        })
    return jsonify({"matches": result, "timestamp": int(time.time())})


@app.route("/api/recommend/<match_id>")
def recommend(match_id):
    """
    Generate AI recommendation for a specific match.
    This is the core endpoint — called when user expands a match.
    """
    matches = fetch_live_matches()
    m = next((x for x in matches if x["id"] == match_id), None)
    if not m:
        return jsonify({"error": "Match not found"}), 404

    rec = get_ai_recommendation(m)
    rec["match_id"] = match_id
    rec["generated_at"] = int(time.time())
    rec["momentum"] = calc_momentum(m)
    return jsonify(rec)


@app.route("/api/status")
def status():
    """Health check + config status."""
    return jsonify({
        "status": "ok",
        "demo_mode": APIFOOTBALL_KEY == "YOUR_API_FOOTBALL_KEY_HERE",
        "ai_mode": "claude" if ANTHROPIC_KEY != "YOUR_ANTHROPIC_KEY_HERE" else "demo",
        "tracked_leagues": list(TRACKED_LEAGUES.values()),
        "version": "1.0.0"
    })


if __name__ == "__main__":
    print("\n" + "="*50)
    print("  KickCall Backend v1.0")
    print("="*50)
    print(f"  API-Football: {'✓ Connected' if APIFOOTBALL_KEY != 'YOUR_API_FOOTBALL_KEY_HERE' else '⚠  Demo mode (add APIFOOTBALL_KEY)'}")
    print(f"  Claude AI:    {'✓ Connected' if ANTHROPIC_KEY != 'YOUR_ANTHROPIC_KEY_HERE' else '⚠  Demo mode (add ANTHROPIC_KEY)'}")
    print(f"  Frontend:     http://localhost:5000")
    print(f"  API:          http://localhost:5000/api/matches")
    print("="*50 + "\n")
    app.run(debug=True, port=5000)
