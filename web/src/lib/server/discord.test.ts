// The bot's permission rules, end to end through handle(), with GitHub and the
// game mocked: who may start, stop and see backups, and that nothing is
// dispatched for anyone else.
import { beforeEach, expect, test, vi } from 'vitest';

const calls = vi.hoisted(() => ({
	dispatch: [] as string[],
	edits: [] as string[],
	bodies: [] as { content: string; embeds?: object[]; components?: unknown[] }[],
	whitelist: ['Alex'] as string[],
	requests: [] as { name: string; by: string }[],
	followUps: [] as { content: string; allowed_mentions?: unknown }[]
}));
vi.mock('../../../../watchdog/src/minecraft.js', () => ({
	dispatch: async (_env: unknown, action: string) => void calls.dispatch.push(action),
	runsInFlight: async () => 0,
	// The edit as text: its content and each embed's title, description and fields.
	editInteraction: async (_a: string, _t: string, _m: string, body: { content: string; embeds?: object[] }) => {
		calls.edits.push([body.content, ...(body.embeds ?? []).map((e) => JSON.stringify(e))].join('\n'));
		calls.bodies.push(body);
	},
	followUp: async (_a: string, _t: string, body: { content: string }) => (calls.followUps.push(body), '999')
}));
vi.mock('./status', () => ({ getStatusAndAddress: async () => ({ status: { state: 'off' }, address: null }) }));
vi.mock('./published', () => ({ getVps: async () => null, getLeaderboard: async () => null }));
vi.mock('./backups', () => ({ getBackups: async () => null }));
vi.mock('./whitelist', () => ({
	getWhitelist: async () => calls.whitelist,
	applyNow: async () => 'It applies at the next start.',
	changeWhitelist: async (_env: unknown, change: (names: string[]) => string[]) => (calls.whitelist = change(calls.whitelist)),
	changeRequests: async (_env: unknown, change: (requests: never[]) => never[]) => (calls.requests = change(calls.requests as never[])),
	// Mojang's spelling; "Nobody" doesn't exist.
	minecraftName: async (name: string) => (name.toLowerCase() === 'nobody' ? null : name.toLowerCase() === 'notch' ? 'Notch' : name)
}));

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

function command(name: string, roles: string[] = [], extra: object = {}, options: object[] = []) {
	return {
		type: 2,
		id: '1',
		application_id: 'app',
		token: 'tok',
		guild_id: '10',
		member: { user: { id: '42', username: 'u' }, roles, permissions: '0' },
		data: { name: 'mc', options: [{ type: 1, name, options }] },
		...extra
	};
}
const ephemeral = (reply: object) => (((reply as { data?: { flags?: number } }).data?.flags ?? 0) & 64) !== 0;

