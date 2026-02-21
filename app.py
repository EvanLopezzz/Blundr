#app.py - Backend process for Blunder Bot and API calls
import os
import sys
import uuid
import subprocess
import threading

import chess
import chess.engine
from flask import Flask, jsonify, render_template, request
from dotenv import load_dotenv

from pgn_analyzer import analyze_pgn_files
from gemini_integration import generate_training_positions

# load .env
load_dotenv()

# load flask with key
app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", os.urandom(24))

# get stockfish info
STOCKFISH_PATH = os.getenv("STOCKFISH_PATH", "stockfish")
VALIDATE_DEPTH = 18
HINT_DEPTH = 18
ACCEPT_CP_LOSS = 30 # centipawns within best move that are still accepted

# Session storage  {session_id: state_dict}
_sessions: dict = {}
_sessions_lock = threading.Lock()

# get the session from id
def _get_session(session_id):
    with _sessions_lock:
        return _sessions.get(session_id)

# update the session
def _update_session(session_id, **kwargs):
    with _sessions_lock:
        if session_id in _sessions:
            _sessions[session_id].update(kwargs)

# opens the stockfish engine from path in .env
# triggers WinError due to CREATE_NO_WINDOW
def _open_stockfish():
    process_args = {}
    if sys.platform == "win32":
        process_args["creationflags"] = subprocess.CREATE_NO_WINDOW
    return chess.engine.SimpleEngine.popen_uci(STOCKFISH_PATH, **process_args)


# Runs analysis of the pgn games for given client
def _run_analysis(session_id, pgn_contents, player_name):

    # updates the analysis progress
    def progress(pct, msg):
        _update_session(session_id, progress=pct, message=msg)

    try:

        # analyze files (5%)
        progress(5, "Starting Stockfish analysis…")
        blunders = analyze_pgn_files(
            pgn_contents, STOCKFISH_PATH, player_name,
            progress_callback=progress,
        )

        # run gemini (70%)
        progress(70, f"Found {len(blunders)} blunder(s). Asking Gemini AI…")

        # get training positions
        positions = generate_training_positions(blunders)

        # finish, pass positions along to challenges
        _update_session(
            session_id,
            status="ready",
            progress=100,
            message=f"Done! Found {len(blunders)} blunder(s), generated {len(positions)} training positions.",
            blunders=blunders,
            training_positions=positions,
        )
    except Exception as exc:
        # problem, please, fix yourself
        _update_session(session_id, status="error", message=str(exc), progress=0)


# handle basic routing
@app.route("/")
def index():
    return render_template("index.html")

# handle uploads
@app.route("/api/upload", methods=["POST"])
def upload():

    # error handling (silly user, you gotta put some real files my G)
    if "files" not in request.files:
        return jsonify({"error": "No files included in request."}), 400

    # get files and player metadata
    files = request.files.getlist("files")
    player_name = request.form.get("player_name", "").strip()

    # read PGN contents
    pgn_contents = []
    for f in files:

        # check if pgn file (extra verification should be added)
        if f.filename.lower().endswith(".pgn"):
            try:
                pgn_contents.append(f.read().decode("utf-8", errors="ignore"))
            except Exception:
                pass

    # check that stuff can be analyzed
    if not pgn_contents:
        return jsonify({"error": "No valid .pgn files found."}), 400

    # generate session id
    session_id = str(uuid.uuid4())
    with _sessions_lock:
        _sessions[session_id] = {
            "status": "analyzing",
            "progress": 0,
            "message": "Queued…",
            "blunders": [],
            "training_positions": [],
            "hint_level": 0,
        }

    # handle user on a thread
    thread = threading.Thread(
        target=_run_analysis,
        args=(session_id, pgn_contents, player_name),
        daemon=True,
    )
    thread.start()

    # return session info
    return jsonify({"session_id": session_id})

# status info getting
@app.route("/api/status/<session_id>")
def status(session_id):
    state = _get_session(session_id)
    if not state:
        return jsonify({"error": "Unknown session."}), 404
    return jsonify({
        "status": state["status"],
        "progress": state["progress"],
        "message": state["message"],
        "blunder_count": len(state["blunders"]),
        "position_count": len(state["training_positions"]),
    })

