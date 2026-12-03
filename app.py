from flask import Flask, render_template, request, abort
import requests
import time
import os

app = Flask(__name__)

API_KEY = os.environ.get("TMDB_API_KEY", "")

CACHE = {}
CACHE_TTL = 900  # 15 دقيقة
session = requests.Session()

MOVIE_GENRES = [
    {"id": "", "name": "الكل"},
    {"id": "28", "name": "أكشن"},
    {"id": "12", "name": "مغامرة"},
    {"id": "35", "name": "كوميديا"},
    {"id": "18", "name": "دراما"},
    {"id": "27", "name": "رعب"},
    {"id": "878", "name": "خيال علمي"},
    {"id": "53", "name": "إثارة"},
]

TV_GENRES = [
    {"id": "", "name": "الكل"},
    {"id": "10759", "name": "أكشن ومغامرة"},
    {"id": "35", "name": "كوميديا"},
    {"id": "18", "name": "دراما"},
    {"id": "9648", "name": "غموض"},
    {"id": "10765", "name": "خيال علمي وفانتازيا"},
]

ANIME_GENRES = [
    {"id": "", "name": "الكل"},
    {"id": "10759", "name": "أكشن ومغامرة"},
    {"id": "35", "name": "كوميديا"},
    {"id": "18", "name": "دراما"},
    {"id": "10765", "name": "فانتازيا"},
]

@app.after_request
def add_security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response

def fetch_tmdb(endpoint, params=None):
    if not API_KEY:
        return {}
    if params is None:
        params = {}
    params["api_key"] = API_KEY
    params.setdefault("language", "ar")

    cache_key = f"{endpoint}:{sorted(params.items())}"
    now = time.time()

    if cache_key in CACHE:
        data, timestamp = CACHE[cache_key]
        if now - timestamp < CACHE_TTL:
            return data

    try:
        url = f"https://api.themoviedb.org/3/{endpoint}"
        res = session.get(url, params=params, timeout=6)
        res.raise_for_status()
        data = res.json()
        CACHE[cache_key] = (data, now)
        return data
    except requests.RequestException:
        return {}

def get_catalog(endpoint, base_params, pages=2):
    items = []
    seen_ids = set()
    for page in range(1, pages + 1):
        params = dict(base_params, page=page)
        data = fetch_tmdb(endpoint, params)
        for item in data.get("results", []):
            if item.get("id") not in seen_ids:
                seen_ids.add(item["id"])
                items.append(item)
    return items

@app.route("/", methods=["GET"])
def movies_home():
    query = request.args.get("q", "").strip()[:100]
    genre = request.args.get("genre", "").strip()
    valid_genres = {g["id"] for g in MOVIE_GENRES}
    if genre not in valid_genres:
        genre = ""

    if query:
        data = fetch_tmdb("search/movie", {"query": query})
        movies = data.get("results", [])
        title_header = f"نتائج البحث عن الأفلام: {query}"
    elif genre:
        movies = get_catalog("discover/movie", {"with_genres": genre, "sort_by": "popularity.desc"}, pages=2)
        genre_name = next((g["name"] for g in MOVIE_GENRES if g["id"] == genre), "التصنيف المختار")
        title_header = f"🎬 أفلام {genre_name}"
    else:
        movies = get_catalog("movie/popular", {}, pages=2)
        title_header = "🔥 أحدث وأشهر الأفلام"

    featured = next((m for m in movies if m.get("backdrop_path") and m.get("overview")), movies[0] if movies else None)
    return render_template(
        "index.html",
        items=movies,
        featured=featured,
        title_header=title_header,
        media_type="movie",
        genres=MOVIE_GENRES,
        selected_genre=genre,
        query=query
    )

@app.route("/tv", methods=["GET"])
def tv_home():
    query = request.args.get("q", "").strip()[:100]
    genre = request.args.get("genre", "").strip()
    valid_genres = {g["id"] for g in TV_GENRES}
    if genre not in valid_genres:
        genre = ""

    if query:
        data = fetch_tmdb("search/tv", {"query": query})
        shows = data.get("results", [])
        title_header = f"نتائج البحث عن المسلسلات: {query}"
    elif genre:
        shows = get_catalog("discover/tv", {"with_genres": genre, "sort_by": "popularity.desc"}, pages=2)
        genre_name = next((g["name"] for g in TV_GENRES if g["id"] == genre), "التصنيف المختار")
        title_header = f"📺 مسلسلات {genre_name}"
    else:
        shows = get_catalog("tv/popular", {}, pages=2)
        title_header = "📺 أحدث وأشهر المسلسلات"

    featured = next((s for s in shows if s.get("backdrop_path") and s.get("overview")), shows[0] if shows else None)
    return render_template(
        "index.html",
        items=shows,
        featured=featured,
        title_header=title_header,
        media_type="tv",
        genres=TV_GENRES,
        selected_genre=genre,
        query=query
    )

