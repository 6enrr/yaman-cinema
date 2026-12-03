from flask import Flask, render_template, request, redirect
import requests
import os

app = Flask(__name__)
API_KEY = os.environ.get("TMDB_API_KEY", "")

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

    featured = next((m for m in movies if m.get("backdrop_path") and m.get("overview")), movies[0] if movies else None)
    return render_template("index.html", items=movies, featured=featured, title_header=title_header, watch_id=watch_id, media_type="movie")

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

    featured = next((s for s in shows if s.get("backdrop_path") and s.get("overview")), shows[0] if shows else None)
    return render_template("index.html", items=shows, featured=featured, title_header=title_header, watch_id=watch_id, media_type="tv")

@app.route("/watch/<media_type>/<int:item_id>")
def redirect_old_watch(media_type, item_id):
    if media_type == "tv":
        return redirect(f"/tv?watch={item_id}")
    return redirect(f"/?watch={item_id}")

@app.errorhandler(404)
def fallback(e):
    return redirect("/")

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
