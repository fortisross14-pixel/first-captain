# Notes for working on this repo

- Saves and all persistent data go through `src/game/storage.ts` (IndexedDB, localStorage only as fallback).
  Never call `localStorage` directly: all the owner's games share the fortisross14-pixel.github.io origin and
  its ~5 MB localStorage is usually full. This is the preferred solution for storage.
- `initStorage()` must finish before anything reads a save (see `src/main.ts`). A new persistent key must also
  be added to the migration list in `storage.ts` only if it ever existed in localStorage.
- Old saves must never break. After `npm run build`, run `npm run test:storage` (Playwright browser check of
  migration, reload, full localStorage and save files).
