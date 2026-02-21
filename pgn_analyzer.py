# pgn_analyzer.py - analyze PGN files with Stockfish to find blunders
import sys
import subprocess
import chess
import chess.pgn
import chess.engine
import io

BLUNDER_THRESHOLD = 150  # centipawn loss required to count as a blunder
ANALYSIS_DEPTH = 14

# Takes in a list of pgn files and return 20 worst blunders
def analyze_pgn_files(pgn_contents, stockfish_path, player_name="", progress_callback=None):

    # store blunders
    all_blunders = []

    # count total games for progress
    total_games = 0
    for content in pgn_contents:
        pgn_io = io.StringIO(content)
        while chess.pgn.read_game(pgn_io) is not None:
            total_games += 1

    # count of analyzed files
    analyzed = 0
    for content in pgn_contents:
        pgn_io = io.StringIO(content)
        while True:

            # read games until none left
            game = chess.pgn.read_game(pgn_io)
            if game is None:
                break

            # increase analyzed
            analyzed += 1

            # inform progress (if it can be reported)
            if progress_callback:
                pct = 10 + int(55 * analyzed / max(total_games, 1))
                progress_callback(pct, f"Analyzing game {analyzed}/{total_games}...")

            # find player color
            player_color = _determine_player_color(game, player_name)

            # analyze game and add it to the blunders
            try:
                blunders = _analyze_game(game, stockfish_path, player_color)
                all_blunders.extend(blunders)
            except Exception:
                pass  # skip games that fail

    # return worst blunders first
    all_blunders.sort(key=lambda x: x["centipawn_loss"], reverse=True)
    return all_blunders[:20]

# determines the player color based on the game
def _determine_player_color(game, player_name):

    # default to white
    if not player_name:
        return chess.WHITE
    
    # check if the player is black
    black = game.headers.get("Black", "").lower()
    if player_name.lower() in black:
        return chess.BLACK
    
    # assumed to be white if not black
    return chess.WHITE

# opens the stockfish engine from path in .env
# triggers WinError due to CREATE_NO_WINDOW
def _open_stockfish(stockfish_path):
    popen_args = {}
    if sys.platform == "win32":
        popen_args["creationflags"] = subprocess.CREATE_NO_WINDOW
    return chess.engine.SimpleEngine.popen_uci(stockfish_path, **popen_args)

# analyzes a game for all of its blunders
def _analyze_game(game, stockfish_path, player_color):

    # store blunders
    blunders = []

    # open stockfish
    with _open_stockfish(stockfish_path) as engine:

        # get the board state
        board = game.board()

        # iterate over moves
        for move in game.mainline_moves():

            # skip non-player moves
            if board.turn != player_color:
                board.push(move)
                continue

            # get pre-move state
            fen_before = board.fen()

            # eval before player move
            info_before = engine.analyse(board, chess.engine.Limit(depth=ANALYSIS_DEPTH))
            score_before = info_before["score"].white()
            best_move = info_before["pv"][0] if info_before.get("pv") else None

            # do player move
            board.push(move)

            # eval after move
            info_after = engine.analyse(board, chess.engine.Limit(depth=ANALYSIS_DEPTH))
            score_after = info_after["score"].white()

            # compute loss
            cp_loss = _centipawn_loss(score_before, score_after, player_color)

            # check if the loss counts as a blunder
            if cp_loss > BLUNDER_THRESHOLD:

                # add to blunders
                blunders.append({
                    "fen_before": fen_before,
                    "move_played": move.uci(),
                    "best_move": best_move.uci() if best_move else None,
                    "centipawn_loss": int(cp_loss),
                    "player_color": "white" if player_color == chess.WHITE else "black",
                    "score_before": _format_score(score_before),
                    "score_after": _format_score(score_after),
                })

    # output list of blunders
    return blunders

# get the centipawn loss
def _centipawn_loss(score_before, score_after, player_color):
    try:

        # check scores exist and store in locals
        b = score_before.score(mate_score=10000)
        a = score_after.score(mate_score=10000)
        if b is None or a is None:
            return 0
        
        # output loss based on color
        if player_color == chess.WHITE:
            return max(0, b - a)
        else:
            return max(0, a - b)

    except Exception:
        return 0

# formats the score
def _format_score(score):
    try:
        if score.is_mate():
            return f"M{score.mate()}"
        cp = score.score()
        return f"{cp / 100:.2f}" if cp is not None else "0.00"
    except Exception:
        return "0.00"
