// RunProgress: keeps the Discord bot's reply to /mc start or the stop button up
// to date while the GitHub run goes. A Worker may only work ~30 s after it
// answers, and a start takes minutes, so this Durable Object's alarm polls GitHub
// every POLL_SECONDS and edits the reply until the run ends. Discord lets an
// interaction's reply be edited for 15 minutes; after that it hands off to the log.
//
// The web app (web/src/lib/server/discord.ts) creates one per run through its
// PROGRESS binding (script_name = this Worker) and POSTs it the job.
import { DurableObject } from "cloudflare:workers";
import { editInteraction, github, recentRuns } from "./minecraft.js";
import { embeds } from "./embeds.js";
import { handOff, isDone, pickRun, progressEmbed, serverSteps } from "./progress.js";

const POLL_SECONDS = 10;
const EDITABLE_MS = 14 * 60_000; // Discord's limit is 15 minutes

export class RunProgress extends DurableObject {
  /** Body: { application_id, token, message, action, by, since }. */
  async fetch(request) {
    const job = await request.json();
    if (!job.application_id || !job.token || !["start", "stop"].includes(job.action))
      return new Response("bad job", { status: 400 });
    await this.ctx.storage.put("job", { ...job, message: job.message ?? "@original", deadline: Date.now() + EDITABLE_MS });
    await this.ctx.storage.setAlarm(Date.now() + 3000);
    return new Response(null, { status: 202 });
  }

  async alarm() {
    const job = await this.ctx.storage.get("job");
    if (!job) return;
    const env = this.env;
    let run = null;
    let steps = [];
    try {
      run = pickRun(await recentRuns(env, 5), job.action, job.since);
      if (run) {
        const response = await github(env, `/actions/runs/${run.id}/jobs`);
        if (response.ok) steps = serverSteps((await response.json()).jobs);
      }
    } catch (e) {
      // GitHub hiccup: keep the last text and try again at the next alarm.
      console.error(JSON.stringify({ event: "progress-github-failed", error: e.message }));
    }
    const late = Date.now() >= job.deadline;
    let embedded = progressEmbed({ action: job.action, by: job.by, host: env.HOST, run, steps });
    if (late && !isDone(run)) embedded = handOff(embedded, run);
    // Edit only when something changed; job.last is the embed as JSON.
    const text = JSON.stringify(embedded);
    if (text !== job.last) {
      try {
        await editInteraction(job.application_id, job.token, job.message, embeds(embedded));
        job.last = text;
      } catch (e) {
        console.error(JSON.stringify({ event: "progress-edit-failed", error: e.message }));
      }
    }
    if (isDone(run) || late) {
      await this.ctx.storage.deleteAll();
      return;
    }
    await this.ctx.storage.put("job", job);
    await this.ctx.storage.setAlarm(Date.now() + POLL_SECONDS * 1000);
  }
}
