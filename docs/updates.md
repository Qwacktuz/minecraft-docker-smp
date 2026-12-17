# Mods, versions and updates

Everything the server runs is pinned to an exact version, so every start gets
the same files. Most pins update themselves through pull requests against
`dev`; a few are bumped by hand. Nothing goes live until `dev` reaches `main`
and the server next starts or redeploys.

## Where each version comes from

| What | Pinned in | Source | Who updates it |
|---|---|---|---|
| Mods and datapacks | `MODRINTH_PROJECTS` in `compose.yml` (`slug:versionID # number`) | Modrinth | `scripts/pin_mods.py`; weekly PR from `.github/workflows/mods.yml` |
| Fabric loader | `FABRIC_LOADER_VERSION` in `compose.yml` | meta.fabricmc.net | `pin_mods.py`, with the mods |
| Minecraft | `VERSION` in `compose.yml` | Mojang's version list | `scripts/new_version.py`; PR from `.github/workflows/version.yml` once settled ([below](#a-new-minecraft-version)) |
| Docker images | `compose.yml`, `scripts/lib.sh` (`image:tag@sha256:digest`) | Docker Hub | Renovate PRs |
| GitHub Actions | `.github/workflows/*.yml` (commit SHA, tag in a comment) | the action's releases | Renovate PRs |
| OpenTofu providers | `infra/.terraform.lock.hcl` | the provider registry | Renovate PRs |
| Tools (OpenTofu, Python, SOPS…) | `devenv.lock` | nixpkgs | by hand: `devenv update` |
| MCA Selector (pruning) | `MCASELECTOR_VERSION` and `MCASELECTOR_SHA256` in `scripts/prune.sh` | its GitHub releases | by hand |
| SOPS on the VPS | version and checksums in `infra/cloud-init.yaml` | the SOPS GitHub release's checksums file | by hand |

You never tag anything yourself, and you never look up a Modrinth version ID or
a Docker digest by hand unless a tool can't. If you need one:

- **A Modrinth version ID** is the 8-character ID in a version page's URL
  (`modrinth.com/mod/<slug>/version/<id>`). `pin_mods.py` finds it for you.
- **A Docker digest:** `docker buildx imagetools inspect <image>:<tag>` and
  copy the `Digest:` line (the multi-arch index). Change tag and digest together.
- **A jar's SHA-256:** `shasum -a 256 <file>.jar`.

## Add a mod

1. Find its slug: the last part of `modrinth.com/mod/<slug>`.
2. Add a line under `MODRINTH_PROJECTS` in `compose.yml` with only the slug,
   e.g. `appleskin`. A datapack takes a `datapack:` prefix.
3. Pin it. This writes the version ID and number. It takes the newest release
   for the game version; if the mod has none, the newest beta; if none, the
   newest alpha. A beta or alpha pin gets `[beta]`/`[alpha]` in its comment,
   and moves to a release by itself once one exists:

   ```bash
   python3 scripts/pin_mods.py --write
   ```

4. If it warns that a required dependency isn't listed, add that slug too and
   run it again. The image would download it unpinned otherwise. A note that a
   mod is client-only means it may do nothing on a server; add
   `(works on the server)` to its comment if you know better.
5. Boot it on a throwaway world, then on a copy of the real one:

   ```bash
   scripts/smoke-test.sh 'rcon:list'
   ```

   ```bash
   server start local
   ```

6. Commit to `dev`, merge into `main`, then redeploy (`server start vps`, or
   Start/Redeploy on the admin page).

An unpinned slug does boot (the image fetches the newest release), which is
fine for a quick try. Pin before you commit.

**Removing a mod:** delete or comment out its line; `REMOVE_OLD_MODS` deletes
the jar at the next start. Blocks, items and entities the mod added are gone
from the world for good, so note a snapshot ID (`server backups`) first and
test with `server start local`.

## The weekly mod PR

Every Monday `mods.yml` runs `pin_mods.py --write` on `dev` and opens (or
refreshes) one PR from `mods/update` into `dev`. It is never merged
automatically. Before merging, read its warnings, then check out the branch and
run `scripts/smoke-test.sh` and `server start local`. Alpha mods and loader
bumps are the usual cause when something breaks. A `note: <slug>: now beta`
(or `now release`) means a mod changed kind; an `error:` means a mod has no
build at all for the game version, and fails the job.

Run the same thing by hand at any time: `python3 scripts/pin_mods.py` prints
what would change, `--write` applies it.

## A new Minecraft version

A world can't be downgraded once a newer version has opened it. So this is
automated up to a PR, and the last step, the switch, is yours.

### How it works

Every Monday, after the mod PR, `.github/workflows/version.yml` runs
`scripts/new_version.py` on `dev`. It takes the newest Minecraft release
newer than `VERSION` and answers with one state:

| State | Means | What appears |
|---|---|---|
| `current` | `VERSION` is the newest release | nothing (an open tracking issue is closed) |
| `waiting` | The release hasn't settled (below) | an issue *Minecraft 26.4: waiting* |
| `blocked` | Settled, but something isn't ready | the same issue, *…: blocked* |
| `ready` | Nothing blocks | a PR *feat(minecraft): move to 26.4.1* from `version/update` into `dev`; the issue closes with a link to it |

There is at most one issue (label `minecraft-version`) and one PR. Each run
rewrites them, so they always show the latest state. Nothing merges by
itself.

