# The web app (smp.cactuz.dev)

A SvelteKit app in `web/`, running as a Cloudflare Worker. It doesn't replace
`bin/server`: it shows what's going on and presses the same buttons.

- **`/`, public:** is the server up, who's online (names and skin heads), how
  long until the idle auto-stop, what it runs on (e.g. "Hetzner CX33 · 4 vCPU ·
  8 GB RAM · Helsinki"), how to join, and links to the web map (`MAP_URL`) and
  the `world.zip` download.
- **`/leaderboard`, public:** top 10s for playtime, distance travelled, elytra
  distance, blocks placed, blocks mined, mobs killed and deaths, with skin heads. It reloads the
  numbers every 30 seconds (`/api/status`).
- **`/admin`, behind Cloudflare Access:** Start/Redeploy and Stop buttons, the
  Server workflow's recent runs with their steps as they go, the VPS's hardware
  (type, location, CPU, RAM, the game's heap, disk), the hours the VPS ran this
  month and last (with a cost estimate), each R2 bucket's size (with the free
  tier and a cost estimate), the backup list, and the whitelist with ops.

## How it works

```
browser ──► smp.cactuz.dev (Worker: web/)
              ├─ DNS + server list ping   watchdog/src/minecraft.js (shared with the watchdog)
              ├─ STATE (Workers KV)        the watchdog's state: up since, last busy
              ├─ GitHub API                dispatch server.yml on main; list runs and steps
              └─ WEB (R2: mc-smp-web)      backups.json, players.json, vps.json, leaderboard.json, written by the VPS;
                                           storage.json, written by `server vault`
```

- **Start and Stop** start the GitHub "Server" workflow on `main`, exactly like
  the "Run workflow" button and the watchdog. The workflow runs `bin/server`, so
  there is still one code path. The Worker refuses while a run is in flight.
- **The backup list** can't come from restic in a Worker, so the VPS publishes it:
  `scripts/publish-status.sh` runs `restic snapshots --json | snapshots.py --json`
  and uploads `backups.json` to the `WEB_BUCKET`. `bin/server` calls it after
  every start and after the final backup on stop. Hourly backups in between show
  up at the next start or stop.
- **The whitelist and hardware** come the same way. `scripts/web_status.py`
  writes `players.json` (from `whitelist.json` and `ops.json`, at every start
  and stop) and `vps.json` (only at a start). `bin/server` passes the server type
  and location from the OpenTofu outputs, so they're the real ones even after a
  sold-out fallback; the VPS measures its own CPUs, RAM and disk. The pages show
  the hardware only while DNS points at the address in `vps.json`, so an older
  VPS's file never shows. The bucket is private: only the Worker reads it, and
  the whitelist only appears on `/admin`.
- **The leaderboard** comes from `scripts/leaderboard.py`, which
  `publish-status.sh` runs at every start and stop. It reads each player's
  stats file in the world (the game's own statistics) and, for blocks placed,
  Ledger's database (`world/ledger.sqlite`, opened read-only), leaving out what
  an op rolled back. Only whitelisted players and ops are listed, so Carpet
  bots don't top the boards. It publishes totals only: no positions,
  inventories or times. A board nobody has a number on (e.g. blocks placed
  without Ledger) isn't shown.
- **Usage** comes from the watchdog, which counts the minutes it sees a VPS per
  server type (`usage:YYYY-MM` in the shared KV; [auto-stop.md](auto-stop.md)).
  The cost is each type's hours × its price in `[vars.HOURLY_PRICES_EUR]`
  (`web/wrangler.toml`), from the Hetzner console: a rough estimate rather than
  the invoice. Hours of an unknown type (a VPS that hadn't written `vps.json`
  yet) or a type without a price are listed but not priced. A month the
  watchdog started counting late says since when.
- **Bucket sizes** can't come from the VPS: its key doesn't reach the vault.
  So `bin/server vault`, which runs after every stop with both keys, measures
  the backups, vault, public world and web buckets (`rclone size`), and
  `scripts/storage.py` writes `storage.json` to the `WEB_BUCKET`. The Storage
  card shows each bucket, the total against R2's 10 GB free tier, and $0.015
  per GB-month above it (`web/src/lib/storage.ts`). The OpenTofu state, a few
  KB, isn't measured. A bucket it can't measure is left out; a failure only
  warns.
- **Prices in CI:** `tests/test_prices.py` checks that every type in
  `bin/server`'s `SERVER_TYPES` has a price there (a positive number under
  1 €/h, so a monthly price can't slip in). When you add a fallback type, add
  its price in the same commit; when Hetzner changes prices, update the table.
- **Auth** is Cloudflare Access in front of `/admin*`. The Worker also verifies
  Access's signed `Cf-Access-Jwt-Assertion` header (`web/src/lib/server/access.ts`)
  and returns 403 without it, so a route that skips Access still can't press Stop.

## Setting it up (once)

1. **Cloudflare Access.** Cloudflare dashboard → Zero Trust → Access →
   Applications → Add → Self-hosted:
   - Domain `smp.cactuz.dev`, path `admin` (this covers `/admin/*` too).
   - A policy: Allow, with the admins' emails (or a GitHub login method).
   - From the application's overview, copy the **Application Audience (AUD) tag**,
     and from Zero Trust → Settings → Custom Pages your **team domain**
     (`<team>.cloudflareaccess.com`). Put both in `web/wrangler.toml`
     (`ACCESS_AUD`, `ACCESS_TEAM_DOMAIN`) and commit; neither is secret.
2. **The Cloudflare token.** Reuse `WATCHDOG_CLOUDFLARE_TOKEN`
   ([auto-stop.md](auto-stop.md)), and add these permissions to it:
   Account → **Workers R2 Storage** → Edit, and Zone → **Workers Routes** → Edit
   for `cactuz.dev` (for the custom domain).
3. **A GitHub token for the web app**, separate from the watchdog's so each can
   be revoked alone: fine-grained, only `minecraft-docker-smp`, **Actions → Read
   and write**. Add it to the infra secrets as `WEB_GITHUB_TOKEN`:

   ```bash
   sops secrets/infra.enc.env
   ```

4. **The backup list.** Add `WEB_BUCKET=mc-smp-web` to the app secrets
   (`sops secrets/app.enc.env`). The R2 key there (`R2_ACCESS_KEY_ID`) must be
   allowed to write that bucket, like it is for `PUBLIC_WORLD_BUCKET`.
5. **Deploy:**

   ```bash
   server web
   ```

   It builds `web/`, creates the `mc-smp-web` bucket if needed, deploys the
   Worker on `smp.cactuz.dev`, and stores `WEB_GITHUB_TOKEN` as its secret.

The watchdog's idle rules are in both `watchdog/wrangler.toml` and
`web/wrangler.toml` (`IDLE_MINUTES`, `MAX_DAYS`); change them together.

## Working on it

```bash
cd web
npm install
npm run dev        # http://localhost:5173, in workerd with local KV and R2
npm run check      # svelte-check (types)
npm test           # Vitest: status and run formatting
```

In `npm run dev` there's no Access, so `/admin` is open and signed in as
`dev@localhost`. Local KV and R2 start empty (the page shows "no backup list
yet"). For the live ping against a local copy, run `server start local` and put
`HOST=localhost` in `web/.dev.vars` (git-ignored). The dev server runs in Node,
so it pings over `node:net` (`web/src/lib/server/ping-node.ts`); the deployed
Worker uses `cloudflare:sockets`; for the runs list and buttons, add a
`GITHUB_TOKEN=` there too (a token that can only run this repository's
workflows; the buttons really start the VPS).

`validate` (and CI) runs `npm ci`, the type check, the tests and the build.

Files:

- `web/src/routes/+page.svelte`, `+page.server.ts`, `api/status/`: the public page.
- `web/src/routes/admin/`: the admin page, its start/stop form actions, and
  `api/runs/` (polled every 5 s while a run is going).
- `web/src/hooks.server.ts`, `web/src/lib/server/access.ts`: the Access check.
- `web/src/routes/discord/`, `web/src/lib/discord.ts`, `web/src/lib/server/discord.ts`:
  the Discord bot's endpoint, outside Access ([discord-bot.md](discord-bot.md)).
- `web/src/lib/status.ts`, `runs.ts`: what the pages show (pure, tested).
- `web/src/lib/server/`: KV, R2 and GitHub reads.

**Player names** come from the server list ping's `players.sample`, the same list
the multiplayer screen shows: vanilla sends at most 12, players who turned off
"Allow Server Listings" are left out, and vanished players (the Vanish mod) don't
appear. So the page can name fewer people than it counts. The skin heads load
from mc-heads.net in the viewer's browser.
- `watchdog/src/minecraft.js`: DNS, ping and GitHub calls, shared with the watchdog.
