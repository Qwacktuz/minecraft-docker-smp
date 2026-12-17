import assert from "node:assert/strict";
import { test } from "node:test";
import { handOffText, isDone, pickRun, progressText, serverSteps } from "../src/progress.js";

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

test("progressText follows the run from request to result", () => {
  const base = { action: "start", by: "42", host: "mc.example" };
  assert.match(progressText({ ...base, run: null }), /Start requested by <@42>\. Waiting for GitHub/);
  assert.match(progressText({ ...base, run: run(1, "start", "x", { status: "queued" }) }), /waiting for a GitHub runner \(\[log\]/);
  const steps = [
    { name: "Install devenv", status: "completed", conclusion: "success" },
    { name: "Run bin/server", status: "in_progress", conclusion: null },
  ];
  assert.match(progressText({ ...base, run: run(1, "start", "x"), steps }), /Starting the server by <@42> — step 2\/2: Run bin\/server/);
  const done = run(1, "start", "x", { status: "completed", conclusion: "success" });
  assert.match(progressText({ ...base, run: done }), /^🟢 The server is up: `mc\.example`/);
  const stopped = run(1, "stop", "x", { status: "completed", conclusion: "success" });
  assert.match(progressText({ ...base, action: "stop", run: stopped }), /^🔴 The server is stopped/);
});

test("progressText names the failed step", () => {
  const failed = run(1, "start", "x", { status: "completed", conclusion: "failure" });
  const steps = [{ name: "Run bin/server", status: "completed", conclusion: "failure" }];
  assert.match(progressText({ action: "start", host: "h", run: failed, steps }), /^⚠️ The start failed at “Run bin\/server”/);
  const cancelled = run(1, "stop", "x", { status: "completed", conclusion: "cancelled" });
  assert.match(progressText({ action: "stop", host: "h", run: cancelled }), /^⚠️ The stop was cancelled/);
});

test("isDone and handOffText", () => {
  assert.equal(isDone(null), false);
  assert.equal(isDone({ status: "completed" }), true);
  assert.match(handOffText("⏳ x", run(7, "start", "x")), /Still going.*runs\/7/s);
  assert.equal(handOffText("⏳ x", null), "⏳ x");
});
