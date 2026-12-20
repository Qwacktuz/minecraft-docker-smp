# The Discord bot (/mc)

A slash command in the SMP's Discord server. It presses the same buttons as
`/admin` and the GitHub "Run workflow" button, and it answers with the same
numbers as smp.cactuz.dev.

| Command | Who | What |
| --- | --- | --- |
| `/mc status` | everyone | Up or off, who's online, when it stops itself, the hardware |
| `/mc top [board]` | everyone | One leaderboard's top 10 (playtime by default) |
| `/mc start` | starter role, admins | Starts the VPS. The reply follows the run step by step until the server is up |
| `/mc stop` | admins | Asks for confirmation, then backs up and stops it. The reply follows the run |
| `/mc backups` | starter role, admins | The newest 5 backups, visible only to whoever asked |
| `/mc whitelist <name>` | everyone | Asks to whitelist a player: posts the request with **Approve** / **Deny** buttons that only admins can use, and pings the admin role |
| `/mc unwhitelist <name>` | admins | Takes a player off the whitelist |

**Admins** are members with Discord's Administrator permission, or with the
role in `DISCORD_ADMIN_ROLE_ID`. The **starter role** is `DISCORD_STARTER_ROLE_ID`.
Starting is safe to hand out: the VPS stops itself after 2 hours with nobody
online ([auto-stop.md](auto-stop.md)). Stopping kicks whoever is playing, so
only admins can do it. A start or stop is refused while another is running.

Public replies are embeds in the same colors as the webhook posts
([notifications.md](notifications.md)): `/mc status` shows players, uptime,
auto-stop time and hardware as fields; whitelist requests and decisions show
the player's head (from mc-heads.net, like the website). Replies only the
asker sees (refusals, the stop confirmation) and the admin ping stay plain
text: a ping has to be in the message text to notify anyone.

Messages from the webhook keep coming as before.
A start from Discord also gets its "🟢 The server is up" post.

## How it works

```
Discord ──POST /discord──► smp.cactuz.dev (web/ Worker)
                             ├─ checks Discord's Ed25519 signature, then the member's roles
                             ├─ status, leaderboard, backups: the same code as the web pages
                             ├─ start/stop: dispatches server.yml on main (like /admin)
                             └─ hands the reply to RunProgress ──► mc-idle-watchdog (Durable Object)
                                                                    polls GitHub every 10 s and
                                                                    edits the reply until the run ends
```

- It's an **interactions endpoint**, not a bot that stays connected. Discord
  POSTs each command to `https://smp.cactuz.dev/discord`, so there is no
  process to keep running, and it works while the VPS is off.
- **Auth.** The `/discord` path is not behind Cloudflare Access. Every request
  must carry Discord's signature, made with the application's key
  (`DISCORD_PUBLIC_KEY`), and is refused with 401 otherwise. Requests older than
  5 minutes are refused too. Who may start or stop is checked in the Worker
  for every command and button press (`web/src/lib/server/discord.ts`), not
  only in Discord's UI. Only the guild in `DISCORD_GUILD_ID` is served, and DMs are refused.
- **Run progress.** A Worker may only keep working about 30 seconds after it
  answers, and a start takes about 10 minutes. So the reply is handed to
  `RunProgress`, a Durable Object in the watchdog Worker
  (`watchdog/src/progress-do.js`). Its alarm checks the run every 10 seconds
  and edits the reply. Discord allows edits for 15 minutes; after 14 the
  reply links the run's log instead.
- The bot never holds a bot token at run time: replies use each interaction's
  own short-lived token. `DISCORD_BOT_TOKEN` is only used by `server web` to
  register the `/mc` command.

## Setting it up (once)

1. **Create the application.** https://discord.com/developers/applications → **New Application**
   (e.g. "Cactuz SMP").
   - From **General Information**, copy the **Application ID** and the **Public
     Key** into `web/wrangler.toml` (`DISCORD_APP_ID`, `DISCORD_PUBLIC_KEY`).
     Both are public.
   - From **Bot** → **Reset Token**, copy the token. It's a secret; add it to the
     infra secrets as `DISCORD_BOT_TOKEN`:

     ```bash
     sops secrets/infra.enc.env
     ```

2. **Invite it.** In **Installation**, keep only **Guild Install**, with the scope
   `applications.commands` only (no `bot` scope, no permissions). Open the
   install link and pick the SMP's server.
3. **The ids.** In Discord, turn on **Settings → Advanced → Developer Mode**.
   Then right-click the server → **Copy Server ID** → `DISCORD_GUILD_ID`.
   For roles, use **Server Settings → Roles → … → Copy Role ID**:
   - the role that may start → `DISCORD_STARTER_ROLE_ID`;
   - optionally, an admin role → `DISCORD_ADMIN_ROLE_ID`. Whitelist requests ping
     this role, so turn on **Allow anyone to @mention this role** in its
     settings: the app has no bot user and no permissions of its own, and
     Discord drops a mention of a role that isn't mentionable.
   Commit `web/wrangler.toml`.
