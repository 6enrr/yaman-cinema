import concurrent.futures
import json
import re
import time
import urllib.request
from datetime import datetime, timedelta, timezone

AMMAN_TZ = timezone(timedelta(hours=3))
CACHE_TTL = 60
_CACHE = {}

LEAGUES = [
    ("ksa.1", "الدوري السعودي", "saudi", "SA", 1),
    ("usa.1", "الدوري الأمريكي MLS", "mls", "US", 2),
    ("uefa.champions", "دوري أبطال أوروبا", "ucl", "UCL", 3),
    ("uefa.europa", "الدوري الأوروبي", "uel", "UEL", 4),
    ("eng.1", "الدوري الإنجليزي الممتاز", "epl", "EPL", 5),
    ("esp.1", "الدوري الإسباني", "laliga", "ESP", 6),
    ("ita.1", "الدوري الإيطالي", "seriea", "ITA", 7),
    ("ger.1", "الدوري الألماني", "bundesliga", "GER", 8),
    ("fra.1", "الدوري الفرنسي", "ligue1", "FRA", 9),
    ("afc.champions", "دوري أبطال آسيا", "arab", "AFC", 10),
    ("caf.champions", "دوري أبطال أفريقيا", "arab", "CAF", 11),
    ("egy.1", "الدوري المصري", "arab", "EGY", 12),
    ("all", "بطولات عالمية أخرى", "other", "INT", 99),
]

TEAM_ALIASES = {
    "ريال مدريد": ["real madrid"],
    "برشلونة": ["barcelona"],
    "النصر": ["al nassr", "al-nassr"],
    "الهلال": ["al hilal", "al-hilal"],
    "الاتحاد": ["al ittihad", "al-ittihad"],
    "الأهلي السعودي": ["al ahli", "al-ahli"],
    "انتر ميامي": ["inter miami"],
    "إنتر ميامي": ["inter miami"],
    "ليفربول": ["liverpool"],
    "مانشستر سيتي": ["manchester city", "man city"],
    "مانشستر يونايتد": ["manchester united", "man utd"],
    "ارسنال": ["arsenal"],
    "أرسنال": ["arsenal"],
    "تشيلسي": ["chelsea"],
    "باريس": ["paris saint-germain", "psg"],
    "بايرن": ["bayern munich", "bayern"],
    "يوفنتوس": ["juventus"],
    "ميلان": ["ac milan", "milan"],
    "انتر ميلان": ["inter milan", "internazionale"],
    "إنتر": ["inter milan", "inter"],
    "الأهلي": ["al ahly", "al-ahly"],
    "الزمالك": ["zamalek"],
    "أتلتيكو": ["atletico madrid"],
    "دورتموند": ["dortmund"],
    "روما": ["roma"],
    "نابولي": ["napoli"],
    "توتنهام": ["tottenham"],
    "نيوكاسل": ["newcastle"],
}

def extract_clean_servers(raw_url):
    if not raw_url:
        return []
    servers = []
    for part in str(raw_url).split("|"):
        p = part.strip()
        if not p:
            continue
        m = re.search(r'src=["\']([^"\']+)["\']', p, re.IGNORECASE)
        if m:
            p = m.group(1).strip()
        if p.startswith("hhttps://"):
            p = "https://" + p[len("hhttps://"):]
        yt = re.search(r'(?:youtube\.com/(?:watch\?v=|live/)|youtu\.be/)([A-Za-z0-9_-]{11})', p)
        if yt:
            p = f"https://www.youtube.com/embed/{yt.group(1)}?autoplay=1&rel=0"
        if p.startswith("http://") or p.startswith("https://"):
            servers.append(p)
    return servers

def _parse_event_time(raw_dt):
    if not raw_dt:
        return "", ""
    try:
        dt = datetime.fromisoformat(raw_dt.replace("Z", "+00:00"))
    except ValueError:
        try:
            dt = datetime.strptime(raw_dt, "%Y-%m-%dT%H:%M%z")
        except Exception:
            return "", raw_dt
    local = dt.astimezone(AMMAN_TZ)
    hour12 = local.hour % 12 or 12
    ampm = "ص" if local.hour < 12 else "م"
    return f"{hour12}:{local.minute:02d} {ampm}", local.isoformat()

