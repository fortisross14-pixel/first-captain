import './style.css';
import { Game } from './engine/Game';
import { initPwa } from './pwa';
import { initStorage } from './game/storage';
import { initSaves } from './game/state';

initPwa();
// Saves live in IndexedDB; load them (and move any old localStorage saves over) before the game starts.
void initStorage().then(() => {
  initSaves();
  new Game(document.getElementById('game')!);
});