4. **Deploy.** The watchdog first, because it holds `RunProgress`, then the web app.
   The web deploy registers the `/mc` command too:

   ```bash
   server watchdog
   ```

   ```bash
   server web
   ```

5. **Point Discord at it.** In **General Information** → **Interactions Endpoint
   URL**, enter `https://smp.cactuz.dev/discord` and save. Discord sends a signed
   test request and only saves the URL if it's answered correctly.
6. **Try it:**
   - `/mc status`;
   - `/mc start` from an account without the role, which must be refused;
   - `/mc stop` as an admin, then dismiss the confirmation without pressing its button; nothing happens.

To change the command's options, edit `web/src/lib/discord-commands.json` and
run `server web` again. The `/mc top` board choices must match
`web/src/lib/leaderboard.ts`; a test checks that.

To turn the bot off, clear the **Interactions Endpoint URL**. Alternatively, set
`DISCORD_PUBLIC_KEY = ""` and run `server web`; the endpoint then answers 404.

## The whitelist

The whitelist is `whitelist.json` in the private web bucket (`WEB_BUCKET`,
`mc-smp-web`), a JSON list of names such as `["Alex", "Steve"]`.

- **Who edits it:**
  - the Discord bot: an admin approves a `/mc whitelist` request, or runs `/mc unwhitelist`;
  - `/admin`: add, or click a name to remove it;
  - `server whitelist add|remove <name>` on the laptop.

  The Worker saves with a conditional write, so two edits at once can't lose
  one. It never creates the file from nothing.
- **How it reaches the game:** at every start or redeploy, `scripts/deploy.sh`
  hands it to the game as `MC_WHITELIST`. compose.yml's `SYNCHRONIZE` makes the
  game's whitelist match it.
- **While the server runs**, a change from the bot or `/admin` also starts the
  Server workflow with `action=whitelist`. It runs `scripts/whitelist-apply.sh`
  on the VPS, which sends `whitelist add/remove` over RCON for each difference
  (no restart) and updates `.env`. That takes about a minute; the reply says
  whether it happened. It's skipped while another start or stop is queued or
  running, because GitHub cancels a waiting run of the same group, and that
  could be a start. A running start reads the new list anyway.
- **One gap:** if the game's container restarts by itself (a crash), it uses the
  list from the last deploy until the next start or `server whitelist apply`.
- **Ops stay in `MC_OPS`** in `secrets/app.enc.env`: making someone op still needs the laptop.

It isn't in git: the repository is public, and the list doesn't need encrypting
(the names already show on the status page and the leaderboard). The Worker
never sees `app.enc.env`.

**Requests.** `/mc whitelist <name>` checks the name with playerdb.co (a
public lookup of Mojang's names) and uses Mojang's spelling. Then:

- The request is saved to `whitelist-requests.json` in the same bucket (name,
  who asked, when), so deleting the Discord message doesn't lose it. `/admin`
  lists the waiting ones with **Approve** and **Deny**. At most 25 wait at once.
- The reply shows the request with the buttons. The name also rides in the
  buttons, so they work even if the saved list is gone.
- A second message pings the admin role (`DISCORD_ADMIN_ROLE_ID`). It is a
  separate message because Discord doesn't notify for mentions added by an
  edit, and the request is an edit of the "thinking…" reply. Its
  `allowed_mentions` allows that one role and nothing else, so a player name
  can't ping anyone. No role set: no ping. Asking again for a name that is
  already waiting posts the request again without a second ping.
- Approving or denying, in Discord or on `/admin`, removes it from the list.
  Adding the name on `/admin` does too. A Discord message whose request was
  settled on `/admin` keeps its buttons (the bot can't edit it after 15
  minutes); pressing one then just says the name is already whitelisted.

**Safety.** If `whitelist.json` is missing, can't be read, isn't a list of valid
Minecraft names, or is empty, the deploy stops before touching the game.
`MC_WHITELIST` is no longer in the secrets; deploy.sh writes it from this file.

Commands:

- `server whitelist`: list the names.
- `server whitelist add <name>`: add a player.
- `server whitelist remove <name>`: remove a player.
- `server whitelist apply`: put the list into the running game now (it does
  nothing when no VPS runs). The laptop commands don't do this by themselves.

## Working on it

`npm test` in `web/` covers the signature check, the permission rules
(`src/lib/server/discord.test.ts`, with GitHub mocked) and the replies' text.
`node --test` in `watchdog/` covers the progress text.

For a real try without touching the live bot:
1. Create a second application and a test server.
2. Put its key and ids in `web/.dev.vars`, plus a `GITHUB_TOKEN`.
3. Run `npm run dev`, and expose it with `cloudflared tunnel --url http://localhost:5173`.
4. Set the tunnel's URL + `/discord` as the test application's endpoint.

The buttons really start the VPS. In `npm run dev` there is no `RunProgress`, so
the reply stops at "Start requested".
