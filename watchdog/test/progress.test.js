import assert from "node:assert/strict";
import { test } from "node:test";
import { COLORS, embed, embeds } from "../src/embeds.js";
import { autoStopEmbed, handOff, isDone, pickRun, progressEmbed, serverSteps } from "../src/progress.js";

const run = (id, action, created, more = {}) => ({
  id,
  display_title: `Server ${action}`,
  created_at: created,
  status: "in_progress",
  conclusion: null,
  html_url: `https://github.com/o/r/actions/runs/${id}`,
  ...more,
});

test("pickRun takes the newest run for the action since the dispatch", () => {
  const runs = [
    run(1, "start", "2026-12-17T10:00:00Z"),
    run(2, "stop", "2026-12-17T12:00:30Z"),
    run(3, "start", "2026-12-17T12:00:20Z"),
  ];
  assert.equal(pickRun(runs, "start", "2026-12-17T12:00:00Z").id, 3);
  assert.equal(pickRun(runs, "stop", "2026-12-17T12:00:00Z").id, 2);
  // An hour-old start isn't this dispatch's run.
  assert.equal(pickRun(runs.slice(0, 1), "start", "2026-12-17T12:00:00Z"), null);
  // A runner clock a little behind still counts.
  assert.equal(pickRun([run(4, "start", "2026-12-17T11:59:30Z")], "start", "2026-12-17T12:00:00Z").id, 4);
});

test("serverSteps leaves out GitHub's bookkeeping steps", () => {
  const jobs = [{ steps: [{ name: "Set up job" }, { name: "Run bin/server" }, { name: "Post Run actions/checkout" }, { name: "Complete job" }] }];
  assert.deepEqual(serverSteps(jobs).map((s) => s.name), ["Run bin/server"]);
  assert.deepEqual(serverSteps(undefined), []);
});

const field = (embed, name) => embed.fields?.find((f) => f.name === name)?.value;

test("progressEmbed follows the run from request to result", () => {
  const base = { action: "start", by: "42", host: "mc.example" };
  const requested = progressEmbed({ ...base, run: null });
  assert.equal(requested.title, "⏳ Start requested");
  assert.match(requested.description, /Waiting for GitHub/);
  assert.equal(field(requested, "By"), "<@42>");
  assert.equal(field(requested, "Log"), undefined); // no run yet: no empty field
  const queued = progressEmbed({ ...base, run: run(1, "start", "x", { status: "queued" }) });
  assert.match(queued.description, /waiting for a GitHub runner/i);
  assert.equal(field(queued, "Log"), "[GitHub run](https://github.com/o/r/actions/runs/1)");
  const steps = [
    { name: "Install devenv", status: "completed", conclusion: "success" },
    { name: "Run bin/server", status: "in_progress", conclusion: null },
  ];
  const going = progressEmbed({ ...base, run: run(1, "start", "x"), steps });
  assert.equal(going.title, "⏳ Starting the server");
  assert.equal(field(going, "Step"), "2/2: Run bin/server");
  assert.equal(going.color, COLORS.working);
  const done = progressEmbed({ ...base, run: run(1, "start", "x", { status: "completed", conclusion: "success" }) });
  assert.deepEqual([done.title, done.description, done.color], ["🟢 The server is up", "Join at `mc.example`", COLORS.up]);
  const stopped = progressEmbed({ ...base, action: "stop", run: run(1, "stop", "x", { status: "completed", conclusion: "success" }) });
  assert.equal(stopped.title, "🔴 The server is stopped");
  assert.equal(stopped.color, COLORS.stopped);
});

test("progressEmbed names the failed step", () => {
  const failed = run(1, "start", "x", { status: "completed", conclusion: "failure" });
  const steps = [{ name: "Run bin/server", status: "completed", conclusion: "failure" }];
  const embed = progressEmbed({ action: "start", host: "h", run: failed, steps });
  assert.equal(embed.title, "⚠️ The start failed");
  assert.equal(embed.description, "At the step “Run bin/server”.");
  assert.equal(embed.color, COLORS.failed);
  const cancelled = run(1, "stop", "x", { status: "completed", conclusion: "cancelled" });
  assert.equal(progressEmbed({ action: "stop", host: "h", run: cancelled }).title, "⚠️ The stop was cancelled");
});

test("isDone and handOff", () => {
  assert.equal(isDone(null), false);
  assert.equal(isDone({ status: "completed" }), true);
  assert.match(handOff({ title: "⏳ x" }, run(7, "start", "x")).footer.text, /Still going/);
  assert.deepEqual(handOff({ title: "⏳ x" }, null), { title: "⏳ x" });
});

test("autoStopEmbed says why, in a sentence", () => {
  const embed = autoStopEmbed("nobody online for 120 minutes", new Date(0));
  assert.equal(embed.title, "⏹️ Auto-stop");
  assert.equal(embed.description, "Nobody online for 120 minutes. Backing up, then shutting down the server.");
  assert.equal(embed.timestamp, "1970-01-01T00:00:00.000Z");
});

test("embed leaves out empty parts and embeds() clears the old text", () => {
  assert.deepEqual(embed({ title: "t", fields: [{ name: "a", value: "" }, { name: "b", value: "x", inline: false }] }), {
    title: "t",
    fields: [{ name: "b", value: "x", inline: false }],
  });
  assert.deepEqual(embeds({ title: "t" }), { content: "", embeds: [{ title: "t" }] });
});