beforeEach(() => {
	calls.dispatch.length = 0;
	calls.edits.length = 0;
	calls.bodies.length = 0;
	calls.whitelist = ['Alex'];
	calls.requests = [];
	calls.followUps.length = 0;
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
	expect(calls.edits[0]).toMatch(/Start requested.*<@42>/);
	expect(calls.bodies[0]).toMatchObject({ content: '', embeds: [{ title: '⏳ Start requested' }] });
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

const named = (sub: string, name: string, roles: string[] = []) => command(sub, roles, {}, [{ type: 3, name: 'name', value: name }]);
const decide = (decision: string, name: string, roles: string[]) => ({
	...command('whitelist', roles),
	type: 3,
	data: { custom_id: `wl:${decision}:${name}` }
});

test('anyone may ask to whitelist a real player; the request carries Approve/Deny', async () => {
	expect((await handle(env, named('whitelist', 'notch') as never, later)).type).toBe(5);
	await settle();
	expect(calls.edits[0]).toMatch(/<@42> asks to whitelist \*\*Notch\*\*/);
	expect(calls.edits[0]).toMatch(/mc-heads\.net\/avatar\/Notch/);
	expect(JSON.stringify(calls.bodies[0].components)).toMatch(/wl:approve:Notch.*wl:deny:Notch/);
	expect(calls.whitelist).toEqual(['Alex']); // nothing changes until an admin approves
	expect(calls.requests).toMatchObject([{ name: 'Notch', by: '42' }]); // but the request is kept
});

test('a new request pings the admin role, and only that role', async () => {
	await handle(env, named('whitelist', 'notch') as never, later);
	await settle();
	expect(calls.followUps).toEqual([
		{ content: expect.stringMatching(/^🔔 <@&222>.*\*\*Notch\*\*/), allowed_mentions: { parse: [], roles: ['222'] } }
	]);
	// The same name again: posted again (the first message may be gone), no second ping.
	await handle(env, named('whitelist', 'Notch') as never, later);
	await settle();
	expect(calls.edits.at(-1)).toMatch(/asks to whitelist \*\*Notch\*\*/);
	expect(calls.followUps).toHaveLength(1);
	expect(calls.requests).toHaveLength(1);
});

test('no admin role set: the request is posted without a ping', async () => {
	await handle({ ...(env as object), DISCORD_ADMIN_ROLE_ID: '' } as never, named('whitelist', 'notch') as never, later);
	await settle();
	expect(calls.edits[0]).toMatch(/asks to whitelist/);
	expect(calls.followUps).toEqual([]);
});

test('a request that was already decided on /admin', async () => {
	calls.whitelist = ['Alex', 'Notch'];
	await handle(env, decide('approve', 'Notch', ['222']) as never, later);
	await handle(env, decide('deny', 'Notch', ['222']) as never, later);
	await settle();
	expect(calls.edits).toEqual([expect.stringMatching(/Already whitelisted/), expect.stringMatching(/Already whitelisted.*unwhitelist/)]);
	expect(calls.dispatch).toEqual([]);
});

test('a whitelist request for nobody, someone already on it, or a bad name', async () => {
	await handle(env, named('whitelist', 'Nobody') as never, later);
	await handle(env, named('whitelist', 'alex') as never, later);
	await settle();
	expect(calls.edits).toEqual([expect.stringMatching(/No Minecraft player/), expect.stringMatching(/already on the whitelist/)]);
	const bad = await handle(env, named('whitelist', 'a b') as never, later);
	expect(bad.type).toBe(4);
});

test('only admins approve; approving adds the name and settles the request', async () => {
	calls.requests = [{ name: 'Notch', by: '42' }];
	expect((await handle(env, decide('approve', 'Notch', ['111']) as never, later)).type).toBe(4);
	await settle();
	expect(calls.whitelist).toEqual(['Alex']);
	expect((await handle(env, decide('approve', 'Notch', ['222']) as never, later)).type).toBe(6);
	await settle();
	expect(calls.whitelist).toEqual(['Alex', 'Notch']);
	expect(calls.bodies.at(-1)).toMatchObject({ components: [] });
	expect(calls.edits.at(-1)).toMatch(/Notch\*\* is on the whitelist.*Approved by.*<@42>/);
	expect(calls.requests).toEqual([]);
});

test('deny drops the request, changes nothing else and removes the buttons', async () => {
	calls.requests = [{ name: 'Notch', by: '42' }];
	expect((await handle(env, decide('deny', 'Notch', ['222']) as never, later)).type).toBe(6);
	await settle();
	expect(calls.bodies.at(-1)).toMatchObject({ content: '', embeds: [{ title: '❌ Request denied' }], components: [] });
	expect(calls.edits.at(-1)).toMatch(/Denied by.*<@42>/);
	expect(calls.whitelist).toEqual(['Alex']);
	expect(calls.requests).toEqual([]);
});

test('only admins unwhitelist', async () => {
	calls.whitelist = ['Alex', 'Notch'];
	expect((await handle(env, named('unwhitelist', 'notch', ['111']) as never, later)).type).toBe(4);
	await settle();
	expect(calls.whitelist).toEqual(['Alex', 'Notch']);
	await handle(env, named('unwhitelist', 'notch', ['222']) as never, later);
	await settle();
	expect(calls.whitelist).toEqual(['Alex']);
});
