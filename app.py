from flask import Flask, render_template, request
import requests
import os

app = Flask(__name__)
API_KEY = "0eacef06dfde019f78049894361ee9fb"

@app.route("/", methods=["GET"])
def movies_home():
    query = request.args.get("q")
    watch_id = request.args.get("watch")
    movies = []

    if query:
        url = f"https://api.themoviedb.org/3/search/movie?api_key={API_KEY}&query={query}&language=ar"
        title_header = f"نتائج البحث عن الأفلام: {query}"
        response = requests.get(url).json()
        movies = response.get("results", [])
    else:
        title_header = "🔥 أحدث وأشهر الأفلام"
        for page in range(1, 4):
            url = f"https://api.themoviedb.org/3/movie/popular?api_key={API_KEY}&language=ar&page={page}"
            response = requests.get(url).json()
            movies.extend(response.get("results", []))

    return render_template("index.html", items=movies, title_header=title_header, watch_id=watch_id, media_type="movie")

@app.route("/tv", methods=["GET"])
def tv_home():
    query = request.args.get("q")
    watch_id = request.args.get("watch")
    shows = []

    if query:
        url = f"https://api.themoviedb.org/3/search/tv?api_key={API_KEY}&query={query}&language=ar"
        title_header = f"نتائج البحث عن المسلسلات: {query}"
        response = requests.get(url).json()
        shows = response.get("results", [])
    else:
        title_header = "📺 أحدث وأشهر المسلسلات"
        for page in range(1, 4):
            url = f"https://api.themoviedb.org/3/tv/popular?api_key={API_KEY}&language=ar&page={page}"
            response = requests.get(url).json()
            shows.extend(response.get("results", []))

    return render_template("index.html", items=shows, title_header=title_header, watch_id=watch_id, media_type="tv")

@app.route("/anime", methods=["GET"])
def anime_home():
    query = request.args.get("q")
    watch_id = request.args.get("watch")
    animes = []

    if query:
        url = f"https://api.themoviedb.org/3/search/tv?api_key={API_KEY}&query={query}&language=ar"
        title_header = f"نتائج البحث عن الأنمي: {query}"
        response = requests.get(url).json()
        animes = response.get("results", [])
    else:
        title_header = "⛩️ أحدث وأشهر الأنميات"
        for page in range(1, 4):
            url = f"https://api.themoviedb.org/3/discover/tv?api_key={API_KEY}&with_genres=16&with_original_language=ja&sort_by=popularity.desc&language=ar&page={page}"
            response = requests.get(url).json()
            animes.extend(response.get("results", []))

    return render_template("index.html", items=animes, title_header=title_header, watch_id=watch_id, media_type="anime")

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