@app.route("/anime", methods=["GET"])
def anime_home():
    query = request.args.get("q", "").strip()[:100]
    genre = request.args.get("genre", "").strip()
    valid_genres = {g["id"] for g in ANIME_GENRES}
    if genre not in valid_genres:
        genre = ""

    if query:
        data = fetch_tmdb("search/tv", {"query": query})
        animes = [
            item for item in data.get("results", [])
            if 16 in item.get("genre_ids", []) and item.get("original_language") == "ja"
        ]
        title_header = f"نتائج البحث عن الأنمي: {query}"
    else:
        genres_filter = f"16,{genre}" if genre else "16"
        animes = get_catalog(
            "discover/tv",
            {"with_genres": genres_filter, "with_original_language": "ja", "sort_by": "popularity.desc"},
            pages=2
        )
        genre_name = next((g["name"] for g in ANIME_GENRES if g["id"] == genre), "")
        title_header = f"⛩️ أنميات {genre_name}" if genre else "⛩️ أحدث وأشهر الأنميات"

    featured = next((a for a in animes if a.get("backdrop_path") and a.get("overview")), animes[0] if animes else None)
    return render_template(
        "index.html",
        items=animes,
        featured=featured,
        title_header=title_header,
        media_type="anime",
        genres=ANIME_GENRES,
        selected_genre=genre,
        query=query
    )

@app.route("/watch/<media_type>/<int:item_id>", methods=["GET"])
def watch_detail(media_type, item_id):
    if media_type not in ("movie", "tv", "anime"):
        abort(404)

    tmdb_type = "movie" if media_type == "movie" else "tv"
    details = fetch_tmdb(f"{tmdb_type}/{item_id}")
    if not details or not details.get("id"):
        abort(404)

    if not details.get("overview"):
        en_details = fetch_tmdb(f"{tmdb_type}/{item_id}", {"language": "en-US"})
        details["overview"] = en_details.get("overview", "لا تتوفر قصة لهذا العمل حالياً.")

    seasons = []
    selected_season = request.args.get("s", default=1, type=int)
    selected_episode = request.args.get("e", default=1, type=int)
    episodes_count = 1

    if tmdb_type == "tv":
        seasons = [s for s in details.get("seasons", []) if s.get("season_number", 0) > 0]
        if seasons:
            valid_season_nums = [s["season_number"] for s in seasons]
            if selected_season not in valid_season_nums:
                selected_season = valid_season_nums[0]
            current_season_obj = next((s for s in seasons if s["season_number"] == selected_season), seasons[0])
            episodes_count = max(1, current_season_obj.get("episode_count", 1))
            if selected_episode < 1 or selected_episode > episodes_count:
                selected_episode = 1

        servers = [
            {"name": "سيرفر 1 (VidSrc - ترجمة عربية)", "url": f"https://vidsrc.me/embed/tv?tmdb={item_id}&season={selected_season}&episode={selected_episode}&ds_lang=ar"},
            {"name": "سيرفر 2 (EmbedSu - ترجمة عربية)", "url": f"https://embed.su/embed/tv/{item_id}/{selected_season}/{selected_episode}"},
            {"name": "سيرفر 3 (VidLink)", "url": f"https://vidlink.pro/tv/{item_id}/{selected_season}/{selected_episode}?sub_lang=ar"},
        ]
    else:
        servers = [
            {"name": "سيرفر 1 (VidSrc - ترجمة عربية)", "url": f"https://vidsrc.me/embed/movie?tmdb={item_id}&ds_lang=ar"},
            {"name": "سيرفر 2 (EmbedSu - ترجمة عربية)", "url": f"https://embed.su/embed/movie/{item_id}"},
            {"name": "سيرفر 3 (VidLink)", "url": f"https://vidlink.pro/movie/{item_id}?sub_lang=ar"},
        ]

    return render_template(
        "watch.html",
        item=details,
        media_type=media_type,
        embed_url=servers[0]["url"],
        servers=servers,
        seasons=seasons,
        selected_season=selected_season,
        selected_episode=selected_episode,
        episodes_count=episodes_count
    )

@app.errorhandler(404)
def page_not_found(e):
    return render_template("404.html"), 404

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
