# Repository Guidelines

## Project Structure & Module Organization

The map-first React 19/Vite/TypeScript touchscreen kiosk and `/admin` panel for the Santa Bárbara–Huequecura–Ralco circuit live in `app/`; reusable primitives are in `components/ui/` and helpers in `lib/`. `DESIGN.md` and `PRODUCT.md` define the Colbún visual identity (`--colbun-*` tokens in `app/globals.css`, bundled `@fontsource/montserrat`) and product rules. Static mascot, Colbún brand SVGs (`public/brand/`), and category marker icons (`public/icons/`) live in `public/`; `data/catalog.json` seeds initial fictional demo records. FastAPI serves the compiled `dist/` in production. Backend modules in `backend/` cover public catalog/map/media/logo/weather APIs (`app.py`, `public.py`), moderated administration (`admin.py`), sessions/CSRF (`security.py`), territory and Valhalla routes (`territory.py`, `routes.py`, `maps.py`, `roads.py`), FTS5/Ollama retrieval (`rag.py`), explicit 50-place demo manifests (`demo_points.py`), CLI (`cli.py`), and SQLAlchemy/SQLite (`db.py`, `models.py`), with Alembic revisions in `backend/migrations/`. Operational tooling in `ops/` covers Osmium/Mapnik/GDAL + Copernicus DEM cartography (`ops/maps/`), Valhalla routing (`ops/routing/`), Piper TTS speech (`ops/speech/`), Docker/launcher scripts (`ops/docker/`, `compose*.yaml`, `Dockerfile`), and Ubuntu kiosk/systemd units (`ops/kiosk/`, `ops/systemd/`). Guides live in `docs/`.

## Build, Test, and Development Commands

- `./quibar iniciar` builds and starts production at `127.0.0.1:8000`; `./quibar desarrollar` starts Vite with reload at port 3000 (`QUIBAR_PORT=8001` API) using isolated `.quibar/development.env` config and volumes.
- `./quibar detener` stops services while preserving volumes; `./quibar logs [service]` tails logs. Prefix actions with `--dev` to target development.
- `./quibar admin` provisions the first administrator interactively or forwards arguments to `python -m backend.cli` (`reset-password`, `prune`, `demo-points`, etc.).
- `./quibar respaldo` backs up SQLite, media, MBTiles, and `routing/` state with writers paused. `./quibar importar-mapa <file.mbtiles>`, `./quibar preparar-rutas <file.osm.pbf>`, and `./quibar importar-datos <dir>` run explicit imports.
- `ops/maps/prepare.sh [--style classic|atlas]` builds verified `.osm.pbf` extracts and classic or Copernicus-relief `atlas` MBTiles in `.quibar/cartography/` via Docker without fetching public OSM raster tiles.
- `./quibar probar` runs backend and frontend suites in containers; `ops/docker/acceptance.sh` and `ops/routing/acceptance.sh` verify HTTP, persistence, real Valhalla routes, suggested stops, and Piper WAV speech in disposable projects.
- On Windows, replace `./quibar` with `quibar.cmd` (`ops/docker/quibar.ps1`). Docker is the only runtime prerequisite (`QUIBAR_OLLAMA_MODE`: `docker`, `native`, or `remote`).
- Native alternative (Node `>=22.13`, Python `3.12`): `npm ci`, `npm run dev`, `npm run build`, `npm test`, and `.venv/bin/python -m backend.run` (`npm start`); install Python packages from `backend/requirements.lock`.

## Coding Style & Naming Conventions

Use strict TypeScript, two-space indentation, PascalCase components, and camelCase functions; reuse `components/ui/` primitives and surrounding patterns (no formatter or linter script is configured). Follow `DESIGN.md` (`--colbun-*` tokens in `app/globals.css`), keep fonts and UI assets 100% offline-capable (no external font or tile CDNs), maintain `>= 44x44 px` touch targets and WAI-ARIA patterns, and honor `prefers-reduced-motion` in GPU animations. Python uses four-space indentation and `snake_case`; relational entities follow the Spanish academic model while public API fields remain English.

## Testing Guidelines

Backend suites use `unittest` (`python -m unittest backend.test_quibar backend.test_stack backend.test_container backend.test_territory backend.test_routes backend.test_demo_points -v`), launcher tests (`python -m unittest discover -s ops/docker -p 'test_*.py' -v`), and cartography tests (`ops/maps/test_atlas.py`). Frontend suites use Vitest (`npm test` on `app/*.test.tsx`) plus `npm run build` (`tsc --noEmit && vite build`). Use temporary databases and simulated model/HTTP transports. Cover approval moderation, migrations, roles, CSRF, media/logo gating, routing detours, weather fallback, and RAG retrieval when changing those behaviors. GitHub Actions (`.github/workflows/ci.yml`) is manual (`workflow_dispatch` only), so run affected checks locally before committing. Physical touch, QR scanning, audio, kiosk recovery, and Qwen 3 latency require target hardware.

## Commit & Pull Request Guidelines

Use concise Spanish (or English) subjects—Conventional Commits (`feat:`, `fix:`, `style:`, `chore:`) or short imperative phrases—with focused commits per functional phase. Pull requests should describe behavior changes, local verification commands and results, related issues, and screenshots for UI changes.

## Security & Data Preservation

Publish only approved records from active categories, including photos (`/media/`) and business logos (`/media/logos/`) served with `Cache-Control: no-store`. Preserve authentication, role separation (`Administrador` vs. `Operador Territorial`), CSRF, loopback/Tailscale admin network bounds, and the private Nginx proxy socket. Never invent coordinates, opening status, or road access; suggested stops require explicit visitor confirmation and Piper speech requires visitor action with a server-issued narration token. Optional Open-Meteo weather and Ollama must degrade gracefully offline. Never commit `.env*` (except `.env.example`), `.quibar/`, `backups/`, generated databases, uploads, `*.mbtiles`, `*.osm.pbf`, `data/routing/`, excluded brand manuals (`docs/Manual de marca Colbún*`, `docs/recursos-marca-colbun/`), or credentials. Keep development and production volumes separate; never delete populated volumes or databases to migrate data. Follow `docs/docker.md` and `docs/map-circuit.md` for imports and recovery.