# get the positions for the user
# error on bad session/not done analysis
@app.route("/api/positions/<session_id>")
def positions(session_id):

    # get the possible puzzle positions for the session
    state = _get_session(session_id)

    # error handling
    if not state:
        return jsonify({"error": "Unknown session."}), 404
    if state["status"] != "ready":
        return jsonify({"error": "Analysis not complete yet."}), 400

    # output state
    return jsonify({
        "positions": state["training_positions"],
        "blunder_count": len(state["blunders"]),
    })

# starts the session
@app.route("/api/start-game/<session_id>", methods=["POST"])
def start_game(session_id):

    # get session
    state = _get_session(session_id)

    # handle errors
    if not state:
        return jsonify({"error": "Unknown session."}), 404

    # get request data
    data = request.get_json(force=True)
    idx = data.get("position_idx", 0)
    elo = int(data.get("elo", 1500))

    # get training positions
    positions_list = state.get("training_positions", [])

    # handle error with bad position choice
    if idx >= len(positions_list) or idx < 0:
        return jsonify({"error": "Position index out of range."}), 400

    # get position
    pos = positions_list[idx]

    # validate FEN
    try:
        chess.Board(pos["fen"])
    except Exception:
        return jsonify({"error": f"Invalid FEN: {pos['fen']}"}), 400

    # update the session with info
    _update_session(session_id, current_elo=elo, hint_level=0)

    # return session info
    return jsonify({
        "fen": pos["fen"],
        "player_color": pos.get("player_color", "white"),
        "description": pos.get("description", ""),
        "theme": pos.get("theme", "Training"),
        "concept": pos.get("concept", ""),
    })

# validate move
@app.route("/api/validate-move/<session_id>", methods=["POST"])
def validate_move(session_id):

    # get session
    state = _get_session(session_id)

    # handle errors
    if not state:
        return jsonify({"error": "Unknown session."}), 404

    # get request info
    data = request.get_json(force=True)
    fen = data.get("fen") # pre-move position      
    move_uci = data.get("move") # move info

    try:

        # get info about board state and move
        board = chess.Board(fen)
        user_move = chess.Move.from_uci(move_uci)

        # handle bad moves
        if user_move not in board.legal_moves:
            return jsonify({"correct": False, "message": "Illegal move."})

        # get player color
        player_is_white = (board.turn == chess.WHITE)

        # analyze pre- and post-move scores
        with _open_stockfish() as engine:
            
            # get the pre-move score for white
            info_before = engine.analyse(board, chess.engine.Limit(depth=VALIDATE_DEPTH))
            pv = info_before.get("pv", [])
            best_move = pv[0] if pv else None
            score_before = info_before["score"].white().score(mate_score=10000)

            # get the post-move score for white
            board.push(user_move)
            info_after = engine.analyse(board, chess.engine.Limit(depth=VALIDATE_DEPTH - 2))
            score_after = info_after["score"].white().score(mate_score=10000)

            # keep board in same state
            board.pop()

        # check if the current move is the best move
        is_best = bool(best_move and user_move == best_move)

        # check if move in acceptable centipawn range (ACCEPT_CP_LOSS)
        if score_before is not None and score_after is not None:

            # find distance
            cp_loss = (score_before - score_after) if player_is_white else (score_after - score_before)

            # check distance
            is_acceptable = cp_loss <= ACCEPT_CP_LOSS

        # on error, just return if the move is the best possible
        else:
            is_acceptable = is_best

        # check if the move the user made is acceptable
        correct = is_best or is_acceptable

        # update session based on move acceptability
        if correct:
            _update_session(session_id, hint_level=0)

        # get message to give to user about their move
        if is_best:
            msg = "★ Best move!"
        elif is_acceptable:
            msg = "Good move!"
        else:
            msg = "Not quite — try again!"

        # output the move info
        return jsonify({
            "correct": correct,
            "is_best": is_best,
            "best_move": best_move.uci() if best_move else None,
            "message": msg,
        })

    except Exception as exc:
        # handle any errors
        return jsonify({"error": str(exc)}), 500

