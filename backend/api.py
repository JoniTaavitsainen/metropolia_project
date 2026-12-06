import os
import re
import secrets
from datetime import timedelta

from flask import Flask, jsonify, request, send_from_directory, session

import sql
from auth import authenticate_user, create_user
from game_engine import Game, GameError, fetch_weather, get_airport

FRONTEND_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "frontend")
)

app = Flask(__name__, static_folder=FRONTEND_DIR, static_url_path="")
# Set SECRET_KEY in the environment to keep sessions valid across restarts.
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=timedelta(days=7),
)

# Dev origins allowed to call the API from another port (e.g. Live Server).
_DEV_ORIGIN = re.compile(r"^http://(localhost|127\.0\.0\.1)(:\d+)?$")


@app.after_request
def add_cors_headers(response):
    origin = request.headers.get("Origin", "")
    if _DEV_ORIGIN.match(origin):
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        response.headers["Vary"] = "Origin"
    return response


@app.get("/")
def index():
    return send_from_directory(FRONTEND_DIR, "index.html")


@app.route("/api/<path:_path>", methods=["OPTIONS"])
def preflight(_path):
    return "", 204


def _json_body():
    return request.get_json(silent=True) or {}


def _error(message, status):
    return jsonify(success=False, message=message), status


def _current_account_id():
    return session.get("account_id")


def _require_login():
    """Returns an error response if nobody is logged in, otherwise None."""
    if _current_account_id() is None:
        return _error("Kirjaudu ensin sisään.", 401)
    return None


def _get_account_id_by_name(name):
    row = sql.sql_fetchone(
        "SELECT id FROM account WHERE screen_name = %s", (name,)
    )
    return row[0] if row else None


# ---------- auth ----------

@app.post("/api/register")
def register():
    data = _json_body()
    name = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))

    ok, message = create_user(name, password)
    return jsonify(success=ok, message=message), (200 if ok else 400)


@app.post("/api/login")
def login():
    data = _json_body()
    name = str(data.get("username", "")).strip()
    password = str(data.get("password", ""))

    if not name or not password or not authenticate_user(name, password):
        return _error("Väärä käyttäjänimi tai salasana", 401)

    account_id = _get_account_id_by_name(name)
    if account_id is None:
        return _error("Väärä käyttäjänimi tai salasana", 401)

    session.clear()
    session.permanent = True
    session["account_id"] = account_id
    session["username"] = name
    return jsonify(success=True, message="Kirjautuminen onnistui!", username=name)


@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify(success=True, message="Kirjauduttu ulos.")


@app.get("/api/me")
def me():
    if _current_account_id() is None:
        return jsonify(success=True, loggedIn=False)
    return jsonify(success=True, loggedIn=True, username=session.get("username"))


# ---------- saves ----------

@app.get("/api/saves")
def list_saves():
    denied = _require_login()
    if denied:
        return denied

    account_id = _current_account_id()
    rows = sql.sql_result(
        "SELECT id, last_played, slot FROM game WHERE account_id = %s "
        "ORDER BY last_played DESC, id DESC",
        (account_id,),
    ) or []
    used = [slot for _, _, slot in rows if slot]
    next_slot = max(used, default=0) + 1
    saves = []
    for game_id, last_played, slot in sorted(rows, key=lambda row: row[0]):
        if not slot:
            slot = next_slot
            next_slot += 1
            sql.sql_execute("UPDATE game SET slot = %s WHERE id = %s", (slot, game_id))
        saves.append({"id": game_id, "slot": slot, "lastPlayed": str(last_played)})
    saves.sort(key=lambda save: (save["lastPlayed"], save["id"]), reverse=True)
    stats = sql.sql_fetchone(
        "SELECT win, loss FROM account WHERE id = %s", (account_id,)
    )
    return jsonify(
        success=True,
        saves=saves,
        wins=stats[0] if stats else 0,
        losses=stats[1] if stats else 0,
    )


@app.post("/api/saves")
def new_save():
    denied = _require_login()
    if denied:
        return denied

    account_id = _current_account_id()
    rows = sql.sql_result("SELECT slot FROM game WHERE account_id = %s", (account_id,)) or []
    if len(rows) >= 5:
        return _error("Voit luoda enintään 5 tallennusta.", 409)
    used_slots = {slot for (slot,) in rows}
    slot = 1
    while slot in used_slots:
        slot += 1
    game_id = sql.sql_execute(
        "INSERT INTO game (account_id, slot, last_played) VALUES (%s, %s, NOW())",
        (account_id, slot),
    )
    return jsonify(success=True, message="Tallennus luotu.", id=game_id), 201

@app.post("/api/saves/<int:game_id>/delete")
def delete_save(game_id):
    denied = _require_login()
    if denied:
        return denied
    account_id = _current_account_id()
    save = sql.sql_fetchone(
        "SELECT id FROM game WHERE id = %s AND account_id = %s", (game_id, account_id))
    if save is None:
        return _error("Tallennusta ei löytynyt.", 404)
    sql.sql_execute("DELETE FROM game WHERE id = %s AND account_id = %s", (game_id, account_id))
    return jsonify(success=True, message="Tallennus poistettu.")

@app.errorhandler(GameError)
def handle_game_error(error):
    return _error(error.message, error.status)


def _load_game(game_id):
    if _current_account_id() is None:
        raise GameError("Kirjaudu ensin sisään.", 401)
    return Game.load(_current_account_id(), game_id)


def _game_response(game, **extra):
    ended = game.check_end()
    if ended:
        session.pop("pending", None)
        return jsonify(success=True, ended=ended, **extra)
    return jsonify(success=True, state=game.state(), **extra)


@app.get("/api/saves/<int:game_id>")
def get_game(game_id):
    return _game_response(_load_game(game_id))


@app.get("/api/saves/<int:game_id>/weather")
def game_weather(game_id):
    game = _load_game(game_id)
    return jsonify(success=True, weather=fetch_weather(get_airport(game.icao)))


@app.post("/api/saves/<int:game_id>/event")
def start_event(game_id):
    game = _load_game(game_id)
    scene = game.start_event(str(_json_body().get("area", "")), session.get("pending"))
    session["pending"] = scene
    return jsonify(success=True, scene={
        "area": scene["area"], "text": scene["text"], "choices": scene["choices"]})


@app.post("/api/saves/<int:game_id>/event/choose")
def choose_event(game_id):
    game = _load_game(game_id)
    message = game.resolve_event(session.get("pending"), _json_body().get("choice"))
    session.pop("pending", None)
    return _game_response(game, message=message)


@app.post("/api/saves/<int:game_id>/travel")
def travel(game_id):
    game = _load_game(game_id)
    data = _json_body()
    game.travel(str(data.get("mode", "")), data.get("icao"))
    session.pop("pending", None)
    return _game_response(game)


@app.post("/api/saves/<int:game_id>/save")
def save_game(game_id):
    _load_game(game_id).save()
    session.pop("pending", None)
    return jsonify(success=True, message="Peli tallennettu.")


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)