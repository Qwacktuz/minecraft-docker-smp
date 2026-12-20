// whitelist.json in the WEB bucket (docs/discord-bot.md#the-whitelist): read,
// and changed with a conditional put, so two edits at once can't lose one.
// scripts/deploy.sh hands it to the game at every start.
import { dispatch, runsInFlight } from '../../../../watchdog/src/minecraft.js';
import { check, checkRequests, WhitelistError, type WhitelistRequest } from '../whitelist';
import type { Env } from './env';
import { getStatus } from './status';

const KEY = 'whitelist.json';

export async function getWhitelist(env: Env): Promise<string[] | null> {
	const object = await env.WEB.get(KEY);
	return object ? check(await object.json()) : null;
}

/**
 * Applies `change` to the list and saves it, retrying when someone else saved
 * in between. Returns the new list. Refuses when there is no whitelist.json
 * yet: the Worker never creates one from nothing.
 */
export async function changeWhitelist(env: Env, change: (names: string[]) => string[]): Promise<string[]> {
	for (let attempt = 0; attempt < 3; attempt++) {
		const object = await env.WEB.get(KEY);
		if (!object) throw new WhitelistError('there is no whitelist.json yet (docs/discord-bot.md#the-whitelist)');
		const names = change(check(await object.json()));
		const saved = await env.WEB.put(KEY, JSON.stringify(names) + '\n', {
			onlyIf: { etagMatches: object.etag },
			httpMetadata: { contentType: 'application/json' }
		});
		if (saved) {
			console.log(JSON.stringify({ event: 'whitelist-saved', count: names.length }));
			return names;
		}
	}
	throw new WhitelistError('the whitelist kept changing; try again');
}

const REQUESTS = 'whitelist-requests.json';

/** The pending whitelist requests; none when the file isn't there yet. */
export async function getRequests(env: Env): Promise<WhitelistRequest[]> {
	const object = await env.WEB.get(REQUESTS);
	return object ? checkRequests(await object.json().catch(() => null)) : [];
}

/**
 * Applies `change` to the pending requests and saves them, retrying when
 * someone else saved in between, like changeWhitelist. Unlike whitelist.json,
 * the file may be created: an empty list is a fine start.
 */
export async function changeRequests(
	env: Env,
	change: (requests: WhitelistRequest[]) => WhitelistRequest[]
): Promise<WhitelistRequest[]> {
	for (let attempt = 0; attempt < 3; attempt++) {
		const object = await env.WEB.get(REQUESTS);
		const requests = object ? checkRequests(await object.json().catch(() => null)) : [];
		const changed = change(requests);
		if (changed === requests) return requests;
		const saved = await env.WEB.put(REQUESTS, JSON.stringify(changed, null, 1) + '\n', {
			// Only over the version we read. The very first write is unconditional:
			// two first requests within the same instant could lose one, once.
			...(object && { onlyIf: { etagMatches: object.etag } }),
			httpMetadata: { contentType: 'application/json' }
		});
		if (saved) return changed;
	}
	throw new WhitelistError('the request list kept changing; try again');
}

/**
 * The player's name as Mojang spells it, via playerdb.co: null when there is no
 * such player. Throws when the lookup itself fails.
 */
export async function minecraftName(name: string): Promise<string | null> {
	const response = await fetch(`https://playerdb.co/api/player/minecraft/${encodeURIComponent(name)}`, {
		headers: { 'user-agent': 'mc-smp-worker' }
	});
	if (response.status >= 500) throw new Error(`the name lookup failed (${response.status})`);
	const body = (await response.json().catch(() => null)) as { success?: boolean; data?: { player?: { username?: string } } } | null;
	return body?.success && body.data?.player?.username ? body.data.player.username : null;
}

/**
 * After a change: when the game is up, starts the Server workflow with
 * action=whitelist, which puts whitelist.json into the game over RCON without a
 * restart (scripts/whitelist-apply.sh). Returns how the change takes effect, for
 * the reply. Never while another run is queued or running: GitHub cancels a
 * pending run of the same group, and that could be a start. A running start
 * reads the new list anyway.
 */
export async function applyNow(env: Env): Promise<string> {
	try {
		if ((await getStatus(env)).state !== 'online') return 'It applies at the next start.';
		if ((await runsInFlight(env)) > 0) return 'A start or stop is running; it applies at the next start.';
		await dispatch(env, 'whitelist');
		console.log(JSON.stringify({ event: 'dispatch', action: 'whitelist' }));
		return 'Applying it to the running server now (about a minute).';
	} catch (e) {
		console.error(JSON.stringify({ event: 'whitelist-apply-failed', error: (e as Error).message }));
		return "It applies at the next start (couldn't apply it now).";
	}
}
