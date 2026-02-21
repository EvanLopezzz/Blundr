# Blundr

Want to improve your chess game? Need relevant positions to practice on? Look no further than Blundr. Download your games off of Chess.com or other chess sites and let Blundr create board positions for you. Play out entire games based on your biggest mistakes and get guidance from stockfish as you work through full-length games generated according to your needs.

## Usage

Currently, Blundr is not yet deployed to a web server, so you will need to launch your own instance locally.<br>
Create a .env file using the following variables and place it in the same directory as app.py:
```
# Path to your Stockfish binary
# Download from: https://stockfishchess.org/download/
# Windows example: C:/stockfish/stockfish-windows-x86-64.exe
STOCKFISH_PATH=path_to_stockfish_executable

# Gemini API Key
# Get from: https://aistudio.google.com/app/apikey
GEMINI_API_KEY=your_gemini_api_key

# Flask secret key (change this to a random string)
SECRET_KEY=your_flask_secret_key
```

Download requirements for the project using: `pip install -r requirements.txt`. Then, run app.py and visit `localhost:5000`.