**Settled** means it waits for the hotfix: a release is held until it's
7 days old, and until no pre-release or release candidate of a hotfix for it
(26.4.1-rc-4 for 26.4) has come out for 7 days. If 26.4.1 then comes out, it
becomes the target and gets its own 7 days. Snapshots of the next drop
(26w50a, 27.1-pre-1) don't hold anything back.

**The checks**, shown as a table in the issue or PR:

| Check | Blocks? | What it looks at |
|---|---|---|
| Mojang | waits | the release date and hotfix candidates, as above |
| Java | yes | the Java version the release needs, against the image's `-javaNN` tag ([A new Java version](#a-new-java-version)) |
| Mods | yes | `pin_mods.py --game-version <new>`: every active mod needs a build (release, else beta, else alpha), and the Fabric loader a stable version |
| VanillaTweaks | yes, if a pack is missing | every pack in the share code exists for the new version |
| MCA Selector | no, ⚠️ only | its newest release and whether its notes mention the version; only pruning uses it |

A beta or alpha fallback is listed under *Notes* and doesn't block. Neither
do commented-out mods: they're skipped, and the report lists any that have a
build for the new version, to uncomment if you want them.

The checks run while waiting too, so the issue says early what will still be
missing.

**The VanillaTweaks share code** is tied to one game version (`fBtCTb` was
made for 26.3). A new drop (26.4, 27.1) needs a new code with the same packs,
which only the website makes: the PR's checklist names the packs. A hotfix
(26.4.1) uses its drop's packs, so its code stays.

### Run it by hand

On GitHub: **Actions → Minecraft version → Run workflow** (branch `main`).
Both fields are optional:

- **game_version** moves to that release now, skipping the wait but not the
  checks. Use it to upgrade early, or to pick a release that isn't the newest.
- **settle_days** sets the wait (default 7).

The result is the same issue or PR, and the run's summary page shows the
report. To read it without GitHub (it changes nothing without `--write`):

```bash
python3 scripts/new_version.py
```

### When the PR appears

Its checklist, in order:

1. If listed: make the new VanillaTweaks share code on vanillatweaks.net with
   the packs it names, put it in `VANILLATWEAKS_SHARECODE` on `version/update`,
   commit and push.
2. Note the newest snapshot, the rollback point:

   ```bash
   server backups
   ```

3. Check out the branch and boot it on a throwaway world:

   ```bash
   git fetch origin version/update && git checkout version/update
   ```

   ```bash
   scripts/smoke-test.sh 'rcon:list'
   ```

4. Convert a read-only copy of the real world, join it with the new client
   and look around:

   ```bash
   server start local
   ```

   ```bash
   server stop local
   ```

5. Optionally, on the real server type (`server start staging`, then
   `server stop staging`).
6. Tell the players the version, and that client mods such as Simple Voice
   Chat need updating too.
7. Merge into `dev`, then `dev` into `main`, and start the server. The world
   converts at the first start; the hourly backups save the new version from
   then on. The next run finds nothing newer and closes the issue.

Collaborators can do step 3 themselves; it needs Docker and no secrets.
Step 4 needs the SOPS key. They can try the published `world.zip` by hand.

**To go back:** revert the merge on `main`, then `server restore <id>` with
the snapshot from step 2. Everything played since the upgrade is lost.

**The mod PR in the meantime:** `mods.yml` keeps pinning for the old version,
and both PRs change the same lines. Merge one, and the other is rebuilt from
`dev` on its next run (or run it by hand). If a newer release comes out while
the PR is open, the PR stays as it is and the issue tracks the newer one:
merge the PR, or close it and wait.

### By hand, without the workflow

Set `VERSION` in `compose.yml` on a branch from `dev`, then
`python3 scripts/pin_mods.py` for a dry run. An
`error: <slug>: no fabric version at all … for 26.4` means that mod has no
build yet: comment the line out (it keeps its old pin, which won't load).
Then `python3 scripts/pin_mods.py --write` pins the rest and the Fabric
loader. Check the Java version, VanillaTweaks and MCA Selector as above
(`MCASELECTOR_VERSION` and `MCASELECTOR_SHA256` in `scripts/prune.sh`
change together), then follow steps 2 to 7.

A mod commented out this way stays out: the weekly runs skip it. Run
`python3 scripts/pin_mods.py` again every week or so, then uncomment it and
`--write` once it has a build.

## A new Java version

Renovate is limited to Java 25: the `itzg/minecraft-server` tags on the
`-java25` line and `eclipse-temurin` below 26 (`renovate.json`). To move:

1. Change the image tag in `compose.yml` to the `-java26` (or newer) line and
   its digest.
2. Change `JAVA_IMAGE` in `scripts/lib.sh` (used by MCA Selector).
3. Update the `itzg/minecraft-server` versioning regex and the
   `eclipse-temurin` `allowedVersions` in `renovate.json`.
4. Test as for a new Minecraft version.

## Images and everything else Renovate does

Renovate checks every Monday morning and opens PRs against `dev`. Digest and
patch updates merge themselves once CI passes; you merge minor and major ones.
The Dependency Dashboard issue lists what's pending. After an image update,
nothing else is needed: the next start pulls the new image (a few seconds
slower until the next weekly `mc-base` image build).

TypeScript in `web/` is held below 7 (`allowedVersions` in `renovate.json`):
TypeScript 7 drops the JavaScript compiler API that SvelteKit and
svelte-check use, and SvelteKit stops with `typescript_compiler_api_missing`.
To check whether they support it yet:

```bash
npm view @sveltejs/kit peerDependencies.typescript
```

```bash
npm view svelte-check peerDependencies.typescript
```

When both accept `^7`, remove the rule; Renovate then opens the PR again.
