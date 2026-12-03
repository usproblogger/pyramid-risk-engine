import os
import json
import requests
from datetime import datetime, timezone

API_KEY = os.environ.get("ODDS_API_KEY")
SPORTS = [
    "basketball_nba",
    "americanfootball_nfl",
    "americanfootball_ncaaf",
    "icehockey_nhl",
    "basketball_ncaab",
    "soccer_epl"
]
REGIONS = "us"
MARKETS = "h2h"
ODDS_FORMAT = "american"

def american_to_implied(odds):
    if odds < 0:
        return abs(odds) / (abs(odds) + 100.0)
    return 100.0 / (odds + 100.0)

def fetch_and_process():
    if not API_KEY:
        raise ValueError("Missing ODDS_API_KEY environment variable.")

    now = datetime.now(timezone.utc)
    slate = []

    for sport in SPORTS:
        url = f"https://api.the-odds-api.com/v4/sports/{sport}/odds/"
        params = {
            "apiKey": API_KEY,
            "regions": REGIONS,
            "markets": MARKETS,
            "oddsFormat": ODDS_FORMAT
        }
        res = requests.get(url, params=params, timeout=15)
        if res.status_code != 200:
            print(f"Skipping {sport}: HTTP {res.status_code} - {res.text[:120]}")
            continue

        events = res.json()
        for ev in events:
            commence_str = ev.get("commence_time")
            commence_dt = datetime.fromisoformat(commence_str.replace("Z", "+00:00"))
            if commence_dt <= now:
                continue  # Exclude games already started

            bookmakers = ev.get("bookmakers", [])
            if not bookmakers:
                continue

            team_best_odds = {}
            team_best_book = {}
            fair_probs_sum = {}
            book_count = 0

            for book in bookmakers:
                h2h = next((m for m in book.get("markets", []) if m["key"] == "h2h"), None)
                if not h2h or len(h2h.get("outcomes", [])) < 2:
                    continue

                outcomes = h2h["outcomes"]
                raw_sum = sum(american_to_implied(o["price"]) for o in outcomes)
                if raw_sum <= 0:
                    continue

                book_count += 1
                for o in outcomes:
                    name = o["name"]
                    price = o["price"]
                    no_vig_p = american_to_implied(price) / raw_sum

                    fair_probs_sum[name] = fair_probs_sum.get(name, 0.0) + no_vig_p
                    if name not in team_best_odds or price > team_best_odds[name]:
                        team_best_odds[name] = price
                        team_best_book[name] = book["title"]

            if book_count == 0:
                continue

            matchup = f"{ev['away_team']} @ {ev['home_team']}"
            sport_label = sport.split("_")[-1].upper()

            for team, best_price in team_best_odds.items():
                if team.lower() == "draw":
                    continue
                fair_prob = fair_probs_sum[team] / book_count
                implied_prob = american_to_implied(best_price)
                edge = fair_prob - implied_prob

                slate.append({
                    "event_id": ev["id"],
                    "sport": sport_label,
                    "matchup": matchup,
                    "commence_time": commence_str,
                    "team": team,
                    "odds": best_price,
                    "book": team_best_book[team],
                    "implied_prob": round(implied_prob, 4),
                    "fair_prob": round(fair_prob, 4),
                    "edge": round(edge, 4)
                })

    slate.sort(key=lambda x: x["edge"], reverse=True)

    output = {
        "updated_at": now.isoformat(),
        "total_legs": len(slate),
        "legs": slate
    }

    with open("live_slate.json", "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2)

    print(f"Successfully wrote {len(slate)} active legs to live_slate.json")

if __name__ == "__main__":
    fetch_and_process()
