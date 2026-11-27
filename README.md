# 🎲 Traditional Ludo

The classic **Ludo** board for two players, online. Four tokens each, roll a **6**
to leave the yard, race around the track, capture rivals on unsafe squares, and
bring all four tokens home first. Both players just open the same link — no codes,
no accounts, no app.

<p align="center">
  <img src="docs/gameplay.png" width="42%" alt="Traditional Ludo board mid-game">
  <img src="docs/win.png" width="42%" alt="A finished game: all four tokens home">
</p>

<p align="center">
  <img src="docs/how-to-play.png" width="46%" alt="Waiting screen with the How to play panel">
  <img src="docs/board.png" width="46%" alt="A fresh Ludo board">
</p>

<p align="center">
  <a href="https://raisa.usayeed.com/games/traditional/"><b>▶ Live demo</b></a>
</p>

---

## What it is

- **Two players, one shared room.** Red moves first; the board appears on both
  screens as soon as the second player joins.
- **Server-authoritative rules.** The server rolls the die, validates every move,
  resolves captures and decides the winner, so the phones can never disagree.
- **Move highlights.** When more than one token can move, the legal tokens pulse —
  tap one to move it.
- **Captures & safe squares.** Land on an opponent on an unsafe square and it goes
  back to their yard. ★ squares and coloured start squares are safe.
- **Animated tokens.** Every step is replayed on the board, including captures.
- **Zero dependencies.** One HTML file and one Python file. Python 3.8+, stdlib only.

---

## How to play

### Setup
1. **Open the same URL on two devices.** Player 1 is **red** and moves first;
   Player 2 is **blue**.
2. Each player has **four tokens** in their yard. Tokens travel **56 steps**:
   51 around the shared track, then 5 into their coloured home column.

### On your turn
1. **Roll** — tap the die or the **Roll** button.
2. **Leave the yard with a 6.** Only a 6 brings a token out; place it on your
   coloured start square.
3. **Move.** If only one token can use the roll it moves automatically. If several
   can, the legal tokens glow — **tap one**.
4. **Capture.** If you land on an opponent's token on an **unsafe** square, that
   token returns to its yard. You cannot capture on a **★** or on a coloured start
   square.
5. **Extra roll.** You roll again after a **6**, after a **capture**, or when a
   token reaches **home**.
6. **Home column.** From step 51 a token enters its own coloured column. It needs
   an exact roll to reach the last square at step 56.

### Winning
The first player to bring **all four tokens home** wins.

**Testing alone?** Open the game in a normal window and in a private/incognito
window — you play both colours.

---

## Run it locally

```bash
python3 server.py
```

Open <http://localhost:8000>. To play across devices, open
`http://<your-computer-ip>:8000` on both phones (same Wi-Fi).

| Variable | Default | Meaning |
| --- | --- | --- |
| `HOST` | `0.0.0.0` | Interface to bind |
| `PORT` | `8000` | TCP port |

```bash
PORT=8080 python3 server.py
```

> On Windows use `set PORT=8080` (cmd) or `$env:PORT=8080` (PowerShell).

---

## Host it on a VPS

```bash
sudo mkdir -p /opt/traditional-ludo
sudo cp -r ./* /opt/traditional-ludo/
sudo cp deploy/traditional-ludo.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now traditional-ludo
```

The unit listens on `127.0.0.1:5003`. Add this inside an nginx `server` block:

```nginx
location / {
    proxy_pass http://127.0.0.1:5003;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
}
```

Reload nginx: `sudo nginx -t && sudo systemctl reload nginx`.

### Docker

```bash
docker build -t traditional-ludo .
docker run -d -p 8000:8000 --name traditional-ludo traditional-ludo
```

---

## How it works

```
Browser (Red)  ─┐
                ├─ HTTP polling every 750 ms ─►  server.py  ─►  one in-memory room
Browser (Blue) ─┘                                  │
                                                   ├─ owns the die
                                                   ├─ validates moves and captures
                                                   └─ tracks home column + winner
```

- Positions are stored as `-1` (yard) → `0…50` (shared track) → `51…55`
  (home column) → `56` (home).
- The server exposes `movable` token indexes whenever a move is pending; the client
  only lets you tap those.
- Safe indexes: `3, 8, 16, 21, 29, 34, 42, 47`; red starts at `8`, blue at `34`.
- A capture, a 6, or a token reaching home grants another roll.

---

## Project structure

```
.
├── index.html                    # SVG board, tokens, die, animations, log
├── server.py                     # stdlib server + authoritative Ludo rules
├── Dockerfile
├── deploy/
│   ├── traditional-ludo.service  # systemd unit for a VPS
│   └── nginx.conf                # reverse-proxy snippet
└── docs/                         # screenshots used by this README
```

### API

| Method | Path | Body / query | Purpose |
| --- | --- | --- | --- |
| `GET` | `/game-api/health` | — | health check |
| `GET` | `/game-api/ludo/state` | `?token=` | full board state |
| `POST` | `/game-api/ludo/join` | `{token?, name?}` | join / reconnect |
| `POST` | `/game-api/ludo/roll` | `{room, token}` | roll the die |
| `POST` | `/game-api/ludo/move` | `{room, token, piece}` | move token `0–3` |
| `POST` | `/game-api/ludo/reset` | `{room, token}` | start a new game |
| `POST` | `/game-api/ludo/leave` | `{room, token}` | free your seat |

---

## Customising

| Where | What | Default |
| --- | --- | --- |
| `server.py` | `LUDO_START` | red `8`, blue `34` |
| `server.py` | `LUDO_SAFE` | `{3,8,16,21,29,34,42,47}` |
| `index.html` | `SAFE`, `PL`, `COL` | must match the server |
| `index.html` | `--red`, `--blue` | `#d6402f`, `#2a6fd1` |

The board path (`L` in `index.html`) is a ring of 52 squares; `PL[i].s` is the
entry index for each colour. Keep the client's `SAFE` list in sync with the
server's.

---

## Limits (by design)

- One shared match per server.
- Rooms are in memory: restarting the service ends the current game.
- If a player closes the tab, their seat is freed after two minutes of inactivity.
- No chat, spectators, or AI opponent (it is strictly two humans).

---

## License

MIT — see [LICENSE](LICENSE).
