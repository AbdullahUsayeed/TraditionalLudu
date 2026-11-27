#!/usr/bin/env python3
"""Traditional Ludo - a tiny authoritative game server.

Python 3.8+, standard library only. The server owns the dice, the captures and
the home column, so two phones can never drift apart. It also serves the game.

Run:
    python3 server.py
    # open http://localhost:8000 on two devices (or two browser tabs)

Environment:
    HOST   interface to bind   (default 0.0.0.0)
    PORT   TCP port            (default 8000)
"""
from __future__ import annotations

import json
import os
import random
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "8000"))
ROOT = os.path.dirname(os.path.abspath(__file__))

ONLINE_WINDOW = 15      # seconds before a player is shown as offline
IDLE_TAKEOVER = 120     # seconds before an idle seat can be replaced
LUDO = "LUDO"
LUDO_START = [8, 34]    # board index each colour enters the track on
LUDO_SAFE = {3, 8, 16, 21, 29, 34, 42, 47}

ROOMS = {}
LOCK = threading.RLock()

MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
    ".webp": "image/webp",
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
}


def now():
    return time.time()


def cleanup():
    stale = [code for code, room in ROOMS.items() if now() - room["updated"] > 12 * 3600]
    for code in stale:
        ROOMS.pop(code, None)


def clean_name(name, fallback):
    name = " ".join(str(name or "").split())[:20]
    return name or fallback


def seat_of(room, token):
    if not token:
        return -1
    token = str(token)
    for i, player in enumerate(room["players"]):
        if player and secrets.compare_digest(player["token"], token):
            return i
    return -1


def movable(room, p, d):
    """Token indexes that can move with roll `d` for player `p`."""
    out = []
    for i in range(4):
        k = room["pos"][p][i]
        if k < 0:
            if d == 6:
                out.append(i)
        elif k + d <= 56:
            out.append(i)
    return out


def new_room(name):
    cleanup()
    token = secrets.token_urlsafe(24)
    room = {
        "code": LUDO,
        "created": now(),
        "updated": now(),
        "version": 1,
        "pos": [[-1, -1, -1, -1], [-1, -1, -1, -1]],
        "turn": 0,
        "phase": "roll",
        "rolled": 0,
        "winner": None,
        "last_move": None,
        "log": ["New game. Red starts. Roll a 6 to leave the yard."],
        "players": [
            {"name": clean_name(name, "Player 1"), "token": token, "last_seen": now()},
            None,
        ],
    }
    ROOMS[LUDO] = room
    return room, token, 0


def public(room, token=None):
    me = seat_of(room, token)
    if me >= 0:
        room["players"][me]["last_seen"] = now()
    players = []
    for player in room["players"]:
        if not player:
            players.append(None)
        else:
            players.append({
                "name": player["name"],
                "connected": now() - player["last_seen"] < ONLINE_WINDOW,
            })
    opts = movable(room, room["turn"], room["rolled"]) if room["phase"] == "move" else []
    return {
        "game": "ludo",
        "room": room["code"],
        "players": players,
        "both": all(p is not None for p in room["players"]),
        "you": me,
        "pos": [list(x) for x in room["pos"]],
        "turn": room["turn"],
        "phase": room["phase"],
        "rolled": room["rolled"],
        "winner": room["winner"],
        "last_move": room["last_move"],
        "movable": opts,
        "log": room["log"][-8:],
        "version": room["version"],
        "server_time": int(now()),
    }


def reset(room, note="New game. Red starts. Roll a 6 to leave the yard."):
    room["pos"] = [[-1, -1, -1, -1], [-1, -1, -1, -1]]
    room["turn"] = 0
    room["phase"] = "roll"
    room["rolled"] = 0
    room["winner"] = None
    room["last_move"] = None
    room["log"] = [note]
    room["version"] += 1
    room["updated"] = now()


