import logging
import hashlib
import secrets
import sqlite3
import sys
from functools import lru_cache
from pathlib import Path
from threading import Lock
from time import sleep

import requests
from anime_parsers_ru import KodikParser
from flask import Flask, Response, jsonify, request, send_from_directory


ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "animehub.db"
QUALITY = "720"
DEFAULT_ID = "20"
DEFAULT_ID_TYPE = "shikimori"
DEFAULT_TITLE = "Наруто"

app = Flask(__name__, static_folder=None)
parser_lock = Lock()
search_cache = {}
info_cache = {}
embed_cache = {}
poster_cache = {}
poster_valid_cache = {}
details_cache = {}
catalog_cache = {}
shikimori_details_cache = {}
related_seasons_cache = {}


def db():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def init_db():
    with db() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT,
                auth_provider TEXT NOT NULL DEFAULT 'local',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS favorites (
                user_id INTEGER NOT NULL,
                id_type TEXT NOT NULL,
                anime_id TEXT NOT NULL,
                title TEXT NOT NULL,
                poster TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(user_id, id_type, anime_id),
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS watch_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                id_type TEXT NOT NULL,
                anime_id TEXT NOT NULL,
                title TEXT NOT NULL,
                poster TEXT,
                episode INTEGER NOT NULL DEFAULT 1,
                season_label TEXT,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            """
        )


def hash_password(password):
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120000).hex()
    return f"{salt}${digest}"


def verify_password(password, stored):
    if not stored or "$" not in stored:
        return False
    salt, digest = stored.split("$", 1)
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120000).hex()
    return secrets.compare_digest(candidate, digest)


def current_user():
    header = request.headers.get("Authorization", "")
    token = header.removeprefix("Bearer ").strip()
    if not token:
        return None
    with db() as connection:
        row = connection.execute(
            "SELECT users.* FROM sessions JOIN users ON users.id = sessions.user_id WHERE sessions.token = ?",
            (token,),
        ).fetchone()
    return dict(row) if row else None


def public_user(row):
    return {"id": row["id"], "username": row["username"], "email": row["email"], "auth_provider": row["auth_provider"]}

SEARCH_ALIASES = {
    "наруто": ["naruto"],
    "боруто": ["boruto"],
    "блич": ["bleach"],
    "ван пис": ["one piece"],
    "ван-пис": ["one piece"],
    "атака титанов": ["attack on titan", "shingeki no kyojin"],
    "тетрадь смерти": ["death note"],
}

FRANCHISE_SEASONS = {
    "naruto": [
        {
            "id": "20",
            "id_type": "shikimori",
            "title": "Наруто",
            "label": "Сезон 1: Наруто",
            "year": 2002,
            "series_count": 220,
        },
        {
            "id": "1735",
            "id_type": "shikimori",
            "title": "Наруто: Ураганные хроники",
            "label": "Сезон 2: Ураганные хроники",
            "year": 2007,
            "series_count": 500,
        },
    ]
}

LOG_PATH = ROOT / "server.log"
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    handlers=[
        logging.FileHandler(LOG_PATH, encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)


@app.after_request
def add_cors_headers(response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type"
    response.headers["Access-Control-Allow-Methods"] = "GET, OPTIONS"
    return response


@lru_cache(maxsize=1)
def parser():
    logging.info("Initializing KodikParser")
    token = KodikParser.get_token()
    return KodikParser(token=token, use_lxml=True, validate_token=False)


def with_retries(label, callback):
    last_error = None

    with parser_lock:
        for attempt in range(3):
            try:
                logging.info("%s attempt=%s", label, attempt + 1)
                return callback(parser())
            except Exception as exc:
                last_error = exc
                logging.exception("%s failed attempt=%s", label, attempt + 1)
                parser.cache_clear()
                sleep(0.8 * (attempt + 1))

    raise RuntimeError(str(last_error))


def pick_id(item):
    for key in ("shikimori_id", "shikimoriId", "shikimoriID"):
        if item.get(key):
            return str(item[key]), "shikimori"
    for key in ("kinopoisk_id", "kinopoiskId", "kinopoiskID"):
        if item.get(key):
            return str(item[key]), "kinopoisk"
    if item.get("id"):
        return str(item["id"]), "kodik"
    return "", ""


def normalize_search_item(item):
    material = item.get("material_data") or {}
    item_id, id_type = pick_id(item)
    title = (
        material.get("title")
        or item.get("title")
        or item.get("title_orig")
        or item.get("other_title")
        or "Без названия"
    )

    normalized = {
        "id": item_id,
        "id_type": id_type,
        "title": title,
        "title_orig": material.get("anime_title") or item.get("title_orig") or "",
        "year": material.get("year") or item.get("year") or "",
        "poster": material.get("poster_url") or material.get("anime_poster_url") or "",
        "episodes": item.get("episodes_count") or item.get("last_episode") or "",
        "raw_type": item.get("type") or "",
    }
    if not is_valid_image_url(normalized["poster"]):
        normalized["poster"] = find_catalog_poster(
            normalized["id"],
            normalized["id_type"],
            normalized["title"],
        )
    return normalized


def normalize_shikimori_item(item):
    poster = item.get("image") or {}
    poster_url = poster.get("original") or poster.get("preview") or poster.get("x96") or ""
    if poster_url and poster_url.startswith("/"):
        poster_url = f"https://shikimori.one{poster_url}"

    return {
        "id": str(item.get("id") or ""),
        "id_type": "shikimori",
        "title": item.get("russian") or item.get("name") or "Аниме",
        "title_orig": item.get("name") or "",
        "year": (item.get("aired_on") or "")[:4],
        "poster": poster_url,
        "episodes": item.get("episodes") or item.get("episodes_aired") or "",
        "score": item.get("score") or "",
        "raw_type": item.get("kind") or "anime",
    }


def find_shikimori_details(anime_id):
    anime_id = str(anime_id)
    if anime_id in shikimori_details_cache:
        return shikimori_details_cache[anime_id]

    try:
        response = requests.get(
            f"https://shikimori.one/api/animes/{anime_id}",
            headers={"User-Agent": "AnimeHub local viewer"},
            timeout=10,
        )
        response.raise_for_status()
        data = response.json()
        normalized = normalize_shikimori_item(data)
        genres = data.get("genres") or []
        studios = data.get("studios") or []
        details = {
            **normalized,
            "description": data.get("description") or "",
            "description_html": data.get("description_html") or "",
            "score": data.get("score") or normalized.get("score") or "",
            "duration": data.get("duration") or "",
            "status": data.get("status") or "",
            "genres": [genre.get("russian") or genre.get("name") for genre in genres if genre],
            "studio": studios[0].get("name") if studios else "",
            "episodes": data.get("episodes") or data.get("episodes_aired") or normalized.get("episodes") or "",
            "year": (data.get("aired_on") or "")[:4] or normalized.get("year") or "",
        }
    except Exception:
        logging.exception("Shikimori details failed id=%s", anime_id)
        details = {}

    shikimori_details_cache[anime_id] = details
    return details


def related_seasons_from_shikimori(anime_id):
    anime_id = str(anime_id)
    if anime_id in related_seasons_cache:
        return related_seasons_cache[anime_id]

    allowed_relations = {"prequel", "sequel"}
    allowed_kinds = {"tv", "tv_13", "tv_24", "tv_48", "ona"}
    seen = set()
    queue = [anime_id]
    seasons = {}

    while queue and len(seen) < 18:
        current_id = str(queue.pop(0))
        if current_id in seen:
            continue
        seen.add(current_id)

        current_details = find_shikimori_details(current_id)
        if current_details:
            kind = current_details.get("raw_type") or current_details.get("kind") or "tv"
            episodes = int(current_details.get("episodes") or 0)
            if kind in allowed_kinds or episodes > 6:
                seasons[current_id] = {
                    "id": current_id,
                    "id_type": "shikimori",
                    "title": current_details.get("title") or "Аниме",
                    "label": current_details.get("title") or f"Сезон {len(seasons) + 1}",
                    "year": current_details.get("year") or "",
                    "series_count": episodes or 1,
                }

        try:
            response = requests.get(
                f"https://shikimori.one/api/animes/{current_id}/related",
                headers={"User-Agent": "AnimeHub local viewer"},
                timeout=10,
            )
            response.raise_for_status()
            related = response.json()
        except Exception:
            logging.exception("Shikimori related failed id=%s", current_id)
            continue

        for item in related:
            relation = (item.get("relation") or "").lower().replace(" ", "_")
            anime = item.get("anime") or {}
            next_id = str(anime.get("id") or "")
            if relation in allowed_relations and next_id and next_id not in seen and next_id not in queue:
                queue.append(next_id)

    result = list(seasons.values())
    result.sort(key=lambda item: (str(item.get("year") or "9999"), int(item.get("id") or 0)))
    for index, item in enumerate(result, start=1):
        item["label"] = f"Сезон {index}: {item['title']}"

    related_seasons_cache[anime_id] = result
    return result


def is_valid_image_url(url):
    if not url:
        return False
    if url in poster_valid_cache:
        return poster_valid_cache[url]

    try:
        response = requests.get(url, timeout=6, stream=True)
        content_type = response.headers.get("content-type", "")
        ok = response.ok and content_type.startswith("image/")
        response.close()
    except Exception:
        ok = False

    poster_valid_cache[url] = ok
    return ok


def find_catalog_poster(anime_id="", id_type="", title=""):
    cache_key = f"{id_type}:{anime_id}:{title}".lower()
    if cache_key in poster_cache:
        return poster_cache[cache_key]

    query = """
    query ($search: String, $idMal: Int) {
      Media(search: $search, idMal: $idMal, type: ANIME) {
        coverImage { extraLarge large medium }
      }
    }
    """
    variables = {"search": title or None, "idMal": None}

    if id_type == "shikimori" and str(anime_id).isdigit():
      variables["idMal"] = int(anime_id)

    try:
        response = requests.post(
            "https://graphql.anilist.co",
            json={"query": query, "variables": variables},
            timeout=8,
        )
        response.raise_for_status()
        cover = (response.json().get("data", {}).get("Media") or {}).get("coverImage") or {}
        poster = cover.get("extraLarge") or cover.get("large") or cover.get("medium") or ""
    except Exception:
        logging.exception("Poster lookup failed id=%s type=%s title=%s", anime_id, id_type, title)
        poster = ""

    poster_cache[cache_key] = poster
    return poster


def find_catalog_details(anime_id="", id_type="", title=""):
    cache_key = f"{id_type}:{anime_id}:{title}".lower()
    if cache_key in details_cache:
        return details_cache[cache_key]

    query = """
    query ($search: String, $idMal: Int) {
      Media(search: $search, idMal: $idMal, type: ANIME) {
        title { romaji english native }
        coverImage { extraLarge large medium }
        bannerImage
        description(asHtml: false)
        seasonYear
        episodes
        status
        genres
        averageScore
        duration
        studios(isMain: true) { nodes { name } }
      }
    }
    """
    variables = {"search": title or None, "idMal": None}

    if id_type == "shikimori" and str(anime_id).isdigit():
        variables["idMal"] = int(anime_id)

    try:
        response = requests.post(
            "https://graphql.anilist.co",
            json={"query": query, "variables": variables},
            timeout=8,
        )
        response.raise_for_status()
        media = response.json().get("data", {}).get("Media") or {}
        cover = media.get("coverImage") or {}
        title_data = media.get("title") or {}
        studios = media.get("studios", {}).get("nodes") or []
        details = {
            "title_romaji": title_data.get("romaji") or "",
            "title_english": title_data.get("english") or "",
            "title_native": title_data.get("native") or "",
            "poster": cover.get("extraLarge") or cover.get("large") or cover.get("medium") or "",
            "banner": media.get("bannerImage") or "",
            "description": media.get("description") or "",
            "year": media.get("seasonYear") or "",
            "episodes": media.get("episodes") or "",
            "status": media.get("status") or "",
            "genres": media.get("genres") or [],
            "score": media.get("averageScore") or "",
            "duration": media.get("duration") or "",
            "studio": studios[0].get("name") if studios else "",
        }
    except Exception:
        logging.exception("Details lookup failed id=%s type=%s title=%s", anime_id, id_type, title)
        details = {}

    details_cache[cache_key] = details
    return details


def search_variants(query):
    normalized = query.lower().replace("ё", "е").strip()
    variants = [query]

    for key, aliases in SEARCH_ALIASES.items():
        if key in normalized:
            variants.extend(aliases)

    return list(dict.fromkeys(variants))


def franchise_for_query(query):
    normalized = query.lower().replace("ё", "е").strip()
    if "наруто" in normalized or "naruto" in normalized:
        return FRANCHISE_SEASONS["naruto"]
    return []


def franchise_for_anime(anime_id, id_type):
    for seasons in FRANCHISE_SEASONS.values():
        if any(str(season["id"]) == str(anime_id) and season["id_type"] == id_type for season in seasons):
            return seasons
    if id_type == "shikimori":
        return related_seasons_from_shikimori(anime_id)
    return []


def search_score(item, query):
    query_norm = query.lower().replace("ё", "е").strip()
    title = (item.get("title") or "").lower().replace("ё", "е")
    title_orig = (item.get("title_orig") or "").lower().replace("ё", "е")
    raw_type = item.get("raw_type") or ""
    score = 0

    if "serial" in raw_type:
        score += 120
    if title == query_norm or title_orig == query_norm:
        score += 90
    if query_norm and (query_norm in title or query_norm in title_orig):
        score += 40
    if item.get("id") == "20" and ("наруто" in query_norm or "naruto" in query_norm):
        score += 200
    if any(marker in title for marker in ("фильм", "movie")):
        score -= 35
    if any(char.isdigit() for char in title):
        score -= 8

    return score


@app.get("/")
def index():
    return send_from_directory(ROOT, "index.html")


@app.get("/<path:path>")
def static_files(path):
    return send_from_directory(ROOT, path)


@app.get("/api/search")
def search():
    query = request.args.get("q", "").strip()
    if len(query) < 2:
        return jsonify({"ok": False, "error": "Введите минимум 2 символа"}), 400

    cache_key = query.lower()
    if cache_key in search_cache:
        return jsonify({"ok": True, "results": search_cache[cache_key]})

    try:
        raw_items = []
        for variant in search_variants(query):
            raw_items.extend(
                with_retries(
                    f"search {variant}",
                    lambda p, variant=variant: p.search(
                        variant,
                        limit=30,
                        only_anime=True,
                        include_material_data=True,
                    ),
                )
            )
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 502

    by_key = {}
    for item in raw_items:
        normalized = normalize_search_item(item)
        key = f"{normalized['id_type']}:{normalized['id']}"
        if normalized["id"] and normalized["id_type"]:
            by_key[key] = normalized

    results = list(by_key.values())
    for season in franchise_for_query(query):
        key = f"{season['id_type']}:{season['id']}"
        if key not in by_key:
            results.append(
                {
                    "id": season["id"],
                    "id_type": season["id_type"],
                    "title": season["title"],
                    "title_orig": "",
                    "year": season["year"],
                    "poster": "",
                    "episodes": season["series_count"],
                    "raw_type": "anime-serial",
                }
            )
    results.sort(key=lambda item: search_score(item, query), reverse=True)
    results = [item for item in results if item["id"] and item["id_type"]]
    search_cache[cache_key] = results
    return jsonify({"ok": True, "results": results, "seasons": franchise_for_query(query)})


@app.get("/api/catalog")
def catalog():
    order = request.args.get("order", "popularity").strip() or "popularity"
    limit = min(max(int(request.args.get("limit", "12")), 1), 24)
    cache_key = f"{order}:{limit}"
    if cache_key in catalog_cache:
        return jsonify({"ok": True, "results": catalog_cache[cache_key]})

    try:
        response = requests.get(
            "https://shikimori.one/api/animes",
            params={
                "order": order,
                "limit": limit,
                "censored": "true",
            },
            headers={"User-Agent": "AnimeHub local catalog"},
            timeout=12,
        )
        response.raise_for_status()
        results = [normalize_shikimori_item(item) for item in response.json()]
        results = [item for item in results if item["id"]]
    except Exception as exc:
        logging.exception("Shikimori catalog failed")
        return jsonify({"ok": False, "error": str(exc)}), 502

    catalog_cache[cache_key] = results
    return jsonify({"ok": True, "results": results})


@app.get("/api/anime/<id_type>/<anime_id>")
def anime_info(id_type, anime_id):
    cache_key = f"{id_type}:{anime_id}"
    if cache_key in info_cache:
        return jsonify({"ok": True, "anime": info_cache[cache_key]})

    try:
        info = with_retries(
            f"info {cache_key}",
            lambda p: p.get_info(anime_id, id_type),
        )
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 502

    translations = info.get("translations") or []
    series_count = int(info.get("series_count") or 1)
    shiki_details = find_shikimori_details(anime_id) if id_type == "shikimori" else {}
    details = find_catalog_details(anime_id, id_type)
    anime = {
        "id": anime_id,
        "id_type": id_type,
        "series_count": series_count,
        "translations": translations,
        "title": shiki_details.get("title") or "",
        "title_orig": shiki_details.get("title_orig") or "",
        "year": shiki_details.get("year") or details.get("year") or "",
        "poster": shiki_details.get("poster") or details.get("poster") or find_catalog_poster(anime_id, id_type),
        "banner": details.get("banner") or "",
        "description": shiki_details.get("description") or details.get("description") or "",
        "title_romaji": details.get("title_romaji") or "",
        "title_english": details.get("title_english") or "",
        "title_native": details.get("title_native") or "",
        "genres": shiki_details.get("genres") or details.get("genres") or [],
        "score": shiki_details.get("score") or details.get("score") or "",
        "duration": shiki_details.get("duration") or details.get("duration") or "",
        "studio": shiki_details.get("studio") or details.get("studio") or "",
        "status": shiki_details.get("status") or details.get("status") or "",
    }
    info_cache[cache_key] = anime
    return jsonify({"ok": True, "anime": anime})


@app.get("/api/seasons/<id_type>/<anime_id>")
def anime_seasons(id_type, anime_id):
    seasons = franchise_for_anime(anime_id, id_type)
    if not seasons:
        seasons = [
            {
                "id": anime_id,
                "id_type": id_type,
                "title": request.args.get("title", "Сезон 1"),
                "label": "Сезон 1",
                "series_count": "",
            }
        ]
    return jsonify({"ok": True, "seasons": seasons})


@app.get("/api/embed/<id_type>/<anime_id>")
def anime_embed(id_type, anime_id):
    episode = int(request.args.get("episode", "1"))
    cache_key = f"{id_type}:{anime_id}"

    if cache_key not in embed_cache:
        try:
            embed_cache[cache_key] = with_retries(
                f"embed {cache_key}",
                lambda p: p.get_embed_link(anime_id, id_type, https=True),
            )
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 502

    url = embed_cache[cache_key]
    sep = "&" if "?" in url else "?"
    if "episode=" not in url:
        url = f"{url}{sep}episode={episode}"
    else:
        from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

        parts = urlsplit(url)
        params = dict(parse_qsl(parts.query))
        params["episode"] = str(episode)
        url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(params), parts.fragment))

    return jsonify({"ok": True, "embed_url": url, "episode": episode})


@app.get("/api/default")
def default_anime():
    return jsonify(
        {
            "ok": True,
            "anime": {
                "id": DEFAULT_ID,
                "id_type": DEFAULT_ID_TYPE,
                "title": DEFAULT_TITLE,
                "poster": find_catalog_poster(DEFAULT_ID, DEFAULT_ID_TYPE, DEFAULT_TITLE),
            },
        }
    )


@app.get("/api/poster/<id_type>/<anime_id>")
def poster(id_type, anime_id):
    title = request.args.get("title", "")
    return jsonify(
        {
            "ok": True,
            "poster": find_catalog_poster(anime_id, id_type, title),
        }
    )


@app.get("/api/image")
def image_proxy():
    url = request.args.get("url", "")
    if not url.startswith(("https://shikimori.one/", "https://shikimori.me/", "https://shikimori.org/", "https://s4.anilist.co/")):
        return Response(status=400)
    try:
        response = requests.get(url, timeout=12, headers={"User-Agent": "AnimeHub image proxy"})
        response.raise_for_status()
        content_type = response.headers.get("content-type", "image/jpeg")
        return Response(response.content, content_type=content_type)
    except Exception:
        logging.exception("Image proxy failed url=%s", url)
        return Response(status=404)


@app.post("/api/auth/register")
def register():
    data = request.get_json(force=True) or {}
    username = (data.get("username") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    if not username.startswith("@") or len(username) < 3:
        return jsonify({"ok": False, "error": "Юзернейм должен начинаться с @"}), 400
    if "@" not in email or len(password) < 6:
        return jsonify({"ok": False, "error": "Нужна почта и пароль от 6 символов"}), 400
    try:
        with db() as connection:
            cursor = connection.execute(
                "INSERT INTO users (username, email, password_hash, auth_provider) VALUES (?, ?, ?, 'local')",
                (username, email, hash_password(password)),
            )
            user_id = cursor.lastrowid
            token = secrets.token_urlsafe(32)
            connection.execute("INSERT INTO sessions (token, user_id) VALUES (?, ?)", (token, user_id))
            row = connection.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return jsonify({"ok": True, "token": token, "user": public_user(row)})
    except sqlite3.IntegrityError:
        return jsonify({"ok": False, "error": "Такой username или email уже есть"}), 409


@app.post("/api/auth/login")
def login():
    data = request.get_json(force=True) or {}
    login_value = (data.get("login") or "").strip().lower()
    password = data.get("password") or ""
    with db() as connection:
        row = connection.execute(
            "SELECT * FROM users WHERE lower(username) = ? OR lower(email) = ?",
            (login_value, login_value),
        ).fetchone()
        if not row or not verify_password(password, row["password_hash"]):
            return jsonify({"ok": False, "error": "Неверный логин или пароль"}), 401
        token = secrets.token_urlsafe(32)
        connection.execute("INSERT INTO sessions (token, user_id) VALUES (?, ?)", (token, row["id"]))
    return jsonify({"ok": True, "token": token, "user": public_user(row)})


@app.get("/api/auth/me")
def me():
    user = current_user()
    if not user:
        return jsonify({"ok": False, "error": "Не авторизован"}), 401
    return jsonify({"ok": True, "user": public_user(user)})


@app.get("/api/me/library")
def library():
    user = current_user()
    if not user:
        return jsonify({"ok": False, "error": "Не авторизован"}), 401
    with db() as connection:
        favorites = [dict(row) for row in connection.execute("SELECT * FROM favorites WHERE user_id = ? ORDER BY created_at DESC", (user["id"],))]
        history = [dict(row) for row in connection.execute("SELECT * FROM watch_history WHERE user_id = ? ORDER BY updated_at DESC LIMIT 50", (user["id"],))]
    return jsonify({"ok": True, "favorites": favorites, "history": history})


@app.post("/api/me/favorites")
def save_favorite():
    user = current_user()
    if not user:
        return jsonify({"ok": False, "error": "Не авторизован"}), 401
    data = request.get_json(force=True) or {}
    with db() as connection:
        connection.execute(
            """
            INSERT OR REPLACE INTO favorites (user_id, id_type, anime_id, title, poster)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user["id"], data.get("id_type"), str(data.get("id")), data.get("title") or "Аниме", data.get("poster") or ""),
        )
    return jsonify({"ok": True})


@app.post("/api/me/history")
def save_history():
    user = current_user()
    if not user:
        return jsonify({"ok": False, "error": "Не авторизован"}), 401
    data = request.get_json(force=True) or {}
    with db() as connection:
        connection.execute(
            """
            INSERT INTO watch_history (user_id, id_type, anime_id, title, poster, episode, season_label)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user["id"],
                data.get("id_type"),
                str(data.get("id")),
                data.get("title") or "Аниме",
                data.get("poster") or "",
                int(data.get("episode") or 1),
                data.get("season_label") or "",
            ),
        )
    return jsonify({"ok": True})


if __name__ == "__main__":
    init_db()
    logging.info("Starting anime server on http://127.0.0.1:8011/")
    app.run(host="127.0.0.1", port=8011, debug=False, threaded=True, use_reloader=False)
