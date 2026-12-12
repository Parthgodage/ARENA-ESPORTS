from flask import Flask, render_template, request, jsonify
import sqlite3

app = Flask(__name__)
DATABASE = "database.db"

GAME_LIMITS = {"BGMI": 16, "FREE FIRE": 12}
GAME_MAPS = {"BGMI": ["Rondo", "Erangel", "Miramar"], "FREE FIRE": ["Bermuda"]}


def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = get_db()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS teams (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            game TEXT NOT NULL,
            team_name TEXT NOT NULL,
            registered_name TEXT,
            igl_name TEXT
        );

        CREATE TABLE IF NOT EXISTS matches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            game TEXT NOT NULL,
            match_no INTEGER NOT NULL,
            map_name TEXT NOT NULL,
            UNIQUE(game, match_no)
        );

        CREATE TABLE IF NOT EXISTS scores (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            team_id INTEGER NOT NULL,
            match_no INTEGER NOT NULL,
            game TEXT NOT NULL,
            kill_points INTEGER DEFAULT 0,
            position_points INTEGER DEFAULT 0,
            FOREIGN KEY(team_id) REFERENCES teams(id),
            UNIQUE(team_id, match_no, game)
        );
    """)
    conn.commit()
    conn.close()


def valid_game(game):
    if not game:
        return None
    game = game.upper().strip()
    return game if game in GAME_LIMITS else None


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/bgmi")
def bgmi():
    return render_template("bgmi.html")


@app.route("/freefire")
def freefire():
    return render_template("freefire.html")


@app.route("/admin")
def admin():
    return render_template("admin.html")


@app.route("/leaderboard")
def leaderboard():
    return render_template("leaderboard.html")


@app.route("/api/teams", methods=["POST"])
def add_team():
    data = request.get_json(silent=True) or {}
    game = valid_game(data.get("game"))
    team_name = str(data.get("team_name", "")).strip()
    registered_name = str(data.get("registered_name", "")).strip()
    igl_name = str(data.get("igl_name", "")).strip()

    if not game or not team_name or not registered_name or not igl_name:
        return jsonify(error="Please fill all team details."), 400

    conn = get_db()
    count = conn.execute(
        "SELECT COUNT(*) FROM teams WHERE game=?", (game,)
    ).fetchone()[0]

    if count >= GAME_LIMITS[game]:
        conn.close()
        return jsonify(error="Maximum team limit reached."), 400

    duplicate = conn.execute(
        "SELECT id FROM teams WHERE game=? AND LOWER(team_name)=LOWER(?)",
        (game, team_name)
    ).fetchone()

    if duplicate:
        conn.close()
        return jsonify(error="This team is already registered."), 400

    conn.execute("""
        INSERT INTO teams(game, team_name, registered_name, igl_name)
        VALUES (?, ?, ?, ?)
    """, (game, team_name, registered_name, igl_name))
    conn.commit()
    conn.close()
    return jsonify(message="Team registered successfully!")


@app.route("/api/teams/<int:team_id>", methods=["PUT", "DELETE"])
def manage_team(team_id):
    conn = get_db()
    team = conn.execute(
        "SELECT * FROM teams WHERE id=?", (team_id,)
    ).fetchone()

    if not team:
        conn.close()
        return jsonify(error="Team not found."), 404

    if request.method == "DELETE":
        conn.execute("DELETE FROM scores WHERE team_id=?", (team_id,))
        conn.execute("DELETE FROM teams WHERE id=?", (team_id,))
        conn.commit()
        conn.close()
        return jsonify(message="Team and its scores deleted successfully.")

    data = request.get_json(silent=True) or {}
    team_name = str(data.get("team_name", "")).strip()
    registered_name = str(data.get("registered_name", "")).strip()
    igl_name = str(data.get("igl_name", "")).strip()

    if not team_name or not registered_name or not igl_name:
        conn.close()
        return jsonify(error="Please fill all team details."), 400

    duplicate = conn.execute("""
        SELECT id FROM teams
        WHERE game=? AND LOWER(team_name)=LOWER(?) AND id<>?
    """, (team["game"], team_name, team_id)).fetchone()

    if duplicate:
        conn.close()
        return jsonify(error="Another team already uses this team name."), 400

    conn.execute("""
        UPDATE teams
        SET team_name=?, registered_name=?, igl_name=?
        WHERE id=?
    """, (team_name, registered_name, igl_name, team_id))
    conn.commit()
    conn.close()
    return jsonify(message="Team details updated successfully.")


@app.route("/api/matches", methods=["POST"])
def add_match():
    data = request.get_json(silent=True) or {}
    game = valid_game(data.get("game"))
    map_name = str(data.get("map_name", "")).strip()

    try:
        match_no = int(data.get("match_no"))
    except (TypeError, ValueError):
        return jsonify(error="Invalid match number."), 400

    if not game or not 1 <= match_no <= 6:
        return jsonify(error="Select a match from 1 to 6."), 400
    if map_name not in GAME_MAPS[game]:
        return jsonify(error="Invalid map for selected game."), 400

    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO matches(game, match_no, map_name) VALUES (?, ?, ?)",
            (game, match_no, map_name)
        )
        conn.commit()
    except sqlite3.IntegrityError:
        conn.close()
        return jsonify(error="This match already exists."), 400

    conn.close()
    return jsonify(message="Match added successfully!")


@app.route("/api/matches/<game>/<int:match_no>", methods=["DELETE"])
def delete_match(game, match_no):
    game = valid_game(game)
    if not game or not 1 <= match_no <= 6:
        return jsonify(error="Invalid game or match."), 400

    conn = get_db()
    match = conn.execute(
        "SELECT id FROM matches WHERE game=? AND match_no=?",
        (game, match_no)
    ).fetchone()

    if not match:
        conn.close()
        return jsonify(error="Match not found."), 404

    conn.execute(
        "DELETE FROM scores WHERE game=? AND match_no=?",
        (game, match_no)
    )
    conn.execute(
        "DELETE FROM matches WHERE game=? AND match_no=?",
        (game, match_no)
    )
    conn.commit()
    conn.close()
    return jsonify(message="Match and its scores deleted successfully.")


@app.route("/api/scores", methods=["POST"])
def save_score():
    data = request.get_json(silent=True) or {}
    game = valid_game(data.get("game"))

    try:
        team_id = int(data.get("team_id"))
        match_no = int(data.get("match_no"))
        kills = int(data.get("kill_points"))
        position = int(data.get("position_points"))
    except (TypeError, ValueError):
        return jsonify(error="Enter valid whole-number score details."), 400

    if not game or not 1 <= match_no <= 6 or kills < 0 or position < 0:
        return jsonify(error="Scores must be non-negative whole numbers."), 400

    conn = get_db()
    team = conn.execute(
        "SELECT id FROM teams WHERE id=? AND game=?", (team_id, game)
    ).fetchone()
    match = conn.execute(
        "SELECT id FROM matches WHERE game=? AND match_no=?",
        (game, match_no)
    ).fetchone()

    if not team or not match:
        conn.close()
        return jsonify(error="Team or match not found."), 404

    existing = conn.execute("""
        SELECT id FROM scores
        WHERE team_id=? AND match_no=? AND game=?
    """, (team_id, match_no, game)).fetchone()

    if existing:
        conn.execute("""
            UPDATE scores SET kill_points=?, position_points=? WHERE id=?
        """, (kills, position, existing["id"]))
    else:
        conn.execute("""
            INSERT INTO scores(team_id, match_no, game, kill_points, position_points)
            VALUES (?, ?, ?, ?, ?)
        """, (team_id, match_no, game, kills, position))

    conn.commit()
    conn.close()
    return jsonify(message="Score saved successfully!")


@app.route("/api/reset/<game>", methods=["POST"])
def reset_tournament(game):
    game = valid_game(game)
    if not game:
        return jsonify(error="Invalid game."), 400

    conn = get_db()
    conn.execute("DELETE FROM scores WHERE game=?", (game,))
    conn.commit()
    conn.close()
    return jsonify(message=game + " scores have been reset. Teams and matches were kept.")


@app.route("/api/data/<game>")
def get_game_data(game):
    game = valid_game(game)
    if not game:
        return jsonify(error="Invalid game."), 400

    conn = get_db()
    teams = conn.execute(
        "SELECT * FROM teams WHERE game=? ORDER BY team_name", (game,)
    ).fetchall()
    matches = conn.execute(
        "SELECT * FROM matches WHERE game=? ORDER BY match_no", (game,)
    ).fetchall()
    scores = conn.execute(
        "SELECT * FROM scores WHERE game=? ORDER BY match_no, team_id", (game,)
    ).fetchall()
    conn.close()

    return jsonify(
        teams=[dict(row) for row in teams],
        matches=[dict(row) for row in matches],
        scores=[dict(row) for row in scores],
        team_limit=GAME_LIMITS[game],
        maps=GAME_MAPS[game]
    )


@app.route("/api/leaderboard/<game>")
def get_leaderboard(game):
    game = valid_game(game)
    if not game:
        return jsonify(error="Invalid game."), 400

    conn = get_db()
    rows = conn.execute("""
        SELECT t.id, t.team_name, t.registered_name, t.igl_name,
               COALESCE(SUM(s.kill_points), 0) AS kill_points,
               COALESCE(SUM(s.position_points), 0) AS position_points,
               COALESCE(SUM(s.kill_points + s.position_points), 0) AS total_points
        FROM teams t
        LEFT JOIN scores s ON t.id=s.team_id AND t.game=s.game
        WHERE t.game=?
        GROUP BY t.id
        ORDER BY total_points DESC, kill_points DESC, t.team_name COLLATE NOCASE
    """, (game,)).fetchall()
    conn.close()

    result = []
    for rank, row in enumerate(rows, start=1):
        item = dict(row)
        item["rank"] = rank
        result.append(item)
    return jsonify(result)


if __name__ == "__main__":
    init_db()
    app.run(debug=True)
