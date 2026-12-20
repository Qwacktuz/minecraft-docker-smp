# Changelog

## Unreleased: Discord embeds (2026-12-20)

- The webhook posts (up, stopped, failed, auto-stop) and the `/mc` replies
  are embeds now: a title, a colored bar (green up, grey stopped, red failed,
  yellow auto-stop or starting, blurple while a run goes), and fields such as
  hardware, the GitHub log and who pressed it. Mentions stay off; the admin
  ping for whitelist requests is still the one plain-text message that pings.
- Colors live in `watchdog/src/embeds.js` (shared with the web app) and
  `EMBED_*` in `bin/server`. Deploy: `server watchdog`, then `server web`.

## Unreleased: whitelist requests ping the admins (2026-12-20)

- `/mc whitelist <name>` now pings the admin role (`DISCORD_ADMIN_ROLE_ID`)
  in a short second message, with only that role allowed to be mentioned.
  The role needs **Allow anyone to @mention this role** turned on.
- Waiting requests are kept in `whitelist-requests.json` in the web bucket and
  listed on `/admin` with Approve and Deny, so a deleted Discord message no
  longer loses one. Details: [docs/discord-bot.md](docs/discord-bot.md#the-whitelist).

## Unreleased: a Discord bot (2026-12-17)

- `/mc status`, `/mc top [board]`, `/mc start`, `/mc stop` and `/mc backups` in
  the SMP's Discord server, served by the web Worker at `smp.cactuz.dev/discord`
  (Discord's signed interactions; no always-on bot). Everyone may check;
  a starter role may start; only admins may stop, after a confirmation.
- The reply to a start or stop follows the GitHub run step by step. A new
  Durable Object in the watchdog Worker (`RunProgress`) does the following,
  because a Worker can't keep working long after it answers.
  Deploy order: `server watchdog`, then `server web`.
- `server web` registers the command when `DISCORD_BOT_TOKEN` is in
  `secrets/infra.enc.env`. Setup: [docs/discord-bot.md](docs/discord-bot.md).
- **The whitelist moved out of the secrets** into `whitelist.json` in the web
  bucket (`server whitelist [add|remove <name>]`). `MC_WHITELIST` is no longer
  read from `secrets/app.enc.env`. A deploy stops if `whitelist.json` is
  missing or bad. Ops stay in `MC_OPS`.
- `/mc whitelist <name>` lets anyone ask; admins press Approve or Deny.
  `/mc unwhitelist <name>` is for admins. `/admin` can add and remove too.
- While the server runs, those changes reach the game within about a minute,
  without a restart: a new `whitelist` action in the Server workflow runs
  `scripts/whitelist-apply.sh` (RCON `whitelist add/remove`). On the laptop:
  `server whitelist apply`.

## Unreleased: Minecraft versions come as a PR (2026-12-17)

- `.github/workflows/version.yml` runs `scripts/new_version.py` every Monday
  (and from the Actions tab). Once a newer Minecraft release has settled (7
  days old, and no hotfix candidate for it in the last 7 days) and nothing
  blocks, it opens one PR into `dev` with the new `VERSION`, every mod re-pinned
  for it and the Fabric loader. It never merges itself: the PR's checklist ends
  with `server start local` on a copy of the real world.
- Until then one issue (label `minecraft-version`) says what it waits for,
  updated weekly: the date, a hotfix in testing, mods without a build, a newer
  Java, missing VanillaTweaks packs. MCA Selector and beta/alpha fallbacks are
  only reported.
- The VanillaTweaks share code is tied to one game version (`fBtCTb` is for
  26.3); the PR says when a new one is needed and with which packs.
- Run with `game_version` to upgrade early (the checks still apply). The steps:
  [docs/updates.md](docs/updates.md#a-new-minecraft-version).


## Unreleased: a minimal vault (2026-12-17)

- The vault keeps the newest snapshot instead of mirroring the backup bucket.
  Each stop (and `server vault`) runs `restic copy` of the newest VPS snapshot
  into the vault, then `forget --keep-last 1` and a prune that only deletes
  unused data. Snapshots younger than the bucket lock (`VAULT_LOCK_DAYS`, 30)
  stay until it runs out. Each bucket keeps its own key (restic's rclone
  backend); the vault key still never reaches the VPS.
- This replaces the file-by-file trim (`scripts/vault_trim.py`, `VAULT_TRIM*`,
  `trim/pending.tsv`, which the first sync deletes). The vault no longer holds
  older history or the `pre-prune`/`pre-restore` snapshots.
- `VAULT_KEEP` and `VAULT_LOCK_DAYS` in `bin/server`; how to make the vault
  smaller or remove it: [docs/backup.md](docs/backup.md#the-vault).

## Unreleased: mods fall back to beta, then alpha, by themselves (2026-12-03)

- `scripts/pin_mods.py` picks, for each mod, the newest release for the game
  version; if there is none, the newest beta; if none, the newest alpha. No
  more `slug:beta` / `slug:alpha` opt-ins (old ones still parse). A mod moves
  back to a release by itself once one exists, and a change of kind is printed
  as `note: <slug>: now beta (was release; no release for 26.4)`.
- A mod with no build at all for the game version is now an `error:` (still
  exit 1, the line keeps its old pin), so a game version bump only needs you to
  look at those. Picks for 26.3 are unchanged.

## Unreleased: anti-xray again, without Fast Noise (2026-12-03)

- **AntiXray** (DrexHD, `anti-xray` 1.4.17) hides ores from x-ray clients
  with its defaults: engine mode 3 (fake ores) in the overworld, mode 1 in
  the Nether. The world on disk is unchanged. Chests a player can see or open
  arrive as chests (checked with a real client), unlike with Meow.
- **Fast Noise (`zfastnoise`) and `zconfig` are removed.** Fast Noise
  refuses to load beside AntiXray. Measured cost of the swap: about 3–4% more
  CPU for overworld generation and 10% for the Nether, and about 20% more
  CPU per chunk sent to players in mode 3. Tick times stayed the same. See
  [docs/antixray.md](docs/antixray.md).
- Fixed the same day: a comma in the new comment in `MODRINTH_PROJECTS` broke
  the start (`Project(s) could not be located`), because mc-image-helper
  splits that list on commas as well. `tests/test_compose.py` now fails on
  any entry that is neither a pinned project nor a comment.

## Unreleased: the bucket sizes upload without CreateBucket (2026-11-29)

- `server vault` failed to publish `storage.json` with `403 AccessDenied` on
  `CreateBucket`: the `backups` remote in `bin/server` was only ever read from
  before, and lacked `no_check_bucket`, so rclone tried to create the web
  bucket before uploading, which the bucket-scoped key may not do. It now sets
  `RCLONE_CONFIG_BACKUPS_NO_CHECK_BUCKET=true`, like the vault remote.

## Unreleased: the map is stored once (2026-11-29)

- `publish-map.sh` no longer uploads the map a second time as
  `map-state.tar` (about 1.7 GiB in the public bucket), and deletes a
  leftover one. `deploy.sh` pulls the map's files instead, 64 at a time (was
  32). Starts get slower by up to about 35 s on a VPS (51 s vs 17 s measured
  for the old file-by-file pull and the archive), less with the higher
  parallelism; stops skip the tar and upload. See [docs/map.md](docs/map.md).

## Unreleased: an R2 usage alert, in the runbook (2026-11-29)

- [docs/runbook.md](docs/runbook.md): "Get an email before R2 starts costing
  money", a Cloudflare Usage Based Billing notification at about 8 GB of R2
  storage (the free tier is 10 GB). It's set in the dashboard; nothing in the
  repository changes.

## Unreleased: bucket sizes on /admin (2026-11-29)

- `server vault` (and so every stop) measures the backups, vault, public world
  and web buckets after the vault copy and publishes `storage.json` to the web
  app's bucket (`scripts/storage.py`). `/admin` has a Storage card: each
  bucket's size and file count, the total against R2's 10 GB free tier, and
  the cost above it. See [docs/web.md](docs/web.md).

## Unreleased: rclone without the config-file notice (2026-11-29)

- rclone printed `Config file ".../rclone.conf" not found - using defaults`
  on every call. Its remotes are all set by environment, so `bin/server`
  (vault copy and trim) and `r2_rclone` in `scripts/lib.sh` now set
  `RCLONE_CONFIG=/dev/null`: no config file, and no notice.

## Unreleased: `server unpin` checks the ID (2026-11-29)

- `server unpin <id>` printed "Unpinned" even when no snapshot had that ID:
  `restic tag` ignores unknown IDs and exits 0. It now looks the ID up among
  the pinned snapshots in R2 first and fails otherwise. IDs from
  `server backups --vault` can differ: tagging rewrites a snapshot under a new
  ID, and the vault keeps the old versions.

## Unreleased: the vault and the map stop growing forever (2026-11-28)

- **Vault trim.** Every vault copy (`server vault`, each `server stop`) now
  deletes vault files that retention dropped from the backups at least 60 days
  earlier (`VAULT_TRIM_DAYS`). `scripts/vault_trim.py` decides; its record of
  when each file went missing is `trim/pending.tsv` in the vault. It never
  touches `config` or `keys/`, and refuses when the backups look wiped or more
  than 50% of the vault's data would go at once (`VAULT_TRIM_MAX_PERCENT`).
  `VAULT_TRIM=0` skips it. A refusal only warns. See
  [docs/backup.md](docs/backup.md#how-the-vault-is-trimmed).
- **Map sync.** `scripts/publish-map.sh` uses `rclone sync` instead of `copy`
  when this VPS started from the published map (`deploy.sh` writes
  `bluemap/.map-pulled` after a successful pull) and at most 25% of the
  published files would go (`MAP_MAX_DELETE_PERCENT`), so purged or dropped
  tiles leave the bucket. Otherwise it copies as before. See
  [docs/map.md](docs/map.md).

## Unreleased: dependency updates, TypeScript stays on 6 (2026-11-24)

- `itzg/minecraft-server` 2026.11.0-java25 → 2026.11.1-java25 (new digest).
- `web/`: `@sveltejs/vite-plugin-svelte` 7.3.2, `@cloudflare/workers-types`
  5.20261124.1, wrangler 4.167.0 (lockfile). `allowScripts` now names
  `workerd@1.20261123.1` instead of 1.20261118.1, which nothing installs any
  more.
- Already newest: every mod and the Fabric loader (`pin_mods.py`), Minecraft
  26.3 (26.4 is still in snapshots), the other images, the Actions, devenv
  2.4.0 and the OpenTofu providers.
- `renovate.json`: `typescript` held below 7. TypeScript 7 has no JavaScript
  compiler API, so `@sveltejs/kit` 3.4 won't load (`vite build`, `vitest` and
  `svelte-check` all fail) and npm refuses the lockfile (both kit and
  svelte-check cap it at `^6`). Renovate closes the TypeScript 7 PR. See
  [docs/updates.md](docs/updates.md) for when to lift it.

## Unreleased: update and Cloudflare docs (2026-11-22)

- [docs/updates.md](docs/updates.md): adding and removing a mod, the weekly
  mod PR, a new Minecraft or Java version step by step, and where every
  version, ID and digest comes from.
- [docs/runbook.md](docs/runbook.md): about 50 admin scenarios (everyday,
  players, changes, backups, pruning, troubleshooting) with the commands to run
  in order, and the server types' prices.
- README: staging in the command list and its own paragraph, and what runs on
  Cloudflare (the two Workers, and what isn't a Worker).

## Unreleased: the image rebuilds itself when people play (2026-11-21)

- `.github/workflows/image.yml` runs `bin/server image --if-played` every
  Monday. It rebuilds the mc-base image only if the world ran in the last 7
  days (and the image is 6+ days old), and deletes it after 30 days without
  play. "Run workflow" with *force* builds one now.
- GitHub's runner reaches a VPS by its tailnet address too (`Host … 100.*`):
  `bin/server` now connects to the address it gets from Tailscale.

## Unreleased: faster starts and stops, staging (2026-11-21)

See [docs/performance.md](docs/performance.md). Staging on Hetzner: a start takes about 260 s (median of 4).

- Every start and stop prints its phases' times (`PHASE_LOG`, GitHub's step
  summary).
- `bin/server start staging` / `stop staging`: a throwaway `mc-staging` VPS
  with its own state, no DNS, read-only toward R2, silent on Discord.
- `deploy.sh` restores the world and pulls the map side by side; `fix_owner`
  only changes files with another owner. Tailscale is checked every 2 s; the
  health check polls every 5 s while starting. A laptop `start local` went
  from 196 s to 136 s.
- `stop` checks the backups and publishes side by side after `down`.
- The map is also published as one `map-state.tar`; a start downloads that
  instead of ~20,000 files (51 s → 17 s on a VPS).
- `bin/server image` builds a pre-built `mc-base` Hetzner snapshot (2.17 GB,
  about €0.03 a month); a new VPS starts from it when it is under 14 days old.
  On staging: start 260 s → 191 s. A new VPS is reached by its tailnet
  address, not its name.

## Unreleased: cheaper fallback types (2026-11-21)

- `SERVER_TYPES` defaults to `cx33 cx43 cx53 cpx32`. At Hetzner's prices
  (`web/wrangler.toml`: 0.0144, 0.0264, 0.0481 and 0.0489 €/h), `cx43` and
  `cx53` are bigger and cheaper than `cpx32`. More cores and RAM don't change the
  game's 5 GB heap. `cpx32` stays last, as a different family for when Hetzner
  has run out of the CX ones. ARM types (`cax21`, `cax31`) aren't in the list
  until the mods have been tested on ARM; their prices are already set.
- `[vars.HOURLY_PRICES_EUR]` has the prices of all six types.

## Unreleased: leaderboards (2026-11-20)

- **https://smp.cactuz.dev/leaderboard**: top 10s for playtime, distance
  travelled (every way of moving), elytra distance, blocks placed, blocks
  mined, mobs killed and deaths, linked from the header.
- `scripts/leaderboard.py` reads the game's per-player stats and, for blocks
  placed, Ledger's database (read-only; rolled-back placements don't count).
  Only whitelisted players and ops are listed, so Carpet bots stay out.
  `publish-status.sh` publishes `leaderboard.json` to the web bucket at every
  start and stop; a failure only warns.

## Unreleased: Discord notifications, monthly usage, map link (2026-11-20)

- **Discord** ([docs/notifications.md](docs/notifications.md)): with
  `DISCORD_WEBHOOK_URL` in `secrets/infra.enc.env`, `bin/server` posts when a
  start or stop finishes or fails (with the GitHub run's log link), and the
  watchdog posts each auto-stop with its reason. Mentions are off; the URL
  never appears in a command line.
- **Usage**: the watchdog counts the minutes a VPS exists each month, per
  server type (`usage:YYYY-MM` in KV; the type comes from `vps.json`, so the
  watchdog now reads the web bucket). `/admin` shows this month's and last
  month's hours per type, and a cost from each type's own hourly price in
  `[vars.HOURLY_PRICES_EUR]` (`web/wrangler.toml`). Hours of an unknown or
  unpriced type are shown, not priced.
- `tests/test_prices.py` fails CI when a type in `SERVER_TYPES` (`bin/server`)
  has no plausible price (a positive number under 1 €/h) in that table.
- **The public page links the web map** (`MAP_URL`, `/map/index.html`) next to
  the `world.zip` download.

## Unreleased: hardware and whitelist on the web app (2026-11-20)

- The public page says what the server runs on: "Hetzner CX33 · 4 vCPU · 8 GB
  RAM · Helsinki (hel1)". `/admin` has a Hardware card (type, location, CPU
  model, RAM and the game's heap, disk) and a Whitelist card (names, heads, op
  levels, and ops who aren't whitelisted).
- The VPS publishes them to the private web bucket with the backup list:
  `scripts/web_status.py` writes `players.json` at every start and stop, and
  `vps.json` at a start. The type and location come from new OpenTofu outputs
  (`server_type`, `server_location`), so they're right after a fallback too.
  Hardware only shows while DNS points at the VPS that wrote it.
- `publish-status.sh` uploads with `rclone copy`; a file that couldn't be
  written keeps its last version, and only the backup list is required.

## Unreleased: the web app survives a failed DNS lookup (2026-11-20)

- `/admin` (and the public page) sometimes answered 500 until a refresh. The
  status check's DNS-over-HTTPS lookup threw on a network error, and nothing
  caught it. Now it retries once, then falls back to the address the watchdog
  last saw (Workers KV), and logs `dns-lookup-failed`. A fallback result isn't
  cached, so the next load looks again.

## Unreleased: fall back to other locations too when Hetzner is sold out (2026-11-20)

- `bin/server start` tries each of `SERVER_TYPES` in every location of
  `SERVER_LOCATIONS` (default `hel1 fsn1 nbg1`) before the next type: `cx33` in
  hel1, fsn1, nbg1, then `cpx32` in the same order. As before, only
  `resource_unavailable` moves on. The VPS holds no state, so any location works;
  players in Finland may see slightly higher latency from Germany.
- `infra/main.tf` also ignores `location` changes, so a running VPS is never
  moved. The start log says which type and location it got.

## Unreleased: anti-xray removed (2026-11-20)

- **Meow Anti-Xray is removed**: it didn't work properly. `REMOVE_OLD_MODS`
  deletes the jar at the next start. `config/meowantixray.yml` is gone from
  Git; the world keeps its copy of the file, which does nothing without the mod.

## Unreleased: fall back to another server type when Hetzner is sold out (2026-11-20)

- Hetzner had no `cx33` left in any location, so `start` failed with
  `resource_unavailable`. `bin/server start` now tries the types in
  `SERVER_TYPES` in order (default `cx33 cpx32`) and moves on only on that
  error; any other OpenTofu error still stops at once.
- `infra/main.tf` ignores `server_type` changes, so a running VPS is never
  resized or replaced because a cheaper type is available again. The next VPS
  gets the cheaper one.

## Unreleased: player names on the web page (2026-11-20)

- The public page lists who's online, with skin heads (mc-heads.net), from the
  server list ping's sample. Players hidden from the server list aren't named.
- `watchdog/src/logic.js` gains `parseStatusDetails` (online, max, names);
  `parseStatus` and the watchdog's behaviour are unchanged.
- `npm run dev` can ping a local copy now (`HOST=localhost` in `web/.dev.vars`,
  which is git-ignored): it uses `node:net` there, since Node has no
  `cloudflare:sockets`.

## Unreleased: a web app (2026-11-20)

- **`web/`: a SvelteKit app on a Cloudflare Worker at smp.cactuz.dev.** The
  public page shows the server's state, players online, the time until the idle
  auto-stop, and the `world.zip` link. `/admin`, behind Cloudflare Access, has
  Start/Stop (the same Server workflow on `main`), the runs with live steps, and
  the backup list. Deploy with `server web`; setup in `docs/web.md`.
- The watchdog's DNS, ping and GitHub code moved to `watchdog/src/minecraft.js`
  so the web app shares it. The watchdog behaves the same.
- `scripts/publish-status.sh` uploads `backups.json` (snapshot IDs, times, tags)
  at every start and stop, when `WEB_BUCKET` is set. `snapshots.py --json` makes it.
- Server workflow runs are titled "Server start" / "Server stop".
- `validate` also type-checks, tests and builds `web/`.

## Unreleased: web map, grief logs, anti-xray, mod configs in Git (2026-11-20)

- **Mod configs in Git** (`config/`): copied over the world's at every start,
  and Git's copy wins (`SYNC_SKIP_NEWER_IN_DESTINATION: false`). Only the files
  in `config/` are managed; every other config stays as the world has it.
- **Web map at https://world.cactuz.dev/map/** (BlueMap). It renders on the
  VPS, and `server stop` publishes it as static files to the public world
  bucket (`scripts/publish-map.sh`), so it stays online while the VPS is off.
  After a restore, `deploy.sh` pulls it back, so only changed chunks are
  rendered again. BlueMap's web server is off and no port is opened. See
  [docs/map.md](docs/map.md).
- **Ledger** grief logs (`/lg`): kept 90 days, in the backups, not in `world.zip`.
- **Meow Anti-Xray**: hides unexposed ores (engine mode 1). DrexHD's AntiXray
  doesn't start alongside Fast Noise (`zfastnoise`).
- **Krypton** (network), and ServerCore's **dynamic distances**: only under load
  (ticks over 35 ms) does simulation distance drop to 6, then view distance to 8.
- Mod list cleanup: Balm removed (nothing used it); the commented
  fabric-permissions-api (bundled by LuckPerms) and Axiom entries removed.
  `pin_mods.py` notes mods that Modrinth marks client-only and nothing requires.
- `scripts/smoke-test.sh` boots the mod list on a fresh, throwaway world and
  fails on mod-loading errors. `lib.sh` gets `r2_rclone`, used by both
  publish scripts and the map pull.

## Unreleased: the idle auto-stop moves to a Cloudflare Worker (2026-11-20)

- GitHub's scheduled workflow ran once in ten hours, so the idle auto-stop
  couldn't be trusted. The **Cloudflare Worker `mc-idle-watchdog`**
  (`watchdog/`) now checks every 5 minutes, with a Cloudflare cron trigger. It
  uses the same rules (2 idle hours, Carpet bots count; 7-day cap) and starts the
  Server workflow with `action=stop`.
- Its only secret is a fine-grained GitHub token that can run workflows in this
  repository. Its state is in Workers KV.
- Deploy it with `server watchdog`. Its logic has Node tests (`node --test`), and
  `validate` also dry-runs the wrangler build.
- The `schedule` trigger and the "Anyone online?" job are gone from
  `.github/workflows/server.yml`.

## Unreleased: pinned pre-prune backups (2026-11-20)

- **Every pre-prune snapshot stays pinned** (`PRUNE_KEEP_SNAPSHOTS=0`) until an
  admin has checked the pruned world in game and runs `server unpin <id>`.
  Before, only the newest 3 kept the tag.

## Unreleased: backup commands, restores, rollback (2026-11-20)

- **Read-only backup commands from the laptop**, no VPS needed (Docker and the
  Age key are enough):
  - `server backups [--vault]` lists the `mc-backup-worker` snapshots with
    their dates and tags.
  - `server check [percent] [--vault]` runs `scripts/test-backup.sh` here,
    without a lock, so it writes nothing and never blocks the VPS's backups.
  - `server drill [id]` restores a read-only local copy from the vault bucket,
    waits for the game's health check, and stops it again.
- **`server restore <id>`** (admins, laptop only; not in the GitHub workflow).
  With the VPS running it asks, takes a verified safety backup tagged
  `pre-restore`, then runs `scripts/restore.sh world <id>` under the deploy
  lock, with the backup container stopped and recreated. With nothing running
  it starts a read-only local copy of `<id>` instead.
- **`server restore <id> --region <overworld|nether|end> <x> <z> [radius]`**
  restores only the region files around a block position (region =
  floor(block / 512); `scripts/regions.py`), with the same safety backup.
- **`server rollback`** restores the newest safety backup. It lives in R2, so
  after the VPS was deleted it starts the VPS from it.
- **Restores only use VPS snapshots, also for explicit IDs.** restic ignores
  `--host` for an explicit snapshot ID, so `restore.sh` and `deploy.sh` now
  resolve IDs against the `mc-backup-worker` list (`snapshots.py --find`) and
  refuse other hosts' snapshots and ambiguous prefixes. `deploy.sh` accepts
  `RESTORE=<snapshot-id>`. `scripts/lib.sh` restic can read the vault
  (`RESTIC_SOURCE=vault`) and works with decrypted credentials instead of
  `.env`.
- **Retention keeps `pre-restore` snapshots** (newest 3 keep the tag).
- **`scripts/pin_mods.py`** pins `MODRINTH_PROJECTS` to Modrinth version IDs,
  run from the laptop. The mods are not pinned yet: this session could not
  reach Modrinth.
- **Renovate:** `dependencyDashboard` uses the object form (Renovate 44 asked
  for the migration).
- Tests: `tests/test_server.py` (new commands), `test_regions.py`,
  `test_pin_mods.py`, plus `test_restore.py`, `test_deploy.py`,
  `test_snapshots.py` for ID resolution and the vault. None of it was run
  against a real server yet.

## Unreleased: start from GitHub, idle auto-stop (2026-11-19)

- **Start and stop from GitHub.** `.github/workflows/server.yml` runs
  `bin/server start vps` or `stop` on a runner ("Run workflow"), for anyone
  with write access. One run at a time. Details: docs/auto-stop.md.
- **Idle auto-stop.** Every 15 minutes `scripts/idle_check.py` reads the
  player count with a server list ping (no secrets). After 2 hours with nobody
  online (Carpet bots count), or 7 days of uptime, the workflow runs
  `bin/server stop`. Tests: `tests/test_idle.py`.
- **A CI-only Age key** is the second recipient in `.sops.yaml`. It lives only
  in the `prod` environment, which only `main` may use, and `main` accepts
  updates from admins only. Tailscale access uses GitHub OIDC, so no Tailscale
  secret is stored.
- **GitHub settings:**
  - Renovate automerges digest and patch updates into `dev` after CI passes.
  - Merged pull-request branches are deleted.
  - Secret scanning with push protection and Dependabot alerts are on.
  - Actions' token is read-only by default.
  - Fork pull requests need approval.
  - `dev` can't be deleted or force-pushed.

## Unreleased: script cleanups (2026-11-19)

No behaviour changes.

- **One way to decrypt.** `bin/server` runs everything that needs secrets
  through one helper, `secrets infra|app|all <hidden command>`, which re-runs
  `bin/server` under `sops exec-env`. It replaces the hand-quoted nested
  `sops exec-env` calls (tofu, tofu init, `_forget-device`, `_vault-copy`,
  `_pause-alerts`).
- **Shared constants once.** `bin/server` sources `scripts/lib.sh`, so
  `WORLD_HOST` (and the pinned images) are defined in one place.
- **Snapshot parsing in Python.** The inline `python3 -c` that orders restic
  snapshots moved to `scripts/snapshots.py`, with unit tests
  (`tests/test_snapshots.py`).
- **One restore script.** `scripts/restore-backup.sh`, `restore-regions.sh` and
  `rollback-backup.sh` are now `scripts/restore.sh world|regions|rollback`, with
  mocked tests (`tests/test_restore.py`).

## Unreleased: backup alerts and Renovate (2026-11-19)

- **Backup alerts.** After every backup, the backup container pings the
  healthchecks.io check in `BACKUP_PING_URL`. The ping carries the exit status
  and the log, so a failure alerts at once. A day without a ping alerts too.
  `server stop` pauses the check through the API (`HEALTHCHECKS_API_KEY`, which
  goes to curl on stdin). Nothing is sent until both are set. The hook was tested
  in the pinned backup image against a local listener.
- **Renovate** (`renovate.json`) opens weekly PRs against `dev` for the pinned
  images (compose.yml and scripts/lib.sh, grouped where they repeat), CI actions,
  devenv and the OpenTofu provider lock. Validated, and a local dry run found
  every dependency.

## Unreleased: hardening (2026-11-19)

- **Least-privilege Cloudflare tokens.** DNS, OpenTofu state, VPS (backups and
  world.zip) and vault each have their own token, and each was tested against
  every bucket. The OpenTofu state moved to its own bucket, with state locking.
- **Vault.** After each VPS stop, the laptop copies the backup repository into
  `cactuz-mc-vault`, whose bucket lock rules refuse deletes for 30 days. The VPS
  has no key for it. Verified: complete copy, restic opens it, delete refused.
- **Integrity check.** `stop` runs `restic check --read-data-subset 2%` before
  deleting the VPS, and aborts if it fails.
- **Pinned versions.** All images are pinned by tag and digest (`compose.yml`,
  `scripts/lib.sh`); so are CI's actions (commit SHAs) and devenv (v2.4.0).
- **Scripts.** All of them share `scripts/lib.sh`, pass secrets by name
  (`-e NAME`), never on the command line, and pass ShellCheck.
- **Cloud-init.** Docker and Tailscale install from their signed apt
  repositories with embedded keys (`infra/keys/`) instead of `curl | sh`, and
  SOPS is checksum-verified for amd64 and arm64.

## Unreleased: public world download (2026-11-19)

- `bin/server stop` on the VPS publishes `world.zip`, without `players/`, to a
  separate public R2 bucket served at `world.cactuz.dev`. It runs after the
  verified final backup, with the game stopped. A failure only warns, and nothing
  is published until `PUBLIC_WORLD_BUCKET` is set.

## Unreleased: read-only local copies and chunk pruning (2026-11-19)

- Only the VPS writes to R2. The backup service is in the Compose profile
  `backup`, which `deploy.sh` enables only with `BACKUPS=1` (set by `start vps`).
  A local `stop` takes no backup. Restores read R2 with `--no-lock` and only
  consider snapshots from the restic host `mc-backup-worker` (now set explicitly
  with `RESTIC_HOST`).
- New `server prune [--dry-run]`. It backs up, tags the snapshot `pre-prune`,
  stops the game, deletes unused chunks with MCA Selector 2.9 (headless,
  checksummed) and restarts the game. The keep rules are time spent, recent
  saves, player and respawn positions, `prune/protect.txt` and a buffer ring.
  There is a refusal guard, and every dimension is planned before any is changed.
- Optional automatic pruning on `stop` every `AUTO_PRUNE_DAYS` days (off by default).
- `scripts/restore-regions.sh` restores single region files, to undo a prune in
  one area. Retention keeps `pre-prune` snapshots; the newest 3 keep the tag.
- The End's main island (from the original seed) and the void around it are
  protected: pruned chunks would regenerate from the current seed.
- Only chunks MCA Selector read and matched as failing every rule are deleted;
  unreadable chunks are kept.
- Verified on a local copy of the real world: start local restored with no
  backup container; a dry run; a real prune (region files went from 3.1 GB to
  0.45 GB); a healthy restart; stop. R2 was unchanged afterwards (same latest
  snapshot, no locks). On a fresh VPS: the backup service ran, a dry run
  gave the same counts, and stop verified its backup and deleted the VPS. The real
  VPS prune (tagging, stop, prune, restart) is covered by mocked tests only, so it
  doesn't change the real world before you have reviewed it.
- `bin/server` waits up to 2 minutes for restic locks, and shows "unknown"
  instead of a traceback when restic fails.

## Unreleased: fresh-host fixes, ARM64 and verified round trips (2026-11-19)

- Fresh VPS: cloud-init installs Docker before Tailscale. Tailscale SSH sessions
  only get the groups that existed when tailscaled started.
- `start vps` waits for cloud-init in its own session. It restores whenever the
  VPS has no world, and `deploy.sh` refuses to start without a world unless
  `NEW_WORLD=1`.
- ARM64 hosts (Apple Silicon under OrbStack) use Aikar's JVM flags. MeowIce's
  flags crash Temurin 25's C2 compiler there.
- Ported the `asynclogger` mod from the old `main`. CI actions bumped
  (checkout v7, cachix-action v17).
- Deleted the unused GitHub `mc-prod` environment and all of its secrets and
  variables. GitHub now holds no secrets for this repo.
- Verified live: VPS stop → fresh VPS restore, and VPS stop → local
  (OrbStack) restore → local stop. Each stop saved a backup to R2 and verified it.

## Unreleased: simplified to the game and its backups (2026-11-19)

- Removed the monitoring stack (Grafana, Prometheus, Loki, Alloy), Arcane,
  the `bin/smp` local-core experiment, `archive/`, `.env.example` and the
  Loki migration guard. All of them are in Git history.
- Compose runs only `minecraft-service` and `backup`. With no management
  ports left, deploys no longer need the Tailscale IP.
- Infra: the firewall and UFW allow only the game, voice and webcam ports;
  no exit node; fewer host packages; the unused `http` provider is gone.
- `bin/server stop` also deletes the old Tailscale device, so the next VPS
  keeps the `mc-prod` name.
- Rotated the Cloudflare token and the R2 secret derived from it.

## Unreleased — 2026-11-19 (branch `feat/server-lifecycle-devenv`)

### One start/stop command
- `bin/server start local|vps`, `stop`, `status`, `tofu <args>`, run from the laptop.
- There is one world, and it lives in R2 between runs. `stop` takes a backup and
  shuts down only after a snapshot newer than the request is verified. On the
  VPS it then logs out of Tailscale and runs `tofu destroy`, so an idle server
  costs nothing. `start` restores the latest snapshot before any container starts.
- `scripts/deploy.sh`: `RESTORE=latest` (the old world is kept in
  `data/minecraft.previous`), `NEW_WORLD=1` required when R2 has no snapshots,
  and `TS_IP=127.0.0.1` for local runs.
- The world runs in only one place: `start` refuses while it runs elsewhere.
- The Tailscale auth key is ephemeral, so each new VPS gets the `mc-prod` name again.

### CI and tooling
- Removed `.github/workflows/deploy.yml`. Pushing to `main` no longer creates or changes servers.
- `devenv.nix` + `devenv.lock` are the single source of tool versions, on the
  laptop and in CI. CI installs Nix and runs `devenv test`: commit hooks
  (ShellCheck, actionlint, nixfmt, `tofu fmt`) plus `validate` (tests, lint,
  tofu validate, Alloy/Loki config checks).
- `.envrc` now only loads devenv; it no longer exports cloud credentials into every shell.

### Secrets
- Every secret is SOPS/Age-encrypted in `secrets/`:
  - `infra.enc.env` holds the OpenTofu `TF_VAR_*` settings, the state-backend
    keys and the backend bucket/endpoint. These were previously in
    `infra/local.auto.tfvars`, `infra/.env` and `infra/backend.conf`.
  - `app.enc.env` holds the Compose settings (renamed from `secrets.enc.env`).
- Infra secrets are decrypted with `sops exec-env` into each tofu process only.
  GitHub needs no secrets, and the VPS never stores the Age key.

### Housekeeping
- Archived `docs/production-readiness-review.md`, `scripts/backup_and_clean.sh`
  and `.geminiignore` (later removed with `archive/`).
- `.devenv/` is no longer tracked.
