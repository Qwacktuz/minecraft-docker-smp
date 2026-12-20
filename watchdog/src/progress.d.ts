// Types for progress.js, for the web app's TypeScript (web/). The Worker ignores this file.
import type { Embed } from './embeds.js';
import type { WorkflowRun } from './minecraft.js';

export interface Step {
  name: string;
  status: string;
  conclusion: string | null;
}
export function pickRun(runs: WorkflowRun[], action: string, since: string): WorkflowRun | null;
export function serverSteps(jobs: { steps?: Step[] }[] | undefined): Step[];
export function isDone(run: WorkflowRun | null): boolean;
export function progressEmbed(input: {
  action: 'start' | 'stop';
  by?: string | null;
  host: string;
  run: WorkflowRun | null;
  steps?: Step[];
}): Embed;
export function handOff(embed: Embed, run: WorkflowRun | null): Embed;
export function autoStopEmbed(reason: string, when: Date): Embed;
