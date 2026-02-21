# gemini_integration.py - use Gemini to create chess training positions
import google.generativeai as genai
import os
import json
import re

# generates training positions from Gemini based on the blunders made by the user
def generate_training_positions(blunders):

    # get Gemini key
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise ValueError(
            "GEMINI_API_KEY is not set. Please add it to your .env file."
        )

    # setup Gemini
    genai.configure(api_key=api_key)
    model = genai.GenerativeModel("gemini-2.5-flash")

    # generate prompt
    prompt = _build_prompt(blunders)

    # output the response (formatted) from Gemini
    response = model.generate_content(prompt)
    return _parse_response(response.text)


# return the prompt to send off to Gemini
def _build_prompt(blunders):
    blunder_text = _format_blunders(blunders)
    return f"""You are an expert chess coach. I've analyzed my games and found these blunders:

{blunder_text}

Based on these blunder patterns, create exactly 5 chess training positions that target my specific weaknesses. Each position should present a clear tactical or strategic challenge directly related to the mistake patterns above.

Return ONLY a valid JSON array — no markdown fences, no explanations. Use this exact structure:
[
  {{
    "fen": "VALID_FEN_STRING",
    "description": "One or two sentences describing what to look for",
    "player_color": "white",
    "theme": "Short theme name (e.g. Fork, Pin, Back-rank)",
    "concept": "The specific skill this position trains"
  }}
]

Rules:
- All FEN strings must be legal chess positions
- player_color must match the side to move in the FEN
- Each position must have a clear best move tied to my blunder patterns
- Vary difficulty slightly across the 5 positions
- Only return the JSON array"""

# formats the blunders into text that Gemini can read
def _format_blunders(blunders):

    # handle case with no blunders
    if not blunders:
        return "No specific blunders — generate general tactical training positions."
    
    # list out key blunders
    lines = ["Most significant blunders:\n"]

    for i, b in enumerate(blunders[:8], 1):

        # output board info
        lines.append(f"{i}. FEN: {b['fen_before']}")

        # output move info
        lines.append(
            f"   Played: {b['move_played']}  |  Best: {b['best_move']}  |  "
            f"Loss: {b['centipawn_loss']} cp  |  As: {b['player_color']}"
        )
        lines.append("")
    
    # output
    return "\n".join(lines)

# parse the response
def _parse_response(text):

    # strip markdown
    text = re.sub(r"```json\s*", "", text)
    text = re.sub(r"```\s*", "", text)
    text = text.strip()

    # find json
    match = re.search(r"\[[\s\S]*\]", text)

    # read json if Gemini created json
    if match:
        try:

            # load data from Gemini
            positions = json.loads(match.group(0))
            validated = []

            # read all positions
            for p in positions:

                # check if expected data types are present
                if isinstance(p, dict) and "fen" in p:

                    # find info, set defaults if Gemini messes up
                    p.setdefault("description", "Find the best move.")
                    p.setdefault("player_color", "white")
                    p.setdefault("theme", "Tactics")
                    p.setdefault("concept", "Finding the best move")

                    # add info the validated list
                    validated.append(p)
            
            # if there are validated positions, return them
            if validated:
                return validated
        except json.JSONDecodeError:
            pass

    # on error, return the fallback positions
    return _fallback_positions()

# return a list of the fallback positions in case of Gemini error
def _fallback_positions():
    return [
        {
            "fen": "r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4",
            "description": "A sharp Italian Game position. Look for how to punish Black's setup.",
            "player_color": "white",
            "theme": "Opening Tactics",
            "concept": "Piece activity and center control",
        },
        {
            "fen": "r2q1rk1/ppp2ppp/2n1bn2/3pp3/2B1P3/2NP1N2/PPP2PPP/R1BQ1RK1 w - - 0 8",
            "description": "Find the tactical opportunity hidden in this middlegame.",
            "player_color": "white",
            "theme": "Middlegame Tactics",
            "concept": "Identifying tactical shots",
        },
        {
            "fen": "6k1/5ppp/8/8/8/8/5PPP/4R1K1 w - - 0 1",
            "description": "Convert this endgame advantage. Activate your rook.",
            "player_color": "white",
            "theme": "Rook Endgame",
            "concept": "Rook activity in endgames",
        },
        {
            "fen": "r1bq1rk1/ppp2ppp/2n2n2/3p4/3P4/2N2N2/PPP1BPPP/R1BQ1RK1 b - - 0 8",
            "description": "Black to move. Find the energetic pawn break.",
            "player_color": "black",
            "theme": "Pawn Break",
            "concept": "Dynamic pawn play",
        },
        {
            "fen": "2r3k1/5ppp/8/3R4/8/8/5PPP/6K1 w - - 0 1",
            "description": "White to move. Cut off the king and win the endgame.",
            "player_color": "white",
            "theme": "Rook vs Rook",
            "concept": "King cutoff technique",
        },
    ]
