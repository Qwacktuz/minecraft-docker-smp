// The Discord bot (routes/discord/): request signatures, who may do what, and
// the replies' text. Pure, so it runs in tests; the Worker side is in
// server/discord.ts.
import { BOARDS, top, type Leaderboard } from './leaderboard';
import { duration, type Status } from './status';
import { place, summary, type Vps } from './vps';
import type { Backups } from './server/backups';

// Interaction and response types: https://discord.com/developers/docs/interactions/receiving-and-responding
export const PING = 1;
export const APPLICATION_COMMAND = 2;
export const MESSAGE_COMPONENT = 3;

export const PONG = 1;
export const CHANNEL_MESSAGE = 4;
export const DEFERRED_CHANNEL_MESSAGE = 5;
export const DEFERRED_UPDATE_MESSAGE = 6;
export const UPDATE_MESSAGE = 7;

export const EPHEMERAL = 1 << 6;
/** The ADMINISTRATOR bit of a member's permissions. */
const ADMINISTRATOR = 1n << 3n;

/** Discord signs every request; a timestamp older than this is refused (replays). */
const MAX_AGE_SECONDS = 5 * 60;

export interface Member {
	user: { id: string; username: string; global_name?: string | null };
	roles: string[];
	/** The member's permissions in the channel, a decimal bitfield. */
	permissions: string;
}

interface Option {
	name: string;
	type: number;
	value?: string | number | boolean;
	options?: Option[];
}

export interface Interaction {
	type: number;
	id: string;
	application_id: string;
	token: string;
	guild_id?: string;
	member?: Member;
	data?: { name?: string; options?: Option[]; custom_id?: string };
}

export interface Roles {
	/** May /mc start and /mc backups. */
	starter: string;
	/** May everything, like a member with the Administrator permission. */
	admin: string;
}

const configured = (id: string) => /^\d+$/.test(id);

export function isAdmin(member: Member | undefined, roles: Roles): boolean {
	if (!member) return false;
	let permissions = 0n;
	try {
		permissions = BigInt(member.permissions);
	} catch {
		// not a number: no permissions
	}
	return (permissions & ADMINISTRATOR) !== 0n || (configured(roles.admin) && member.roles.includes(roles.admin));
}

export function canStart(member: Member | undefined, roles: Roles): boolean {
	return isAdmin(member, roles) || (!!member && configured(roles.starter) && member.roles.includes(roles.starter));
}

function hexBytes(hex: string): Uint8Array<ArrayBuffer> | null {
	if (!/^(?:[0-9a-f]{2})+$/i.test(hex)) return null;
	return new Uint8Array(hex.match(/../g)!.map((byte) => parseInt(byte, 16)));
}

/** Checks Discord's Ed25519 signature over timestamp + body. */
export async function verifySignature(
	publicKey: string,
	signature: string | null,
	timestamp: string | null,
	body: string,
	now = Date.now() / 1000
): Promise<boolean> {
	const key = hexBytes(publicKey);
	const sig = signature ? hexBytes(signature) : null;
	if (!key || key.length !== 32 || !sig || sig.length !== 64 || !timestamp || !/^\d+$/.test(timestamp)) return false;
	if (Math.abs(now - Number(timestamp)) > MAX_AGE_SECONDS) return false;
	try {
		const cryptoKey = await crypto.subtle.importKey('raw', key, { name: 'Ed25519' }, false, ['verify']);
		return await crypto.subtle.verify('Ed25519', cryptoKey, sig, new TextEncoder().encode(timestamp + body));
	} catch {
		return false;
	}
}

/** "/mc top board:deaths" as { name: 'top', options: { board: 'deaths' } }. */
export function subcommand(interaction: Interaction): { name: string; options: Record<string, string> } | null {
	const sub = interaction.data?.options?.find((option) => option.type === 1);
	if (!sub) return null;
	const options = Object.fromEntries((sub.options ?? []).map((o) => [o.name, String(o.value)]));
	return { name: sub.name, options };
}

export interface Message {
	content: string;
	flags?: number;
	components?: unknown[];
	allowed_mentions: { parse: never[] };
}

/** A message with mentions off (a player name can't ping anyone). */
export function message(content: string, { ephemeral = false, components }: { ephemeral?: boolean; components?: unknown[] } = {}): Message {
	return { content, allowed_mentions: { parse: [] }, ...(ephemeral && { flags: EPHEMERAL }), ...(components && { components }) };
}