def apply_move(room, p, i):
    if room["phase"] != "move":
        return "No move is pending."
    if p != room["turn"]:
        return "It is not your turn."
    if not (0 <= i < 4):
        return "Invalid token."

    d = room["rolled"]
    old = room["pos"][p][i]
    if old < 0:
        if d != 6:
            return "Roll a 6 to bring this token out."
        new, path = 0, [0]
    else:
        if old + d > 56:
            return "That token cannot move with this roll."
        new, path = old + d, list(range(old + 1, old + d + 1))

    name = room["players"][p]["name"]
    other = room["players"][1 - p]["name"] if room["players"][1 - p] else "the other player"
    room["pos"][p][i] = new

    captured = []
    if 0 <= new <= 50:
        idx = (LUDO_START[p] + new) % 52
        if idx not in LUDO_SAFE:
            q = 1 - p
            for j in range(4):
                k = room["pos"][q][j]
                if 0 <= k <= 50 and (LUDO_START[q] + k) % 52 == idx:
                    room["pos"][q][j] = -1
                    captured.append([q, j])

    extra = (d == 6) or bool(captured) or (new == 56)

    if all(k == 56 for k in room["pos"][p]):
        room["winner"] = p
        room["phase"] = "done"
    else:
        room["phase"] = "roll"
        room["turn"] = p if extra else 1 - p

    room["last_move"] = {
        "player": p, "piece": i, "from": old, "path": path, "to": new,
        "captured": captured, "extra": extra, "home": new == 56,
    }

    bits = [f"{name} rolled {d}."]
    if old < 0:
        bits.append("Brought a token out.")
    if captured:
        bits.append(f"Captured {len(captured)} {other} token{'s' if len(captured) > 1 else ''}!")
    if new == 56:
        bits.append("Token home!")
    if room["winner"] is not None:
        bits.append(f"{name} wins!")
    elif extra:
        bits.append("Rolls again.")
    else:
        bits.append(f"{other}'s turn.")

    room["log"].append(" ".join(bits))
    room["log"] = room["log"][-30:]
    room["version"] += 1
    room["updated"] = now()
    return None


def roll(room, me):
    if room["winner"] is not None:
        return "The game is over. Start a new game."
    if not all(room["players"]):
        return "Waiting for the second player."
    if room["phase"] != "roll":
        return "Finish your move first."
    if me != room["turn"]:
        return "It is not your turn."

    name = room["players"][me]["name"]
    d = random.randint(1, 6)
    room["rolled"] = d
    opts = movable(room, me, d)

    if not opts:
        room["log"].append(f"{name} rolled {d}. No move possible, turn passes.")
        room["log"] = room["log"][-30:]
        room["turn"] = 1 - me
        room["phase"] = "roll"
        room["last_move"] = None
        room["version"] += 1
        room["updated"] = now()
        return None

    if len(opts) == 1:
        room["phase"] = "move"
        return apply_move(room, me, opts[0])

    room["phase"] = "move"
    room["last_move"] = None
    room["log"].append(f"{name} rolled {d}. Choose a token.")
    room["log"] = room["log"][-30:]
    room["version"] += 1
    room["updated"] = now()
    return None


def join(token, name):
    cleanup()
    room = ROOMS.get(LUDO)
    if not room:
        return new_room(name) + (None,)

    me = seat_of(room, token)
    if me >= 0:
        if name:
            room["players"][me]["name"] = clean_name(name, room["players"][me]["name"])
        room["players"][me]["last_seen"] = now()
        room["updated"] = now()
        room["version"] += 1
        room["log"].append(f"{room['players'][me]['name']} reconnected.")
        return room, room["players"][me]["token"], me, None

    for i in (0, 1):
        if room["players"][i] is None:
            tok = secrets.token_urlsafe(24)
            room["players"][i] = {
                "name": clean_name(name, f"Player {i + 1}"),
                "token": tok,
                "last_seen": now(),
            }
            reset(room)
            room["log"].append(f"Player {i + 1} joined.")
            room["version"] += 1
            room["updated"] = now()
            return room, tok, i, None

    for i, player in enumerate(room["players"]):
        if player and now() - player["last_seen"] > IDLE_TAKEOVER:
            tok = secrets.token_urlsafe(24)
            room["players"][i] = {
                "name": clean_name(name, f"Player {i + 1}"),
                "token": tok,
                "last_seen": now(),
            }
            reset(room, "An idle phone was replaced. New game. Red starts.")
            room["log"].append(f"Player {i + 1} joined.")
            room["version"] += 1
            room["updated"] = now()
            return room, tok, i, None

    return None, None, None, ("Both seats are taken. If the other phone is closed, "
                              "wait two minutes and tap Try again.")


