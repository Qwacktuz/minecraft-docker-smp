// Types for progress.js, for the web app's TypeScript (web/). The Worker ignores this file.
import type { WorkflowRun } from './minecraft.js';

export interface Step {
  name: string;
  status: string;
  conclusion: string | null;
}
export function pickRun(runs: WorkflowRun[], action: string, since: string): WorkflowRun | null;
export function serverSteps(jobs: { steps?: Step[] }[] | undefined): Step[];
export function isDone(run: WorkflowRun | null): boolean;
export function progressText(input: {
  action: 'start' | 'stop';
  by?: string | null;
  host: string;
  run: WorkflowRun | null;
  steps?: Step[];
}): string;
export function handOffText(text: string, run: WorkflowRun | null): string;
