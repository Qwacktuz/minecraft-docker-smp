# Minecraft SMP

**Admins:** what to run for each task or problem is in
[docs/runbook.md](docs/runbook.md).

A Fabric Minecraft server in Docker Compose. The world is backed up with Restic
to Cloudflare R2. It runs either on your laptop or on a Hetzner VPS created on
demand with OpenTofu, which is deleted again when you stop it.

## Start and stop

One command, run from your laptop, decides where the world runs:

```bash
server start vps         # create the Hetzner VPS and run there: mc.cactuz.dev
server start local       # a read-only copy on this machine: localhost:25565
server stop              # VPS: final backup to R2, shut down, delete the VPS
server stop local        # only the local copy (needed when the VPS runs too)
server status            # where is it running, and when was the last backup?
server prune --dry-run   # which unused chunks would pruning delete?
server prune             # back up, then delete unused chunks on the VPS
server vault             # copy the newest backup into the vault bucket, trim the rest
server start staging     # a throwaway test VPS (mc-staging) from the newest backup
server stop staging      # delete it again (nothing is backed up)
server tofu plan         # run OpenTofu by hand with the encrypted credentials
server watchdog          # deploy the idle auto-stop Worker (watchdog/)
server web               # deploy the web app (web/) to smp.cactuz.dev
```

**Testing beside the live server:** `server start local` works while the VPS
runs. It restores the VPS's newest backup and runs this checkout (e.g. `dev`),
so you can try mods or config offline while players stay on `main`. Nothing
done locally reaches R2. `server start vps` from the laptop asks first when
HEAD isn't on `main`; the GitHub "Run workflow" button always deploys `main`.

