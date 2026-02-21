//Front end for Blundr 

'use strict';  // strict behavior

// initial State 
let sessionId    = null;
let board        = null; 
let game         = null; // chess instance
let playerColor  = 'w';  // white or black
let currentElo   = 1500; // stockfish ELO
let currentPosIdx = 0;
let positions    = [];
let isThinking   = false;
let hintLevel    = 0;
let completedSet = new Set();
let selectedFiles = [];
let prevFen      = null;   // FEN before player's last move
let pendingPromo = null;   // promotion choice for player 
let highlights   = [];     
let moveCount    = 0;

// api endpoints
const API = {
  upload:       '/api/upload',
  status:       id => `/api/status/${id}`,
  positions:    id => `/api/positions/${id}`,
  startGame:    id => `/api/start-game/${id}`,
  validate:     id => `/api/validate-move/${id}`,
  sfMove:       id => `/api/stockfish-move/${id}`,
  hint:         id => `/api/hint/${id}`,
  legalMoves:   '/api/legal-moves',
};

/**
 * Formats body of request and awaits for server response.
 * 
 * @param url - the url to send the request to
 * @param body - the body to send
 */
async function api(url, body) {
  const opts = body
    ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
    : { method: 'GET' };
  const r = await fetch(url, opts);
  return r.json();
}

/**
 * Toggles the screen to show based on the passed id.
 * 
 * @param id the id of the screen to show
 */
function showScreen(id) {

  // hides inactive screens and shows active
  document.querySelectorAll('.screen').forEach(s => {
    s.classList.toggle('hidden', s.id !== id);
  });
  
  // resize board when entering game
  if (id === 'screen-game' && board) {
    setTimeout(() => board.resize(), 50);
  }
}

// constructor
  document.addEventListener('DOMContentLoaded', () => {
  setupDropzone();
  setupButtons();
  setupEloSlider();
  showScreen('screen-upload');
});

// file dropzone 
function setupDropzone() {
  const dz    = document.getElementById('dropzone');
  const input = document.getElementById('file-input');

  dz.addEventListener('click', () => input.click());

  dz.addEventListener('dragover', e => { e.preventDefault(); dz.classList.add('dragover'); });
  dz.addEventListener('dragleave',  () => dz.classList.remove('dragover'));
  dz.addEventListener('drop', e => {
    e.preventDefault();
    dz.classList.remove('dragover');
    handleFiles([...e.dataTransfer.files]);
  });

  input.addEventListener('change', () => handleFiles([...input.files]));
}

function handleFiles(files) {
  const pgns = files.filter(f => f.name.toLowerCase().endsWith('.pgn'));
  if (!pgns.length) { alert('Please choose .pgn files.'); return; }
  selectedFiles = pgns;

  const list = document.getElementById('file-list');
  list.innerHTML = pgns.map(f => `<div class="file-item">${f.name}</div>`).join('');
  list.classList.remove('hidden');
  document.getElementById('analyze-btn').disabled = false;
}

// ---------------------------------------------------------------------------
// Buttons
// ---------------------------------------------------------------------------
function setupButtons() {
  document.getElementById('analyze-btn').addEventListener('click', startAnalysis);

  document.getElementById('more-pgn-btn').addEventListener('click', resetToUpload);

  document.getElementById('back-btn').addEventListener('click', () => {
    if (board) { board.destroy(); board = null; }
    renderPositionsList();
    showScreen('screen-positions');
  });

  document.getElementById('hint-btn').addEventListener('click', requestHint);

  // Completion modal
  document.getElementById('retry-btn').addEventListener('click', () => {
    hideModal('completion-modal');
    startPosition(currentPosIdx);
  });
  document.getElementById('all-btn').addEventListener('click', () => {
    hideModal('completion-modal');
    renderPositionsList();
    showScreen('screen-positions');
  });
  // next-btn handler set dynamically in showCompletion()
}

function setupEloSlider() {
  const sl = document.getElementById('elo-slider');
  const dsp = document.getElementById('elo-display');
  sl.addEventListener('input', () => {
    currentElo = +sl.value;
    dsp.textContent = currentElo;
  });
}

function resetToUpload() {
  selectedFiles = [];
  document.getElementById('file-input').value = '';
  document.getElementById('file-list').innerHTML = '';
  document.getElementById('file-list').classList.add('hidden');
  document.getElementById('analyze-btn').disabled = true;
  showScreen('screen-upload');
}

