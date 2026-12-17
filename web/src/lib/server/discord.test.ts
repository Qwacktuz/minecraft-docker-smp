// The bot's permission rules, end to end through handle(), with GitHub and the
// game mocked: who may start, stop and see backups, and that nothing is
// dispatched for anyone else.
import { beforeEach, expect, test, vi } from 'vitest';

const calls = vi.hoisted(() => ({ dispatch: [] as string[], edits: [] as string[] }));
vi.mock('../../../../watchdog/src/minecraft.js', () => ({
	dispatch: async (_env: unknown, action: string) => void calls.dispatch.push(action),
	runsInFlight: async () => 0,
	editInteraction: async (_a: string, _t: string, _m: string, body: { content: string }) => void calls.edits.push(body.content),
	followUp: async () => '999'
}));
vi.mock('./status', () => ({ getStatusAndAddress: async () => ({ status: { state: 'off' }, address: null }) }));
vi.mock('./published', () => ({ getVps: async () => null, getLeaderboard: async () => null }));
vi.mock('./backups', () => ({ getBackups: async () => null }));

const { handle } = await import('./discord');

const progress: string[] = [];
const env = {
	HOST: 'mc.example',
	DISCORD_GUILD_ID: '10',
	DISCORD_STARTER_ROLE_ID: '111',
	DISCORD_ADMIN_ROLE_ID: '222',
	PROGRESS: {
		newUniqueId: () => 'id',
		get: () => ({ fetch: async (_url: string, init: { body: string }) => (progress.push(init.body), new Response(null, { status: 202 })) })
	}
} as never;

const pending: Promise<unknown>[] = [];
const later = (work: Promise<unknown>) => void pending.push(work);
const settle = () => Promise.all(pending.splice(0));

function command(name: string, roles: string[] = [], extra: object = {}) {
	return {
		type: 2,
		id: '1',
		application_id: 'app',
		token: 'tok',
		guild_id: '10',
		member: { user: { id: '42', username: 'u' }, roles, permissions: '0' },
		data: { name: 'mc', options: [{ type: 1, name }] },
		...extra
	};
}
const ephemeral = (reply: object) => (((reply as { data?: { flags?: number } }).data?.flags ?? 0) & 64) !== 0;

beforeEach(() => {
	calls.dispatch.length = 0;
	calls.edits.length = 0;
	progress.length = 0;
});

test('PING gets PONG', async () => {
	expect(await handle(env, { type: 1 } as never, later)).toEqual({ type: 1 });
});

test('another guild or a DM is refused', async () => {
	const reply = await handle(env, command('status', [], { guild_id: '99' }) as never, later);
	expect(reply.type).toBe(4);
	expect(ephemeral(reply)).toBe(true);
	const dm = await handle(env, { ...command('status'), member: undefined } as never, later);
	expect(dm.type).toBe(4);
});

test('anyone may ask for the status', async () => {
	const reply = await handle(env, command('status') as never, later);
	expect(reply.type).toBe(5);
	await settle();
	expect(calls.edits[0]).toMatch(/Offline/);
});

test('start: refused without the role, dispatched with it, then followed by RunProgress', async () => {
	const refused = await handle(env, command('start', ['333']) as never, later);
	expect(refused.type).toBe(4);
	await settle();
	expect(calls.dispatch).toEqual([]);

	const reply = await handle(env, command('start', ['111']) as never, later);
	expect(reply.type).toBe(5);
	await settle();
	expect(calls.dispatch).toEqual(['start']);
	expect(JSON.parse(progress[0])).toMatchObject({ action: 'start', token: 'tok', message: '@original', by: '42' });
	expect(calls.edits[0]).toMatch(/Start requested by <@42>/);
});

test('stop: the starter role is refused; an admin gets a confirmation, then the button stops', async () => {
	expect((await handle(env, command('stop', ['111']) as never, later)).type).toBe(4);
	const confirm = await handle(env, command('stop', ['222']) as never, later);
	expect(ephemeral(confirm)).toBe(true);
	expect(JSON.stringify(confirm)).toMatch(/mc:stop/);
	expect(calls.dispatch).toEqual([]);

	// A non-admin pressing someone else's button is refused too.
	const button = (roles: string[]) => ({ ...command('stop', roles), type: 3, data: { custom_id: 'mc:stop' } });
	expect((await handle(env, button(['111']) as never, later)).type).toBe(4);
	await settle();
	expect(calls.dispatch).toEqual([]);

	const pressed = await handle(env, button(['222']) as never, later);
	expect(pressed.type).toBe(7);
	await settle();
	expect(calls.dispatch).toEqual(['stop']);
	expect(JSON.parse(progress[0])).toMatchObject({ action: 'stop', message: '999' });
});

test('backups are for the starter role and admins, and private', async () => {
	expect((await handle(env, command('backups') as never, later)).type).toBe(4);
	const reply = await handle(env, command('backups', ['111']) as never, later);
	expect(reply.type).toBe(5);
	expect(ephemeral(reply)).toBe(true);
});