# get stock fish move based on session id
@app.route("/api/stockfish-move/<session_id>", methods=["POST"])
def stockfish_move(session_id):

    # get session id
    state = _get_session(session_id)

    # handle errors
    if not state:
        return jsonify({"error": "Unknown session."}), 404

    # get info about request
    data = request.get_json(force=True)
    fen = data.get("fen")
    elo = int(data.get("elo", state.get("current_elo", 1500)))

    try:

        # get board
        board = chess.Board(fen)

        # handle game over
        if board.is_game_over():
            return jsonify({"move": None, "game_over": True})

        # open engine and play move
        with _open_stockfish() as engine:
            try:
                # clamp ELO (1320 to 3190)
                clamped = max(1320, min(3190, elo))
                engine.configure({"UCI_LimitStrength": True, "UCI_Elo": clamped})
            except Exception:
                pass  # handle any exceptions with stockfish

            # have engine play move
            result = engine.play(board, chess.engine.Limit(time=1.0))
            move = result.move

        # return stockfish move
        return jsonify({"move": move.uci() if move else None, "game_over": False})

    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


# gets a hint for the session
@app.route("/api/hint/<session_id>", methods=["POST"])
def hint(session_id):

    # get session
    state = _get_session(session_id)

    # error handle
    if not state:
        return jsonify({"error": "Unknown session."}), 404

    # return get requests data
    data = request.get_json(force=True)
    fen = data.get("fen")
    hint_level = state.get("hint_level", 0)

    try:

        # get the board
        board = chess.Board(fen)

        # analyze board, get best move
        with _open_stockfish() as engine:
            result = engine.analyse(board, chess.engine.Limit(depth=HINT_DEPTH))
            pv = result.get("pv", [])
            best_move = pv[0] if pv else None

        # error on no best move
        if not best_move:
            return jsonify({"error": "No hint available."}), 400

        # get move data
        from_sq = chess.square_name(best_move.from_square)
        to_sq = chess.square_name(best_move.to_square)

        # update session hint level
        _update_session(session_id, hint_level=hint_level + 1)

        # return amount of info based on session hint level
        if hint_level == 0:
            return jsonify({
                "hint_type": "piece",
                "from_square": from_sq,
                "message": f"Move the piece on {from_sq.upper()}",
            })
        else:
            return jsonify({
                "hint_type": "move",
                "from_square": from_sq,
                "to_square": to_sq,
                "move": best_move.uci(),
                "message": f"{from_sq.upper()} → {to_sq.upper()}",
            })

    except Exception as exc:
        # error out if there is an issue
        return jsonify({"error": str(exc)}), 500

# get the legal moves for the piece
@app.route("/api/legal-moves", methods=["POST"])
def legal_moves():

    # get piece move data
    data = request.get_json(force=True)
    fen = data.get("fen")
    square = data.get("square")

    # get possible positions with the chess library
    try:
        board = chess.Board(fen)
        sq = chess.parse_square(square)
        to_squares = [
            chess.square_name(m.to_square)
            for m in board.legal_moves
            if m.from_square == sq
        ]
        return jsonify({"to_squares": to_squares})
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


# entry
if __name__ == "__main__":

    # fancy terminal formatting
    print("=" * 60)
    print("  Blunder Bot")
    print(f"  Stockfish: {STOCKFISH_PATH}")
    print(f"  Exists:    {os.path.isfile(STOCKFISH_PATH)}")

    # check stockfish works, been burned before
    try:
        with _open_stockfish() as _test_engine:
            _test_board = chess.Board()
            _test_engine.analyse(_test_board, chess.engine.Limit(depth=1))
        print("  Engine:    OK")
    except Exception as _e:
        print(f"  Engine:    FAILED — {_e}")
        print("  Fix STOCKFISH_PATH in .env and restart.")
        sys.exit(1)
    
    # some more pretty console magic
    print("  Open http://127.0.0.1:5000 in your browser")
    print("=" * 60)

    # run the app
    app.run(debug=True, port=5000, threaded=True, use_reloader=False)