// ---------------------------------------------------------------------------
// Analysis
// ---------------------------------------------------------------------------
async function startAnalysis() {
  if (!selectedFiles.length) return;
  showScreen('screen-analysis');
  setProgress(0, 'Uploading files…');

  const form = new FormData();
  selectedFiles.forEach(f => form.append('files', f));
  form.append('player_name', document.getElementById('player-name').value.trim());

  try {
    const res = await fetch(API.upload, { method: 'POST', body: form });
    const data = await res.json();
    if (data.error) { alert(data.error); showScreen('screen-upload'); return; }
    sessionId = data.session_id;
    pollStatus();
  } catch (e) {
    alert('Upload failed: ' + e.message);
    showScreen('screen-upload');
  }
}

function pollStatus() {
  const timer = setInterval(async () => {
    try {
      const d = await api(API.status(sessionId));
      setProgress(d.progress, d.message);
      if (d.status === 'ready') {
        clearInterval(timer);
        await loadPositions();
      } else if (d.status === 'error') {
        clearInterval(timer);
        alert('Analysis error: ' + d.message);
        showScreen('screen-upload');
      }
    } catch (e) {
      clearInterval(timer);
      alert('Connection error.');
      showScreen('screen-upload');
    }
  }, 1200);
}

function setProgress(pct, msg) {
  document.getElementById('progress-bar').style.width = pct + '%';
  document.getElementById('analysis-msg').textContent = msg;
}

async function loadPositions() {
  const d = await api(API.positions(sessionId));
  if (d.error) { alert(d.error); showScreen('screen-upload'); return; }
  positions    = d.positions || [];
  completedSet = new Set();
  document.getElementById('analysis-summary').textContent =
    `Found ${d.blunder_count} blunder(s). Here are ${positions.length} targeted training position(s).`;
  renderPositionsList();
  showScreen('screen-positions');
}

// ---------------------------------------------------------------------------
// Positions list
// ---------------------------------------------------------------------------
function renderPositionsList() {
  const list = document.getElementById('positions-list');
  list.innerHTML = positions.map((p, i) => `
    <div class="pos-card ${completedSet.has(i) ? 'done' : ''}" onclick="startPosition(${i})">
      <div class="pos-num">${completedSet.has(i) ? '✓' : i + 1}</div>
      <div class="pos-body">
        <div class="pos-body-theme">${esc(p.theme || 'Training Position')}</div>
        <div class="pos-body-desc">${esc(p.description || '')}</div>
      </div>
      <div class="pos-color-chip">
        ${p.player_color === 'white' ? '⬜ White' : '⬛ Black'}
      </div>
    </div>`).join('');
}

function esc(s) {
  return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
}

// ---------------------------------------------------------------------------
// Start a training position
// ---------------------------------------------------------------------------
async function startPosition(idx) {
  currentPosIdx = idx;
  hintLevel     = 0;
  moveCount     = 0;
  isThinking    = false;
  currentElo    = +document.getElementById('elo-slider').value;

  const d = await api(API.startGame(sessionId), { position_idx: idx, elo: currentElo });
  if (d.error) { alert(d.error); return; }

  // Update sidebar info
  document.getElementById('pos-theme').textContent       = d.theme       || 'Training';
  document.getElementById('pos-description').textContent = d.description || '';
  document.getElementById('pos-concept').textContent     = d.concept     || '';
  document.getElementById('elo-shown').textContent       = currentElo;
  document.getElementById('move-list').textContent       = '';
  document.getElementById('hint-text').classList.add('hidden');

  playerColor = d.player_color === 'white' ? 'w' : 'b';
  const chipEl = document.getElementById('player-color-label');
  chipEl.textContent = d.player_color;
  chipEl.className   = `color-chip ${d.player_color}`;

  showScreen('screen-game');
  initBoard(d.fen, d.player_color);

  // If Stockfish moves first (player is black and it's white's turn, etc.)
  if (game.turn() !== playerColor) {
    await doStockfishMove();
  } else {
    setStatus('♟', 'Your turn to move', '');
  }
}

// ---------------------------------------------------------------------------
// Chessboard setup
// ---------------------------------------------------------------------------
function initBoard(fen, orientation) {
  game = new Chess(fen);
  if (board) { board.destroy(); board = null; }

  board = Chessboard('board', {
    position:   fen,
    orientation: orientation,
    draggable:  true,
    pieceTheme: 'https://www.chessboardjs.com/img/chesspieces/wikipedia/{piece}.png',
    onDragStart,
    onDrop,
    onSnapEnd,
    onMouseoverSquare,
    onMouseoutSquare,
  });

  $(window).on('resize.board', () => board && board.resize());
}

// ── Drag handlers ──