/** Discord's markdown would turn names like _x_ into italics. */
export const plain = (text: string) => text.replace(/([\\*_`~|>])/g, '\\$1');

/** The /mc status reply. */
export function statusText(status: Status, host: string, vps: Vps | null, now: number): string {
	if (status.state === 'off') return '⚪ **Offline.** The server is asleep; someone with the starter role can `/mc start` it.';
	if (status.state === 'starting') return `🟡 **Starting up.** The VPS is there, but the game isn't answering yet.`;
	const lines = [`🟢 **Online** at \`${host}\``];
	const players = status.players ?? 0;
	if (players === 0) lines.push('Nobody online.');
	else {
		const names = status.names.map(plain).join(', ');
		const more = players > status.names.length ? ` and ${players - status.names.length} more` : '';
		lines.push(`${players} online: ${names || 'names hidden'}${names ? more : ''}`);
	}
	if (status.upSince) lines.push(`Up for ${duration(now - status.upSince)}.`);
	if (!players && status.stopAt) {
		const why = status.stopReason === 'idle' ? 'nobody online' : 'the uptime limit';
		lines.push(`Stops itself in ${duration(status.stopAt - now)} (${why}).`);
	}
	if (vps) lines.push(`${summary(vps)} · ${place(vps.location)}`);
	return lines.join('\n');
}

/** The /mc top reply: one board, ranks and values in a code block so they line up. */
export function boardText(leaderboard: Leaderboard | null, stat: string, now: number): string {
	const board = BOARDS.find((b) => b.stat === stat) ?? BOARDS[0];
	if (!leaderboard) return 'No leaderboard yet: it is written at every start and stop.';
	const entries = top(leaderboard.players, board.stat);
	if (!entries.length) return `Nobody is on **${board.title}** yet.`;
	const width = Math.max(...entries.map((e) => e.name.length));
	const rows = entries.map((e) => `${String(e.rank).padStart(2)}. ${e.name.padEnd(width)}  ${board.format(e.value)}`);
	return `🏆 **${board.title}** (as of ${duration(now - leaderboard.updated)} ago)\n\`\`\`\n${rows.join('\n')}\n\`\`\``;
}

/** The /mc backups reply: the newest few snapshots. */
export function backupsText(backups: Backups | null, now: number, count = 5): string {
	if (!backups || !backups.snapshots.length) return 'No backup list yet: it is written at every start and stop.';
	const newest = [...backups.snapshots].sort((a, b) => b.time - a.time).slice(0, count);
	const rows = newest.map((s) => {
		const tags = s.tags.length ? ` [${s.tags.join(', ')}]` : '';
		return `\`${s.id.slice(0, 8)}\` <t:${s.time}:f> (${duration(now - s.time)} ago)${tags}`;
	});
	return [`💾 **Newest backups** (list from ${duration(now - backups.updated)} ago)`, ...rows].join('\n');
}

/** The stop confirmation's button; its custom_id comes back as a MESSAGE_COMPONENT interaction. */
export const STOP_BUTTON = 'mc:stop';
export const stopConfirmation = () =>
	message('Back up the world and stop the server? Anyone playing gets disconnected.', {
		ephemeral: true,
		components: [{ type: 1, components: [{ type: 2, style: 4, label: 'Back up and stop', custom_id: STOP_BUTTON }] }]
	});

/** Whitelist request buttons: "wl:approve:Name" / "wl:deny:Name". The name rides in the id. */
export const WHITELIST_BUTTON = /^wl:(approve|deny):([A-Za-z0-9_]{1,16})$/;
export function whitelistRequest(by: string, name: string) {
	return {
		content: `📝 <@${by}> asks to whitelist **${plain(name)}**. An admin can approve it.`,
		components: [
			{
				type: 1,
				components: [
					{ type: 2, style: 3, label: 'Approve', custom_id: `wl:approve:${name}` },
					{ type: 2, style: 4, label: 'Deny', custom_id: `wl:deny:${name}` }
				]
			}
		]
	};
}

/**
 * The ping that tells admins a request is waiting. A follow-up, not part of the
 * request itself: Discord doesn't notify for mentions in an edited message, and
 * the request is an edit of the deferred reply. Only this one role may be pinged.
 * The role must allow @mentions by anyone (or the app needs Mention All Roles).
 */
export function adminPing(role: string, name: string) {
	return {
		content: `🔔 <@&${role}>: a whitelist request for **${plain(name)}** is waiting above.`,
		allowed_mentions: { parse: [], roles: [role] }
	};
}
