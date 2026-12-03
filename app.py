from flask import Flask, render_template, request
import requests
import os

app = Flask(__name__)
API_KEY = os.environ.get("TMDB_API_KEY", "0eacef06dfde019f78049894361ee9fb")

def get_tv_seasons(tv_id, selected_season):
    seasons = []
    episodes_count = 1
    try:
        url = f"https://api.themoviedb.org/3/tv/{tv_id}?api_key={API_KEY}&language=ar"
        data = requests.get(url, timeout=5).json()
        seasons = [s for s in data.get("seasons", []) if s.get("season_number", 0) > 0]
        if seasons:
            current = next((s for s in seasons if s["season_number"] == selected_season), seasons[0])
            episodes_count = max(1, current.get("episode_count", 1))
    except Exception:
        pass
    return seasons, episodes_count

def pick_featured(items):
    return next((i for i in items if i.get("backdrop_path") and i.get("overview")), items[0] if items else None)

@app.route("/", methods=["GET"])
def movies_home():
    query = request.args.get("q")
    watch_id = request.args.get("watch")
    movies = []

    if query:
        url = f"https://api.themoviedb.org/3/search/movie?api_key={API_KEY}&query={query}&language=ar"
        title_header = f"نتائج البحث عن الأفلام: {query}"
        movies = requests.get(url).json().get("results", [])
    else:
        title_header = "أحدث وأشهر الأفلام"
        for page in range(1, 4):
            url = f"https://api.themoviedb.org/3/movie/popular?api_key={API_KEY}&language=ar&page={page}"
            movies.extend(requests.get(url).json().get("results", []))

    return render_template(
        "index.html",
        items=movies,
        featured=pick_featured(movies),
        title_header=title_header,
        watch_id=watch_id,
        media_type="movie"
    )

@app.route("/tv", methods=["GET"])
def tv_home():
    query = request.args.get("q")
    watch_id = request.args.get("watch")
    season = request.args.get("s", default=1, type=int)
    episode = request.args.get("e", default=1, type=int)
    shows = []

    if query:
        url = f"https://api.themoviedb.org/3/search/tv?api_key={API_KEY}&query={query}&language=ar"
        title_header = f"نتائج البحث عن المسلسلات: {query}"
        shows = requests.get(url).json().get("results", [])
    else:
        title_header = "أحدث وأشهر المسلسلات"
        for page in range(1, 4):
            url = f"https://api.themoviedb.org/3/tv/popular?api_key={API_KEY}&language=ar&page={page}"
            shows.extend(requests.get(url).json().get("results", []))

    seasons, episodes_count = get_tv_seasons(watch_id, season) if watch_id else ([], 1)
    return render_template(
        "index.html",
        items=shows,
        featured=pick_featured(shows),
        title_header=title_header,
        watch_id=watch_id,
        media_type="tv",
        seasons=seasons,
        selected_season=season,
        selected_episode=episode,
        episodes_count=episodes_count
    )

@app.route("/anime", methods=["GET"])
def anime_home():
    query = request.args.get("q")
    watch_id = request.args.get("watch")
    season = request.args.get("s", default=1, type=int)
    episode = request.args.get("e", default=1, type=int)
    animes = []

    if query:
        url = f"https://api.themoviedb.org/3/search/tv?api_key={API_KEY}&query={query}&language=ar"
        title_header = f"نتائج البحث عن الأنمي: {query}"
        results = requests.get(url).json().get("results", [])
        animes = [item for item in results if 16 in item.get("genre_ids", []) and item.get("original_language") == "ja"]
    else:
        title_header = "أحدث وأشهر الأنميات"
        for page in range(1, 4):
            url = f"https://api.themoviedb.org/3/discover/tv?api_key={API_KEY}&language=ar&with_genres=16&with_original_language=ja&sort_by=popularity.desc&page={page}"
            animes.extend(requests.get(url).json().get("results", []))

    seasons, episodes_count = get_tv_seasons(watch_id, season) if watch_id else ([], 1)
    return render_template(
        "index.html",
        items=animes,
        featured=pick_featured(animes),
        title_header=title_header,
        watch_id=watch_id,
        media_type="anime",
        seasons=seasons,
        selected_season=season,
        selected_episode=episode,
        episodes_count=episodes_count
    )

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
