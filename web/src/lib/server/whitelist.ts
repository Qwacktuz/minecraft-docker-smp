// whitelist.json in the WEB bucket (docs/discord-bot.md#the-whitelist): read,
// and changed with a conditional put, so two edits at once can't lose one.
// scripts/deploy.sh hands it to the game at every start.
import { check, WhitelistError } from '../whitelist';
import type { Env } from './env';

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
