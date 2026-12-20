import { describe as group, expect, test } from 'vitest';
import commands from './discord-commands.json';
import { backupsEmbed, boardEmbed, canStart, isAdmin, statusEmbed, subcommand, verifySignature, whitelistRequest, type Interaction, type Member } from './discord';
import { COLORS } from '../../../watchdog/src/embeds.js';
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

group('statusEmbed', () => {
	const now = 1_000_000;
	const base: Status = { state: 'online', players: 0, names: [], upSince: now - 3600, lastBusy: now - 600, stopAt: now + 6600, stopReason: 'idle', checked: now };
	const field = (embed: { fields?: { name: string; value: string }[] }, name: string) => embed.fields?.find((f) => f.name === name)?.value;
	test('off and starting', () => {
		expect(statusEmbed({ ...base, state: 'off' }, 'mc.example', null, now)).toMatchObject({ title: '⚪ Offline', color: COLORS.stopped });
		expect(statusEmbed({ ...base, state: 'starting', players: null }, 'mc.example', null, now)).toMatchObject({ title: '🟡 Starting up' });
	});
	test('online and empty: when it stops itself', () => {
		const embed = statusEmbed(base, 'mc.example', null, now);
		expect(embed).toMatchObject({ title: '🟢 Online', description: 'Join at `mc.example`', color: COLORS.up });
		expect(field(embed, 'Players')).toBe('Nobody online.');
		expect(field(embed, 'Up for')).toBe('1 h');
		expect(field(embed, 'Stops itself in')).toBe('1 h 50 min (nobody online)');
		expect(field(embed, 'Hardware')).toBeUndefined(); // no VPS info: no empty field
	});
	test('online with players: names (markdown escaped) and no stop time', () => {
		const embed = statusEmbed({ ...base, players: 3, names: ['_Steve_', 'Alex'] }, 'mc.example', null, now);
		expect(field(embed, 'Players')).toBe('3 online: \\_Steve\\_, Alex and 1 more');
		expect(field(embed, 'Stops itself in')).toBeUndefined();
	});
});

test('boardEmbed lists one board in a code block', () => {
	const leaderboard = {
		updated: 900,
		players: [
			{ uuid: 'a', name: 'Alex', play_hours: 12.5, distance_km: 0, elytra_km: 0, mined: 0, mob_kills: 0, deaths: 3 },
			{ uuid: 's', name: 'Steve', play_hours: 3, distance_km: 0, elytra_km: 0, mined: 0, mob_kills: 0, deaths: 7 }
		]
	};
	const embed = boardEmbed(leaderboard, 'deaths', 1000);
	expect(embed.title).toBe('🏆 Deaths');
	expect(embed.description).toMatch(/ 1\. Steve  7\n 2\. Alex   3/);
	expect(embed.footer?.text).toMatch(/^As of /);
	expect(boardEmbed(leaderboard, 'nonsense', 1000).title).toMatch(/Playtime/);
	expect(boardEmbed(leaderboard, 'placed', 1000).description).toMatch(/Nobody is on/);
	expect(boardEmbed(null, 'deaths', 1000).description).toMatch(/No leaderboard yet/);
});

test('backupsEmbed shows the newest snapshots first', () => {
	const backups = { updated: 5000, snapshots: [{ id: 'aaaaaaaa11', time: 1000, tags: [] }, { id: 'bbbbbbbb22', time: 4000, tags: ['pre-prune'] }] };
	const text = backupsEmbed(backups, 5000, 5).description!;
	expect(text.indexOf('bbbbbbbb')).toBeLessThan(text.indexOf('aaaaaaaa'));
	expect(text).toMatch(/<t:4000:f> \(16 min ago\) \[pre-prune\]/);
	expect(backupsEmbed(null, 0).description).toMatch(/No backup list yet/);
});

test("a whitelist request shows the player's head and the buttons", () => {
	const request = whitelistRequest('42', 'Notch');
	expect(request.content).toBe('');
	expect(request.embeds[0]).toMatchObject({ title: '📝 Whitelist request', thumbnail: { url: 'https://mc-heads.net/avatar/Notch/64' } });
});
