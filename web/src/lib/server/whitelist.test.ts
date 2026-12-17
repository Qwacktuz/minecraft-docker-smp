// applyNow: when a whitelist change is pushed into the running game.
import { beforeEach, expect, test, vi } from 'vitest';

const state = vi.hoisted(() => ({ status: 'online', inFlight: 0, dispatched: [] as string[] }));
vi.mock('../../../../watchdog/src/minecraft.js', () => ({
	runsInFlight: async () => state.inFlight,
	dispatch: async (_env: unknown, action: string) => void state.dispatched.push(action)
}));
vi.mock('./status', () => ({ getStatus: async () => ({ state: state.status }) }));

const { applyNow } = await import('./whitelist');

beforeEach(() => Object.assign(state, { status: 'online', inFlight: 0, dispatched: [] }));

test('online and nothing running: dispatches action=whitelist', async () => {
	expect(await applyNow({} as never)).toMatch(/now/);
	expect(state.dispatched).toEqual(['whitelist']);
});

test('off or starting: the next start reads it', async () => {
	for (const status of ['off', 'starting']) {
		state.status = status;
		expect(await applyNow({} as never)).toMatch(/next start/);
	}
	expect(state.dispatched).toEqual([]);
});

test('never while another run is queued or running (GitHub would cancel a pending start)', async () => {
	state.inFlight = 1;
	expect(await applyNow({} as never)).toMatch(/next start/);
	expect(state.dispatched).toEqual([]);
});
