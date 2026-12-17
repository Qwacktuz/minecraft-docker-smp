// What the Discord bot's reply says while a start or stop runs (web/src/routes/discord/).
// Pure, so it runs in tests; RunProgress (progress-do.js) polls GitHub and edits the reply.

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

/**
 * The reply's text. `by` is a Discord user id (mentions are off, so it shows
 * the name without pinging), `host` the game's address.
 */
export function progressText({ action, by, host, run, steps = [] }) {
  const who = by ? ` by <@${by}>` : "";
  const verb = action === "start" ? "Start" : "Stop";
  const log = run ? ` ([log](${run.html_url}))` : "";
  if (!run) return `⏳ ${verb} requested${who}. Waiting for GitHub to pick it up…`;
  if (run.status === "completed") {
    if (run.conclusion === "success")
      return action === "start"
        ? `🟢 The server is up: \`${host}\`${log}`
        : `🔴 The server is stopped and the world is backed up${log}`;
    const failed = steps.find((step) => step.conclusion === "failure");
    const where = failed ? ` at “${failed.name}”` : "";
    return `⚠️ The ${action} ${run.conclusion === "cancelled" ? "was cancelled" : "failed"}${where}${log}`;
  }
  const current = steps.findIndex((step) => step.status !== "completed");
  const step = current === -1 ? "" : ` — step ${current + 1}/${steps.length}: ${steps[current].name}`;
  const doing = action === "start" ? "Starting the server" : "Backing up and stopping the server";
  if (run.status === "queued" || run.status === "waiting" || run.status === "pending")
    return `⏳ ${verb} requested${who}: waiting for a GitHub runner${log}`;
  return `⏳ ${doing}${who}${step}${log}`;
}

/** The text once the reply can no longer be edited (Discord's 15-minute limit). */
export function handOffText(text, run) {
  return run ? `${text}\nStill going after 14 minutes; the [log](${run.html_url}) has the rest.` : text;
}