**Testing on real hardware:** `server start staging` creates a second VPS,
`mc-staging`, and restores the newest backup on it, to try a commit on the same
kind of machine players use (e.g. a new game version). It has its own OpenTofu
state, firewall and SSH key, no DNS, no backups (read-only toward R2), and
publishes nothing: no world.zip, map, web status, vault copy or Discord post.
The commit must be pushed but needn't be on `main`. `server stop staging`
deletes it. It costs the server type's hourly price while it exists. Details and
start-time measurements: [docs/performance.md](docs/performance.md#staging).

Backups, from the laptop with no VPS needed (read-only):

```bash
server backups [--vault]          # list the snapshots: ID, time, tags
server check [percent] [--vault]  # restic integrity check, reading 5% of the data
server drill [id]                 # restore a local copy from the vault, start it, stop it
```

Restores, for admins on the laptop (never from GitHub):

```bash
server restore <id>              # VPS: safety backup, then restore <id>; else a local read-only copy
server restore <id> --region overworld <x> <z> [radius]   # only the region files around x, z
server rollback                  # restore the safety backup (starts the VPS if it's off)
```

(`server` is `bin/server`, on PATH inside the devenv shell.)

**From GitHub, without the laptop:** anyone with write access can start or stop
the VPS under **Actions** → **Server** → **Run workflow**. It runs the same
`bin/server` on a GitHub runner. The VPS also **stops itself when idle**: after
2 hours with nobody online (Carpet bots count as players), or after 14 days at
most. A Cloudflare Worker (`watchdog/`) checks every 5 minutes and presses the
stop button. Setup and how the runner gets its access: [docs/auto-stop.md](docs/auto-stop.md).

**There is one world, it lives in R2, and only the VPS writes to it.** On the VPS,
`stop` takes a backup and only shuts down once a snapshot newer than the stop
request appears in R2. Otherwise it aborts and leaves the server running. `start`
restores the newest VPS snapshot; the previous local data is kept in
`data/minecraft.previous`. The world runs in one place at a time: `start` refuses
while it runs elsewhere. Running `start` again where it already runs just
redeploys, without a restore. A brand-new world needs `NEW_WORLD=1` when R2 has
no snapshots.

**A local copy is read-only.** `start local` restores the newest VPS snapshot but
runs no backup service, reads R2 without writing lock files, and `stop` just shuts
it down. Whatever you do locally is never uploaded and is replaced by the next
restore. Restores only consider snapshots from the VPS backup host
(`mc-backup-worker`), so nothing else in the repository can become "latest".

**A web page:** **https://smp.cactuz.dev** shows whether the server is up, who's
online, what it runs on, when it will stop itself, and links to the map and the
world download. `/leaderboard` ranks players by playtime, distance, blocks
placed and mined, kills and deaths. Admins sign in at `/admin` (Cloudflare Access) to start or stop
it, follow the run step by step, and see the hardware, this month's hours and
cost, the backups and the whitelist. It runs the same GitHub workflow as the
button above. Setup and local development: [docs/web.md](docs/web.md).

**Discord:** starts, stops, failures and auto-stops can post to a channel
through a webhook: [docs/notifications.md](docs/notifications.md). A `/mc`
slash command lets everyone check the status and leaderboard, a starter role
start the server, and admins stop it: [docs/discord-bot.md](docs/discord-bot.md).

**A web map.** BlueMap renders the world while the VPS runs, and every VPS
`stop` publishes it as static files to **https://world.cactuz.dev/map/**, so the
map stays online while the server is off. The next `start vps` pulls it back,
so only changed chunks are rendered again. Details: [docs/map.md](docs/map.md).

**Grief logs.** [Ledger](https://modrinth.com/mod/ledger) records block changes,
container use and kills in `world/ledger.sqlite` (in the backups, not in
`world.zip`) and keeps 90 days (`config/ledger.toml`). Ops look things up and
roll back in game, e.g. `/lg i` (inspect blocks by clicking), `/lg search
player:Name range:20 after:2d`, `/lg rollback range:20 before:1h`.

**Anti-xray.** [AntiXray](https://modrinth.com/mod/anti-xray) sends fake ores
in place of hidden ones, so x-ray clients see noise. Why, what it costs and
how to undo it: [docs/antixray.md](docs/antixray.md).

**Pruning** deletes chunks nobody spent time in, while keeping builds, player
homes, recent activity and a buffer around them. It can also run automatically
every month on `stop`. Rules, dry runs and rollbacks: [docs/pruning.md](docs/pruning.md).

**A public world download.** Every VPS `stop` also uploads the world as
**https://world.cactuz.dev/world.zip**, after the final backup and with the game
stopped. It has no player data (inventories, positions, stats) and no Ledger
logs, so anyone can take a copy to test redstone in singleplayer or on their own
server; the zip's README.txt explains how. It lives in its own public bucket (`PUBLIC_WORLD_BUCKET` in
`app.enc.env`), separate from the private backups. If the upload fails, `stop`
only warns. It updates at each stop, not while the server runs.

Deleting the VPS removes the server, firewall, DNS records and Tailscale device.
The R2 backups and the OpenTofu state are separate and are never deleted.
`start vps` deploys the current commit from GitHub, so push it first.

**Outside devenv you need:** a running Docker daemon (OrbStack or Docker Desktop),
the Tailscale app (on Windows: the Tailscale client inside WSL), and your Age key in `SOPS_AGE_KEY_FILE` (default
`~/.config/sops/age/keys.txt`).

## What runs

`compose.yml` has two services:

- **`minecraft-service`**: Fabric 26.3 with online authentication, an enforced
  whitelist, and the mod list in `MODRINTH_PROJECTS`. Public ports: game 25565/tcp,
  Simple Voice Chat 24454/udp, webcam 25454/udp. RCON is not published.
  On ARM64 hosts (e.g. Apple Silicon) `deploy.sh` uses Aikar's JVM flags instead
  of MeowIce's, which crash the JVM there.
- **`backup`**: `itzg/mc-backup` with Restic, VPS only (Compose profile `backup`).
  It backs up hourly, pausing when no players are online, and applies snapshot
  retention. Snapshots tagged `pre-prune` (before a prune) and `pre-restore` (the
  safety backup before `server restore`) are kept for rollbacks. Pre-prune
  snapshots stay pinned until you run `server unpin <id>`.

The world is in `data/minecraft` (gitignored). On the VPS, the app lives in `~/app`.
Restores, rollbacks, drills and recovery by hand: [docs/backup.md](docs/backup.md).

**On Cloudflare.** Cloudflare Workers are small JavaScript programs that
Cloudflare runs on its own machines, started by a web request or a timer (a
cron trigger), with no server to keep running. They can use Cloudflare's
storage: KV (a small key-value store) and R2 (S3-like buckets). Two Workers
belong to this project, both on the free plan. Neither runs the game or touches
the world; each can only start the GitHub Server workflow:

| Worker | Runs | Does |
|---|---|---|
| `mc-idle-watchdog` (`watchdog/`, `server watchdog`) | every 5 minutes | pings the game; after 2 idle hours or 14 days up it starts the Server workflow with `stop`; counts VPS hours per month in KV; posts auto-stops to Discord ([docs/auto-stop.md](docs/auto-stop.md)) |
| `mc-smp-web` (`web/`, `server web`) | on each request to smp.cactuz.dev | the status page, leaderboard and `/admin` with Start/Stop ([docs/web.md](docs/web.md)) |

The rest of Cloudflare here isn't a Worker: DNS for `mc.cactuz.dev`, the R2
buckets (backups, vault, public world and map, the web app's data, the OpenTofu
state) and Cloudflare Access in front of `/admin`. If the Workers are down the
server still starts and stops from the laptop or GitHub, but nothing stops an
idle VPS.

Useful commands from the app directory:

```bash
docker compose logs -f minecraft-service
docker compose exec minecraft-service rcon-cli
docker compose exec backup backup now
docker compose exec backup restic snapshots
```

## Backups and their safety net

On the VPS, `stop` does these in order, and stops at any failure with the VPS still running:
1. Takes a backup.
2. Checks it reached R2.
3. Runs `restic check` on 2% of the data. The VPS disk is the only other copy of
   the world, so it isn't deleted while the backups look damaged.
4. Shuts down and publishes `world.zip`, the web app's backup list and
   whitelist, and the web map. A failed upload only warns.
5. Deletes the VPS.
6. Copies the newest backup into the **vault** bucket from your laptop (or the
   GitHub runner), then trims the vault. That needs `restic` and `rclone`, which
   devenv provides.

The vault is a second, minimal copy: the newest snapshot, plus what R2's bucket
lock still protects (snapshots copied in the last 30 days). The lock refuses
deletes for 30 days, and the VPS has no key for the vault, so even a compromised
server or a leaked VPS key can't destroy it. Run it again any time with
`server vault`. What it keeps, how to make it smaller, and restoring from it:
[docs/backup.md](docs/backup.md#the-vault).

## Secrets

Everything is SOPS/Age-encrypted in `secrets/`: `infra.enc.env` (laptop and the
GitHub `Server` workflow: OpenTofu, the state bucket, the vault, the Workers'
deploy tokens) and `app.enc.env` (Compose, the VPS backups and uploads). Edit them with `sops secrets/<file>`.
Two Age keys can decrypt them (`.sops.yaml`): yours, and a CI-only key whose one
copy is the `SOPS_AGE_KEY` secret of the `prod` environment, which only `main`
can use. The validate workflow needs no secrets. Each Cloudflare token reaches
only its own buckets: [infra/README.md](infra/README.md#cloudflare-tokens-and-buckets).

## Alerts and updates

**Backup alerts** come from a [healthchecks.io](https://healthchecks.io) check:
- **After every backup**, the backup container pings the check. A failed backup
  alerts at once, with the restic log attached.
- **No successful backup for a day while the server runs** also alerts. That
  catches a stuck backup container, or a VPS left running idle.
- **`server stop`** pauses the check, and the first backup after the next start
  resumes it.

Set it up once:
1. Create a check with period 1 day and grace 6 hours.
2. Put its UUID ping URL into `app.enc.env` as `BACKUP_PING_URL`.
3. Put a project API key into `infra.enc.env` as `HEALTHCHECKS_API_KEY`; it's used
   only for pausing.

Without them, nothing is sent.

**Updates.** Every image is pinned to a version plus digest (`compose.yml`,
`scripts/lib.sh`), and so are CI's actions, devenv and the OpenTofu providers.
[Renovate](https://github.com/apps/renovate) (`renovate.json`) checks them every
Monday morning:
1. It opens a pull request against `dev` for each update. CI tests it.
2. Digest and patch updates merge themselves once CI passes. Renovate merges
   them itself (`platformAutomerge: false`), because `dev` has no required
   checks. You merge minor and major updates.
3. They go live once `dev` is pushed to `main` and the server next starts.

The Dependency Dashboard issue lists everything pending. Not covered:
- `devenv.lock`: run `devenv update`.
- The SOPS version and checksums in `infra/cloud-init.yaml`.
- MCA Selector in `scripts/prune.sh`.
- The mods in `MODRINTH_PROJECTS` and the Fabric loader: pinned to Modrinth
  version IDs and a loader version. `.github/workflows/mods.yml` runs
  `scripts/pin_mods.py --write` every Monday and opens one PR against `dev`
  (never automerged). Run it by hand with `python3 scripts/pin_mods.py`
  (`--write` to apply).
- The game version (`VERSION` in compose.yml): `.github/workflows/version.yml`
  checks every Monday with `scripts/new_version.py`. Once a newer release has
  settled (a week with no hotfix in testing) and every mod has a build, it
  opens one PR against `dev` (never automerged: the world converts); until
  then one issue says what it waits for.
- The Java line.

Bump those by hand. Adding a mod, a new Minecraft or Java version step by
step, and where every version and digest comes from:
[docs/updates.md](docs/updates.md).

## Development environment

`devenv.nix` is the single source of tool versions, pinned in `devenv.lock`:
OpenTofu, Python, the Docker CLI with Compose, SOPS, Age, ShellCheck, actionlint,
curl and jq. Install [devenv](https://devenv.sh/getting-started/), then either run
`direnv allow` once (the shell loads on `cd`) or use `devenv shell`.

```bash
validate             # every check: tests, lint, tofu validate
devenv test          # git hooks + validate in a fresh shell; this is what CI runs
devenv update        # bump the pinned tool versions (commit devenv.lock)
```

Commits run ShellCheck, actionlint, nixfmt and `tofu fmt` hooks. CI runs
`devenv test` on every push and pull request and never touches a server. The
tests use mocks and dummy credentials.

### Windows (WSL2)

devenv needs Nix, which doesn't run on Windows itself, so use it inside WSL2.
Everything above then works unchanged.

1. In an admin PowerShell, run `wsl --install` (Ubuntu), reboot, and create
   your Linux user.
2. In Ubuntu, install Nix and devenv:
   ```bash
   sh <(curl -L https://nixos.org/nix/install) --daemon
   nix profile install nixpkgs#devenv
   ```
   Optionally add direnv: `nix profile install nixpkgs#direnv`, then
   `echo 'eval "$(direnv hook bash)"' >> ~/.bashrc`.
3. **Docker:** Docker Desktop on Windows with *Settings → Resources → WSL
   integration → Ubuntu* turned on. It plays OrbStack's part.
4. **Tailscale inside WSL**, as its own tailnet device:
   `curl -fsSL https://tailscale.com/install.sh | sh`, then `sudo tailscale up`.
   MagicDNS through the Windows client is unreliable from WSL.
5. Put the Age key at `~/.config/sops/age/keys.txt`, and set up git and SSH in
   WSL.
6. Clone into the Linux home folder (`~`), not `/mnt/c/…`: the Windows drive is
   slow from WSL and loses the executable bits on the scripts. Then run
   `devenv shell` and `validate`.

WSL2 gets half the RAM by default. If `server start local` runs short, raise it
in `%UserProfile%\.wslconfig` (`[wsl2]`, then `memory=12GB`). For an editor, use
VS Code's WSL extension and run `code .` from inside the repo.

## Layout

- `bin/server`, `scripts/deploy.sh`: start/stop and deployment.
- `scripts/prune.sh`, `scripts/prune_plan.py`, `prune/`: chunk pruning and its rules.
- `scripts/publish-world.sh`, `scripts/world_zip.py`: the public `world.zip`.
- `scripts/publish-status.sh`: the backup list, whitelist, hardware and
  leaderboard for the web app (`backups.json`, `players.json`, `vps.json`,
  `leaderboard.json`; `scripts/web_status.py`, `scripts/leaderboard.py`).
- `web/`: the web app (SvelteKit on a Cloudflare Worker), `server web` deploys it.
- `watchdog/`: the idle auto-stop Worker; `watchdog/src/minecraft.js` is shared with `web/`.
- `scripts/publish-map.sh`, `config/bluemap/`: the public web map.
- `scripts/restore.sh` (`world`, `regions`, `rollback`) and
  `scripts/test-backup.sh`: backup tools, run on the app host by hand or by
  `server restore` / `server check`. They share `scripts/lib.sh` (pinned images,
  and restic with secrets passed by name, against R2 or the vault).
- `scripts/regions.py`: block coordinates to region files, for `restore --region`.
- `compose.yml`, `static/icon.png`: the game and its backups.
- `config/`: mod configs kept in Git; copied over the world's at every start
  ([config/README.md](config/README.md)).
- `scripts/smoke-test.sh`: boots the mod list and `config/` on a fresh,
  throwaway world (Docker and internet; not run by CI). Use it after changing
  mods, e.g. `scripts/smoke-test.sh 'rcon:list'`.
- `infra/`: Hetzner VPS, firewall, DNS, Tailscale bootstrap, cloud-init.
- `secrets/`: SOPS-encrypted settings.
- `tests/`: mocked lifecycle and configuration tests.

Removed configurations (monitoring stack, Arcane, the `bin/smp` experiment, the
old archive) are in Git history; see [CHANGELOG.md](CHANGELOG.md).
