from flask import Flask, render_template, request
from flask_socketio import SocketIO, emit, join_room, leave_room
import random
import time

app = Flask(__name__)
app.config["SECRET_KEY"] = str(random.randint(10**9, 10**10))
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")

GRID = 15
rooms = {}  # room_id -> {...}


def new_board():
    return [[0] * GRID for _ in range(GRID)]


def check_win(board, r, c, p):
    for dr, dc in [(0, 1), (1, 0), (1, 1), (1, -1)]:
        cnt = 1
        for s in (1, -1):
            nr, nc = r + dr * s, c + dc * s
            while 0 <= nr < GRID and 0 <= nc < GRID and board[nr][nc] == p:
                cnt += 1
                nr += dr * s
                nc += dc * s
        if cnt >= 5:
            return True
    return False


def is_full(board):
    return all(board[i][j] for i in range(GRID) for j in range(GRID))


@app.route("/")
def index():
    return render_template("index.html")


@socketio.on("create_room")
def on_create():
    rid = str(random.randint(10000, 99999))
    while rid in rooms:
        rid = str(random.randint(10000, 99999))
    sid = request.sid
    rooms[rid] = {
        "board": new_board(),
        "players": [sid],
        "names": {sid: ""},
        "turn": 1,
        "over": False,
        "created": time.time(),
    }
    join_room(rid)
    emit("room_created", {"room_id": rid, "player": 1})
    emit("waiting", room=rid)


@socketio.on("set_name")
def on_set_name(data):
    rid = data.get("room_id", "")
    name = data.get("name", "")[:12]
    if rid in rooms:
        rooms[rid]["names"][request.sid] = name


@socketio.on("join_room")
def on_join(data):
    rid = data.get("room_id", "")
    sid = request.sid

    if rid not in rooms:
        emit("error_msg", {"msg": "房间不存在"})
        return
    room = rooms[rid]
    if len(room["players"]) >= 2:
        emit("error_msg", {"msg": "房间已满"})
        return
    if room["over"]:
        emit("error_msg", {"msg": "游戏已结束"})
        return

    room["players"].append(sid)
    room["names"][sid] = ""
    join_room(rid)

    p1_name = room["names"].get(room["players"][0], "黑方")
    p2_name = room["names"].get(sid, "白方")

    emit("room_joined", {"room_id": rid, "player": 2})
    emit("game_start", {"your_player": 1, "opponent": p2_name}, room=room["players"][0])
    emit("game_start", {"your_player": 2, "opponent": p1_name}, room=sid)


@socketio.on("move")
def on_move(data):
    rid = data.get("room_id", "")
    row = data.get("row", -1)
    col = data.get("col", -1)
    sid = request.sid

    if rid not in rooms:
        return
    room = rooms[rid]

    if room["over"] or not (0 <= row < GRID and 0 <= col < GRID):
        return
    if room["board"][row][col] != 0:
        return

    idx = -1
    for i, pid in enumerate(room["players"]):
        if pid == sid:
            idx = i + 1
            break
    if idx == -1 or idx != room["turn"]:
        return

    room["board"][row][col] = idx
    win = check_win(room["board"], row, col, idx)
    full = is_full(room["board"])

    result = None
    if win:
        room["over"] = True
        result = {"winner": idx}
    elif full:
        room["over"] = True
        result = {"winner": 0}

    next_turn = 3 - idx if not room["over"] else 0
    room["turn"] = next_turn

    for pid in room["players"]:
        emit(
            "opponent_move",
            {
                "row": row,
                "col": col,
                "player": idx,
                "next_turn": next_turn,
                "result": result,
            },
            room=pid,
        )


@socketio.on("restart")
def on_restart(data):
    rid = data.get("room_id", "")
    if rid not in rooms:
        return
    room = rooms[rid]
    if len(room["players"]) < 2:
        return
    room["board"] = new_board()
    room["turn"] = 1
    room["over"] = False
    emit("game_restarted", room=rid)


@socketio.on("leave")
def on_leave(data):
    rid = data.get("room_id", "")
    sid = request.sid
    if rid in rooms:
        room = rooms[rid]
        if sid in room["players"]:
            room["players"].remove(sid)
            room["over"] = True
            emit("opponent_left", room=rid)
            leave_room(rid)
        if not room["players"]:
            del rooms[rid]


@socketio.on("disconnect")
def on_disconnect():
    sid = request.sid
    for rid, room in list(rooms.items()):
        if sid in room["players"]:
            room["players"].remove(sid)
            room["over"] = True
            emit("opponent_left", room=rid)
            if not room["players"]:
                del rooms[rid]


if __name__ == "__main__":
    port = int(__import__("os").environ.get("PORT", 5000))
    socketio.run(app, host="0.0.0.0", port=port, allow_unsafe_werkzeug=True)