def _fetch_league(slug_info, date_str):
    slug, ar_name, cat, badge, priority = slug_info
    url = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{slug}/scoreboard?dates={date_str}" + ("&limit=500" if slug == "all" else "")
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "curl/8.5.0"})
    out = []
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        fallback_league_name = ar_name
        if slug == "all":
            leagues_meta = data.get("leagues") or []
            if leagues_meta and leagues_meta[0].get("name"):
                fallback_league_name = ar_name
        for ev in data.get("events") or []:
            comps = ev.get("competitions") or []
            if not comps:
                continue
            comp = comps[0]
            competitors = comp.get("competitors") or []
            if len(competitors) < 2:
                continue
            home = next((c for c in competitors if c.get("homeAway") == "home"), competitors[0])
            away = next((c for c in competitors if c.get("homeAway") == "away"), competitors[1])
            h_team = home.get("team") or {}
            a_team = away.get("team") or {}
            st = comp.get("status") or ev.get("status") or {}
            stype = st.get("type") or {}
            state = stype.get("state") or "pre"
            short_detail = stype.get("shortDetail") or ""
            time_str, iso_local = _parse_event_time(ev.get("date", ""))

            broadcasts = []
            for b in comp.get("broadcasts") or []:
                for nm in b.get("names") or []:
                    if nm and nm not in broadcasts:
                        broadcasts.append(nm)
            if not broadcasts:
                for gb in comp.get("geoBroadcasts") or []:
                    nm = (gb.get("media") or {}).get("shortName")
                    if nm and nm not in broadcasts:
                        broadcasts.append(nm)

            ev_league = fallback_league_name
            if slug == "all":
                ev_league = ev.get("season", {}).get("slug") or fallback_league_name
                if ev_league == "regular-season" or "-" in str(ev_league):
                    ev_league = fallback_league_name

            out.append({
                "id": str(ev.get("id", "")),
                "league_slug": slug,
                "league": ev_league,
                "category": cat,
                "badge": badge,
                "priority": priority,
                "home_name": h_team.get("displayName") or h_team.get("name") or "Home",
                "home_short": h_team.get("shortDisplayName") or h_team.get("name") or "",
                "home_logo": h_team.get("logo") or ((h_team.get("logos") or [{}])[0].get("href", "")),
                "home_score": str(home.get("score", "0")),
                "away_name": a_team.get("displayName") or a_team.get("name") or "Away",
                "away_short": a_team.get("shortDisplayName") or a_team.get("name") or "",
                "away_logo": a_team.get("logo") or ((a_team.get("logos") or [{}])[0].get("href", "")),
                "away_score": str(away.get("score", "0")),
                "state": state,
                "clock": short_detail,
                "time_amman": time_str,
                "iso_local": iso_local,
                "broadcast": " / ".join(broadcasts[:2]) if broadcasts else "يمان سبورت",
                "venue": (comp.get("venue") or {}).get("fullName") or "",
                "servers": [],
                "is_star": any(
                    k in (h_team.get("displayName", "") + " " + a_team.get("displayName", "")).lower()
                    for k in ("al nassr", "al-nassr", "inter miami", "real madrid", "barcelona", "liverpool", "manchester city", "paris saint")
                ),
            })
    except Exception as e:
        print(f"ESPN fetch error [{slug}]: {e}")
        return []
    return out

def fetch_espn_matches(day="today"):
    offset = {"yesterday": -1, "today": 0, "tomorrow": 1}.get(day, 0)
    target = datetime.now(AMMAN_TZ).date() + timedelta(days=offset)
    date_str = target.strftime("%Y%m%d")
    cache_key = f"{day}:{date_str}"
    now = time.time()
    cached = _CACHE.get(cache_key)
    if cached and (now - cached["ts"]) < CACHE_TTL:
        return cached["data"], target.strftime("%Y-%m-%d")

    seen = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(lambda lg: _fetch_league(lg, date_str), LEAGUES))
    for batch in results:
        for m in batch:
            mid = m["id"]
            if mid and mid not in seen:
                seen[mid] = m

    matches = list(seen.values())
    state_order = {"in": 0, "pre": 1, "post": 2}
    matches.sort(key=lambda x: (
        state_order.get(x["state"], 3),
        0 if x["is_star"] else 1,
        x["priority"],
        x["iso_local"],
    ))
    if matches:
        _CACHE[cache_key] = {"ts": now, "data": matches}
    return matches, target.strftime("%Y-%m-%d")

def _title_matches_fixture(db_title, fixture):
    t = db_title.lower()
    hay = " ".join([
        fixture["home_name"], fixture["home_short"],
        fixture["away_name"], fixture["away_short"]
    ]).lower()
    for ar_k, en_list in TEAM_ALIASES.items():
        if ar_k in t and any(en in hay for en in en_list):
            return True
    for candidate in (fixture["home_name"], fixture["home_short"], fixture["away_name"], fixture["away_short"]):
        c = candidate.strip().lower()
        if len(c) >= 4 and c in t:
            return True
    return False

def get_sports_payload(day, db_rows):
    if day not in ("yesterday", "today", "tomorrow"):
        day = "today"
    matches, date_label = fetch_espn_matches(day)
    channels = []
    parsed_db = []
    for r in db_rows or []:
        servers = extract_clean_servers(r.get("embed_url", ""))
        item = {
            "id": r.get("id"),
            "title": r.get("title") or "قناة مباشرة",
            "match_time": r.get("match_time") or "مباشر الآن",
            "servers": servers,
        }
        parsed_db.append(item)
        if servers:
            channels.append(item)

    enriched = []
    for m in matches:
        mc = dict(m)
        linked = []
        for row in parsed_db:
            if row["servers"] and _title_matches_fixture(row["title"], mc):
                for s in row["servers"]:
                    if s not in linked:
                        linked.append(s)
        mc["servers"] = linked
        enriched.append(mc)

    spotlight = next((m for m in enriched if m["state"] == "in" and m["is_star"]), None)
    if not spotlight:
        spotlight = next((m for m in enriched if m["state"] == "in"), None)
    if not spotlight:
        spotlight = next((m for m in enriched if m["is_star"]), None)
    if not spotlight and enriched:
        spotlight = enriched[0]

    return {
        "ok": True,
        "day": day,
        "date": date_label,
        "total": len(enriched),
        "live_count": sum(1 for m in enriched if m["state"] == "in"),
        "spotlight": spotlight,
        "channels": channels,
        "matches": enriched,
        "updated_at": datetime.now(AMMAN_TZ).strftime("%H:%M:%S"),
    }