function onDragStart(source, piece) {
  if (isThinking || game.game_over()) return false;
  if (game.turn() !== playerColor)    return false;
  if (playerColor === 'w' && piece[0] !== 'w') return false;
  if (playerColor === 'b' && piece[0] !== 'b') return false;
  return true;
}

function onDrop(source, target) {
  clearHighlights();
  if (source === target) return 'snapback';

  // Check for pawn promotion
  const piece = game.get(source);
  const isPromoRank = (piece && piece.type === 'p') &&
    ((piece.color === 'w' && target[1] === '8') ||
     (piece.color === 'b' && target[1] === '1'));

  if (isPromoRank) {
    // Try the move as a queen first to see if it's legal
    const testMove = game.move({ from: source, to: target, promotion: 'q' });
    if (!testMove) return 'snapback';
    game.undo();

    // Store FEN before the move, then show promotion dialog
    pendingPromo = { source, target, fenBefore: game.fen() };
    showPromoModal(piece.color);
    return 'snapback'; // revert visual; we'll apply after promotion choice
  }

  const fenBefore = game.fen(); // capture FEN BEFORE making the move
  const move = game.move({ from: source, to: target, promotion: 'q' });
  if (!move) return 'snapback';

  processPlayerMove(source + target, fenBefore);
}

function onSnapEnd() {
  if (board && game) board.position(game.fen());
}

// ── Hover highlights ──

function onMouseoverSquare(square, piece) {
  if (isThinking || game.game_over()) return;
  if (!piece) return;
  if (game.turn() !== playerColor) return;
  if (playerColor === 'w' && piece[0] !== 'w') return;
  if (playerColor === 'b' && piece[0] !== 'b') return;

  const moves = game.moves({ square, verbose: true });
  if (!moves.length) return;
  hlSquare(square, 'sq-highlight-src');
  moves.forEach(m => hlSquare(m.to, 'sq-highlight-dot'));
}

function onMouseoutSquare() { clearHighlights(); }

// ── Highlight helpers ──

function hlSquare(sq, cls) {
  const el = document.querySelector(`.square-${sq}`);
  if (!el) return;
  el.classList.add(cls);
  highlights.push({ el, cls });
}

function clearHighlights() {
  highlights.forEach(({ el, cls }) => el.classList.remove(cls));
  highlights = [];
}

// ---------------------------------------------------------------------------
// Promotion dialog
// ---------------------------------------------------------------------------
function showPromoModal(color) {
  const pieces = ['q','r','b','n'];
  const icons  = { q: '♛', r: '♜', b: '♝', n: '♞' };
  // Show white or black unicode
  const whitePieces = { q: '♕', r: '♖', b: '♗', n: '♘' };
  const choices = document.getElementById('promo-choices');
  choices.innerHTML = pieces.map(p => `
    <div class="promo-piece" data-piece="${p}" title="${p.toUpperCase()}">
      ${color === 'w' ? whitePieces[p] : icons[p]}
    </div>`).join('');

  choices.querySelectorAll('.promo-piece').forEach(el => {
    el.addEventListener('click', () => {
      hideModal('promo-modal');
      applyPromotion(el.dataset.piece);
    });
  });
  document.getElementById('promo-modal').classList.remove('hidden');
}

function applyPromotion(promo) {
  if (!pendingPromo) return;
  const { source, target, fenBefore } = pendingPromo;
  pendingPromo = null;

  const move = game.move({ from: source, to: target, promotion: promo });
  if (!move) return;

  board.position(game.fen());
  processPlayerMove(source + target + promo, fenBefore);
}

// ---------------------------------------------------------------------------
// Process player move (validate vs Stockfish)
// ---------------------------------------------------------------------------
async function processPlayerMove(moveUci, fenBeforeMove) {
  isThinking = true;
  setStatus('⏳', 'Checking move…', 'thinking');

  try {
    const d = await api(API.validate(sessionId), { fen: fenBeforeMove, move: moveUci });

    if (d.error) {
      revertMove();
      setStatus('❌', 'Error: ' + d.error, 'error');
      isThinking = false;
      return;
    }

    if (!d.correct) {
      revertMove();
      setStatus('❌', 'Not quite — try again!', 'error');
      isThinking = false;
      return;
    }

    // Correct move
    hintLevel = 0;
    document.getElementById('hint-text').classList.add('hidden');
    clearHighlights();

    addMoveToHistory(game.history({ verbose: true }).slice(-1)[0]);

    setStatus(d.is_best ? '★' : '✓', d.message || 'Good move!', 'success');

    if (game.game_over()) {
      setTimeout(showCompletion, 900);
      isThinking = false;
      return;
    }

    await delay(700);
    await doStockfishMove();

  } catch (e) {
    revertMove();
    setStatus('❌', 'Network error — try again.', 'error');
    isThinking = false;
  }
}