def leave(room, me):
    name = room["players"][me]["name"]
    room["players"][me] = None
    room["version"] += 1
    room["updated"] = now()
    room["log"].append(f"{name} left. Waiting for a player.")
    if all(player is None for player in room["players"]):
        ROOMS.pop(room["code"], None)


class Handler(BaseHTTPRequestHandler):
    server_version = "TraditionalLudo/1.0"

    def log_message(self, fmt, *args):
        pass

    def _json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store, max-age=0")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except BrokenPipeError:
            pass

    def _body(self):
        try:
            n = int(self.headers.get("Content-Length", 0) or 0)
        except ValueError:
            n = 0
        if n <= 0 or n > 10000:
            return {}
        try:
            data = json.loads(self.rfile.read(n).decode("utf-8", "ignore"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _static(self, path):
        path = unquote(path)
        if path in ("", "/"):
            path = "/index.html"
        target = os.path.realpath(os.path.join(ROOT, path.lstrip("/")))
        if not (target == ROOT or target.startswith(ROOT + os.sep)):
            return self._json(404, {"error": "Not found."})
        if not os.path.isfile(target):
            target = os.path.join(ROOT, "index.html")
            if not os.path.isfile(target):
                return self._json(404, {"error": "Not found."})
        ext = os.path.splitext(target)[1].lower()
        try:
            with open(target, "rb") as fh:
                body = fh.read()
        except OSError:
            return self._json(404, {"error": "Not found."})
        self.send_response(200)
        self.send_header("Content-Type", MIME.get(ext, "application/octet-stream"))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except BrokenPipeError:
            pass

    def do_GET(self):
        u = urlparse(self.path)
        if not u.path.startswith("/game-api"):
            return self._static(u.path)

        q = parse_qs(u.query)
        rest = u.path[len("/game-api"):]
        if rest == "/health":
            return self._json(200, {"ok": True, "rooms": len(ROOMS), "time": int(now())})
        if rest == "/ludo/state":
            token = (q.get("token") or [""])[0]
            with LOCK:
                room = ROOMS.get(LUDO)
                if not room:
                    return self._json(404, {"error": "Room not found."})
                return self._json(200, {"state": public(room, token)})
        return self._json(404, {"error": "Not found."})

    def do_POST(self):
        u = urlparse(self.path)
        if not u.path.startswith("/game-api"):
            return self._json(404, {"error": "Not found."})
        rest = u.path[len("/game-api"):]
        data = self._body()

        with LOCK:
            if rest == "/ludo/join":
                room, token, me, err = join(data.get("token"), data.get("name"))
                if err:
                    status = 409 if ("full" in err.lower() or "taken" in err.lower()) else 404
                    return self._json(status, {"error": err})
                return self._json(200, {
                    "room": room["code"], "token": token, "player": me,
                    "state": public(room, token),
                })

            if rest in ("/ludo/roll", "/ludo/move", "/ludo/reset", "/ludo/leave"):
                room = ROOMS.get(LUDO)
                if not room:
                    return self._json(404, {"error": "Room not found."})
                me = seat_of(room, data.get("token"))
                if me < 0:
                    return self._json(403, {"error": "You are not in this room."})

                if rest == "/ludo/leave":
                    leave(room, me)
                    return self._json(200, {"ok": True})
                if rest == "/ludo/reset":
                    reset(room)
                    return self._json(200, {"state": public(room, data.get("token"))})

                if rest == "/ludo/roll":
                    err = roll(room, me)
                else:
                    try:
                        piece = int(data.get("piece", -1))
                    except (TypeError, ValueError):
                        return self._json(400, {"error": "Invalid token."})
                    err = apply_move(room, me, piece)

                if err:
                    return self._json(409, {"error": err})
                return self._json(200, {"state": public(room, data.get("token"))})
        return self._json(404, {"error": "Not found."})


def main():
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    server.daemon_threads = True
    shown = "localhost" if HOST in ("0.0.0.0", "127.0.0.1") else HOST
    print(f"Traditional Ludo listening on http://{shown}:{PORT}", flush=True)
    print("Open that URL on two devices, or in two browser tabs.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
