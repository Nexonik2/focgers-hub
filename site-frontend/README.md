# Focgers Hub Frontend

Static Astro 6 + Tailwind v4 frontend for [Focgers Hub](https://focgers.com), aggregating podcasts (Apple Podcasts / Pinecast RSS with persistent chapter-aware audio playback) and the curated News Feed.

## Commands

Run from `site-frontend/`:

| Command | Action |
| :--- | :--- |
| `npm install` | Install dependencies |
| `npm run dev` | Start dev server on `http://localhost:4321` (`--host 0.0.0.0`) |
| `npm run check` | Run Astro + TypeScript diagnostics |
| `npm run build` | Build static site to `./dist/` |
| `npm run preview` | Preview `./dist/` locally |

## Configuration

- Branding, domain, and external links (including optional Spotify show URL): `src/config/site.ts`
- Content schemas (`podcasts`, `news`, `articles`): `src/content.config.ts`
- Curated X posts & optional bookmark RSS feeds (e.g. Raindrop.io): `../data-pipeline/sources/x_posts.yaml`
- Daily sync & GitHub Pages deployment: `../.github/workflows/sync-and-deploy.yml`

## Backfilling Posts from Official X Data Archives

1. On X, go to **Settings → Your Account → Download an archive of your data** (for `@FOCGERS`, `@Nexonik`, `@heynejc`).
2. From `data-pipeline/` (with `venv` activated), inspect directly from the downloaded `.zip` (no unzip needed):
   ```bash
   python scripts/import_x_archive.py --input /mnt/c/Users/<WindowsUser>/Downloads/<archive>.zip --inspect
   ```
3. Once you choose your threshold (e.g. `--min-likes 10` or `--top 20`), import cleanly (replies and reposts are excluded by default):
   ```bash
   python scripts/import_x_archive.py --input /mnt/c/Users/<WindowsUser>/Downloads/<archive>.zip --min-likes 10 --tags X,News
   ```

## GitHub Pages + Domenca DNS Setup

1. Ensure `Nexonik2/focgers-hub` is **Public** (required for free GitHub Pages).
2. In GitHub **Settings → Pages → Build and deployment**, set **Source** to **GitHub Actions**. (`public/CNAME` sets `focgers.com` automatically.)
3. In **Moj Domenca → Domene → `focgers.com` → DNS** (leave any `MX` email records untouched):
   - Add four apex `A` records (`@`):
     - `185.199.108.153`
     - `185.199.109.153`
     - `185.199.110.153`
     - `185.199.111.153`
   - Add `CNAME` record for `www` → `nexonik2.github.io`
4. After DNS propagates, check **Enforce HTTPS** in GitHub **Settings → Pages**.