function revertMove() {
  game.undo();
  if (board) board.position(game.fen());
}

// ---------------------------------------------------------------------------
// Stockfish opponent move
// ---------------------------------------------------------------------------
async function doStockfishMove() {
  if (game.game_over()) { showCompletion(); return; }
  setStatus('🤖', 'Stockfish is thinking…', 'thinking');
  isThinking = true;

  try {
    const d = await api(API.sfMove(sessionId), { fen: game.fen(), elo: currentElo });

    if (d.game_over || !d.move) { showCompletion(); return; }

    const m = game.move({
      from: d.move.slice(0, 2),
      to:   d.move.slice(2, 4),
      promotion: d.move[4] || 'q',
    });

    if (m) {
      board.position(game.fen());
      addMoveToHistory(m, false);
    }

    if (game.game_over()) {
      setTimeout(showCompletion, 800);
    } else {
      setStatus('♟', 'Your turn to move', '');
    }
  } catch (e) {
    setStatus('❌', 'Error getting Stockfish move.', 'error');
  } finally {
    isThinking = false;
  }
}

// ---------------------------------------------------------------------------
// Hint
// ---------------------------------------------------------------------------
async function requestHint() {
  if (isThinking) return;

  const d = await api(API.hint(sessionId), { fen: game.fen() });
  if (d.error) { setStatus('❌', d.error, 'error'); return; }

  clearHighlights();
  const hintEl = document.getElementById('hint-text');
  hintEl.classList.remove('hidden');
  hintEl.textContent = d.message;

  if (d.hint_type === 'piece') {
    hlSquare(d.from_square, 'sq-highlight-hint');
  } else if (d.hint_type === 'move') {
    hlSquare(d.from_square, 'sq-highlight-hint');
    hlSquare(d.to_square,   'sq-highlight-tgt');
  }
}

// ---------------------------------------------------------------------------
// Status box
// ---------------------------------------------------------------------------
function setStatus(icon, msg, type) {
  document.getElementById('status-icon').textContent = icon;
  document.getElementById('status-msg').textContent  = msg;
  const box = document.getElementById('status-box');
  box.className = 'status-box' + (type ? ' ' + type : '');
}

// ---------------------------------------------------------------------------
// Move history
// ---------------------------------------------------------------------------
function addMoveToHistory(move) {
  if (!move) return;
  moveCount++;
  const list = document.getElementById('move-list');
  const num  = Math.ceil(moveCount / 2);
  if (moveCount % 2 === 1) {
    list.textContent += `${num}. ${move.san}  `;
  } else {
    list.textContent += `${move.san}\n`;
  }
  list.scrollTop = list.scrollHeight;
}

// ---------------------------------------------------------------------------
// Completion
// ---------------------------------------------------------------------------
function showCompletion() {
  completedSet.add(currentPosIdx);

  let icon = '🎉';
  let title = 'Puzzle Complete!';
  let msg = 'Well done! You completed this training position.';

  if (game.in_checkmate()) {
    const loser = game.turn(); // the side that's in checkmate
    if (loser === playerColor) {
      icon = '😓'; title = 'Checkmated!'; msg = 'You were checkmated. Keep practicing!';
    } else {
      icon = '🏆'; title = 'Checkmate!'; msg = 'You checkmated your opponent!';
    }
  } else if (game.in_draw()) {
    icon = '🤝'; title = 'Draw!'; msg = 'The game ended in a draw.';
  }

  document.getElementById('modal-icon').textContent    = icon;
  document.getElementById('modal-title').textContent   = title;
  document.getElementById('modal-message').textContent = msg;

  const nextBtn = document.getElementById('next-btn');
  const hasNext = currentPosIdx + 1 < positions.length;

  if (hasNext) {
    nextBtn.textContent = 'Next Puzzle →';
    nextBtn.onclick = () => { hideModal('completion-modal'); startPosition(currentPosIdx + 1); };
  } else {
    nextBtn.textContent = '↑ Upload More PGN Files';
    nextBtn.onclick = () => { hideModal('completion-modal'); resetToUpload(); };
  }

  document.getElementById('completion-modal').classList.remove('hidden');
}

// ---------------------------------------------------------------------------
// Utilities
// ---------------------------------------------------------------------------
function hideModal(id) {
  document.getElementById(id).classList.add('hidden');
}

function delay(ms) {
  return new Promise(r => setTimeout(r, ms));
}
