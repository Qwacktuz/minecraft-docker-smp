import { describe as group, expect, test } from 'vitest';
import commands from './discord-commands.json';
import { backupsText, boardText, canStart, isAdmin, statusText, subcommand, verifySignature, type Interaction, type Member } from './discord';
import { BOARDS } from './leaderboard';
import type { Status } from './status';

const hex = (bytes: ArrayBuffer) => Buffer.from(bytes).toString('hex');

group('verifySignature', async () => {
	const keys = (await crypto.subtle.generateKey({ name: 'Ed25519' }, true, ['sign', 'verify'])) as CryptoKeyPair;
	const publicKey = hex(await crypto.subtle.exportKey('raw', keys.publicKey));
	const now = 1_800_000_000;
	const timestamp = String(now);
	const body = '{"type":1}';
	const sign = async (text: string) => hex(await crypto.subtle.sign('Ed25519', keys.privateKey, new TextEncoder().encode(text)));

	test('accepts Discord-style signatures over timestamp + body', async () => {
		expect(await verifySignature(publicKey, await sign(timestamp + body), timestamp, body, now)).toBe(true);
	});
	test('refuses a changed body, a wrong key, garbage and missing headers', async () => {
		const signature = await sign(timestamp + body);
		expect(await verifySignature(publicKey, signature, timestamp, '{"type":2}', now)).toBe(false);
		expect(await verifySignature('00'.repeat(32), signature, timestamp, body, now)).toBe(false);
		expect(await verifySignature(publicKey, 'zz', timestamp, body, now)).toBe(false);
		expect(await verifySignature(publicKey, null, timestamp, body, now)).toBe(false);
		expect(await verifySignature(publicKey, signature, null, body, now)).toBe(false);
	});
	test('refuses an old timestamp (a replay)', async () => {
		const old = String(now - 600);
		expect(await verifySignature(publicKey, await sign(old + body), old, body, now)).toBe(false);
	});
});

group('permissions', () => {
	const roles = { starter: '111', admin: '222' };
	const member = (roleIds: string[], permissions = '0'): Member => ({ user: { id: '1', username: 'u' }, roles: roleIds, permissions });

	test('Administrator permission or the admin role makes an admin', () => {
		expect(isAdmin(member([], String(1n << 3n)), roles)).toBe(true);
		expect(isAdmin(member(['222']), roles)).toBe(true);
		expect(isAdmin(member(['111']), roles)).toBe(false);
		expect(isAdmin(member([], 'not a number'), roles)).toBe(false);
		expect(isAdmin(undefined, roles)).toBe(false);
	});
	test('the starter role (or admin) may start; others may not', () => {
		expect(canStart(member(['111']), roles)).toBe(true);
		expect(canStart(member(['222']), roles)).toBe(true);
		expect(canStart(member(['333']), roles)).toBe(false);
	});
	test('an unset role id gives nobody anything', () => {
		const unset = { starter: '', admin: '' };
		expect(canStart(member(['']), unset)).toBe(false);
		expect(isAdmin(member(['']), unset)).toBe(false);
	});
});

test('subcommand reads the subcommand and its options', () => {
	const interaction = { data: { name: 'mc', options: [{ type: 1, name: 'top', options: [{ type: 3, name: 'board', value: 'deaths' }] }] } } as Interaction;
	expect(subcommand(interaction)).toEqual({ name: 'top', options: { board: 'deaths' } });
	expect(subcommand({ data: { name: 'mc' } } as Interaction)).toBe(null);
});

test("the registered board choices are the leaderboard's boards", () => {
	const top = commands[0].options.find((o) => o.name === 'top')!;
	const board = top.options![0] as { choices: { name: string; value: string }[] };
	const choices = board.choices.map((c) => [c.value, c.name]);
	expect(choices).toEqual(BOARDS.map((b) => [b.stat, b.title]));
});

group('statusText', () => {
	const now = 1_000_000;
	const base: Status = { state: 'online', players: 0, names: [], upSince: now - 3600, lastBusy: now - 600, stopAt: now + 6600, stopReason: 'idle', checked: now };
	test('off and starting', () => {
		expect(statusText({ ...base, state: 'off' }, 'mc.example', null, now)).toMatch(/Offline/);
		expect(statusText({ ...base, state: 'starting', players: null }, 'mc.example', null, now)).toMatch(/Starting up/);
	});
	test('online and empty: when it stops itself', () => {
		const text = statusText(base, 'mc.example', null, now);
		expect(text).toMatch(/Online\*\* at `mc\.example`/);
		expect(text).toMatch(/Nobody online/);
		expect(text).toMatch(/Stops itself in 1 h 50 min \(nobody online\)/);
	});
	test('online with players: names (markdown escaped) and no stop time', () => {
		const text = statusText({ ...base, players: 3, names: ['_Steve_', 'Alex'] }, 'mc.example', null, now);
		expect(text).toMatch(/3 online: \\_Steve\\_, Alex and 1 more/);
		expect(text).not.toMatch(/Stops itself/);
	});
});

test('boardText lists one board in a code block', () => {
	const leaderboard = {
		updated: 900,
		players: [
			{ uuid: 'a', name: 'Alex', play_hours: 12.5, distance_km: 0, elytra_km: 0, mined: 0, mob_kills: 0, deaths: 3 },
			{ uuid: 's', name: 'Steve', play_hours: 3, distance_km: 0, elytra_km: 0, mined: 0, mob_kills: 0, deaths: 7 }
		]
	};
	const text = boardText(leaderboard, 'deaths', 1000);
	expect(text).toMatch(/\*\*Deaths\*\*/);
	expect(text).toMatch(/ 1\. Steve  7\n 2\. Alex   3/);
	expect(boardText(leaderboard, 'nonsense', 1000)).toMatch(/Playtime/);
	expect(boardText(leaderboard, 'placed', 1000)).toMatch(/Nobody is on/);
	expect(boardText(null, 'deaths', 1000)).toMatch(/No leaderboard yet/);
});

test('backupsText shows the newest snapshots first', () => {
	const backups = { updated: 5000, snapshots: [{ id: 'aaaaaaaa11', time: 1000, tags: [] }, { id: 'bbbbbbbb22', time: 4000, tags: ['pre-prune'] }] };
	const text = backupsText(backups, 5000, 5);
	expect(text.indexOf('bbbbbbbb')).toBeLessThan(text.indexOf('aaaaaaaa'));
	expect(text).toMatch(/<t:4000:f> \(16 min ago\) \[pre-prune\]/);
	expect(backupsText(null, 0)).toMatch(/No backup list yet/);
});
