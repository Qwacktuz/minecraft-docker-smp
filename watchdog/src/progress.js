// What the Discord bot's reply says while a start or stop runs (web/src/routes/discord/).
// Pure, so it runs in tests; RunProgress (progress-do.js) polls GitHub and edits the reply.
import { COLORS, embed } from "./embeds.js";

// GitHub's own bookkeeping steps say nothing about the server.
const BOOKKEEPING = /^(Set up job|Complete job|Post )/;

/**
 * The run a dispatch made: the newest run for `action` created at most a minute
 * before `since` (ISO time of the dispatch; clocks differ a little), or null.
 */
export function pickRun(runs, action, since) {
  const earliest = Date.parse(since) - 60_000;
  return (
    runs
      .filter((run) => new RegExp(`\\b${action}\\b`).test(run.display_title) && Date.parse(run.created_at) >= earliest)
      .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at))[0] ?? null
  );
}

/** The steps that say something about the server, from the run's jobs. */
export function serverSteps(jobs) {
  return (jobs ?? []).flatMap((job) => (job.steps ?? []).filter((step) => !BOOKKEEPING.test(step.name)));
}

export const isDone = (run) => run?.status === "completed";

/** Who pressed it: a Discord user id becomes a mention, which shows the name without pinging. */
const byField = (by) => ({ name: "By", value: by ? `<@${by}>` : "" });
const logField = (run) => ({ name: "Log", value: run ? `[GitHub run](${run.html_url})` : "" });

/**
 * The reply's embed (embeds.js). `by` is a Discord user id, `host` the game's
 * address.
 */
export function progressEmbed({ action, by, host, run, steps = [] }) {
  const verb = action === "start" ? "Start" : "Stop";
  const fields = [byField(by), logField(run)];
  if (!run)
    return embed({ title: `⏳ ${verb} requested`, description: "Waiting for GitHub to pick it up…", color: COLORS.working, fields });
  if (run.status === "completed") {
    if (run.conclusion === "success")
      return action === "start"
        ? embed({ title: "🟢 The server is up", description: `Join at \`${host}\``, color: COLORS.up, fields })
        : embed({ title: "🔴 The server is stopped", description: "The world is backed up.", color: COLORS.stopped, fields });
    const failed = steps.find((step) => step.conclusion === "failure");
    const what = run.conclusion === "cancelled" ? "was cancelled" : "failed";
    return embed({
      title: `⚠️ The ${action} ${what}`,
      description: failed ? `At the step “${failed.name}”.` : "The log has the details.",
      color: COLORS.failed,
      fields,
    });
  }
  if (run.status === "queued" || run.status === "waiting" || run.status === "pending")
    return embed({ title: `⏳ ${verb} requested`, description: "Waiting for a GitHub runner…", color: COLORS.working, fields });
  const current = steps.findIndex((step) => step.status !== "completed");
  const step = current === -1 ? "" : `${current + 1}/${steps.length}: ${steps[current].name}`;
  return embed({
    title: action === "start" ? "⏳ Starting the server" : "⏳ Backing up and stopping the server",
    color: COLORS.working,
    fields: [byField(by), { name: "Step", value: step }, logField(run)],
  });
}

/** The embed once the reply can no longer be edited (Discord's 15-minute limit). */
export function handOff(embedded, run) {
  return run ? { ...embedded, footer: { text: "Still going after 14 minutes; the log has the rest." } } : embedded;
}

/** The watchdog's webhook post when it stops an idle (or too long running) server. */
export function autoStopEmbed(reason, when) {
  return embed({
    title: "⏹️ Auto-stop",
    description: `${reason[0].toUpperCase()}${reason.slice(1)}. Backing up, then shutting down the server.`,
    color: COLORS.warning,
    timestamp: when.toISOString(),
  });
}
