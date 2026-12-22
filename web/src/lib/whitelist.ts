// whitelist.json's rules, the same as scripts/whitelist.py (which deploy.sh and
// `bin/server whitelist` use): Minecraft names only, no duplicates in any case,
// sorted, never empty. Pure, so it runs in tests; R2 is in server/whitelist.ts.

const NAME = /^[A-Za-z0-9_]{1,16}$/;

export const isName = (name: string) => NAME.test(name);

export class WhitelistError extends Error {}

/** A checked list: sorted case-insensitively, duplicates dropped (first spelling kept). */
export function check(names: unknown): string[] {
	if (!Array.isArray(names) || !names.every((n) => typeof n === 'string'))
		throw new WhitelistError('whitelist.json must be a JSON list of names');
	const bad = names.filter((n) => !isName(n));
	if (bad.length) throw new WhitelistError(`not a Minecraft name: ${bad.join(', ')}`);
	const seen = new Set<string>();
	const unique = names.filter((n) => !seen.has(n.toLowerCase()) && seen.add(n.toLowerCase()));
	if (!unique.length) throw new WhitelistError('the whitelist would be empty');
	return unique.sort((a, b) => a.toLowerCase().localeCompare(b.toLowerCase()));
}

export const has = (names: string[], name: string) => names.some((n) => n.toLowerCase() === name.toLowerCase());

export const add = (names: string[], name: string) => check([...names, name]);

export function remove(names: string[], name: string): string[] {
	if (!has(names, name)) throw new WhitelistError(`${name} is not on the whitelist`);
	return check(names.filter((n) => n.toLowerCase() !== name.toLowerCase()));
}

// Pending whitelist requests (whitelist-requests.json in the web bucket): kept
// so a request isn't lost when its Discord message is deleted, and listed on
// /admin. One per name, in any case.

export interface WhitelistRequest {
	/** The player, as Mojang spells it. */
	name: string;
	/** Who asked: their Discord id and username. */
	by: string;
	by_name: string;
	/** When, in Unix seconds. */
	at: number;
}

/** At most this many wait at once, so a spammer can't grow the file without end. */
export const MAX_REQUESTS = 25;

/** A checked list of requests: anything malformed is dropped, oldest first. */
export function checkRequests(requests: unknown): WhitelistRequest[] {
	if (!Array.isArray(requests)) return [];
	return requests
		.filter(
			(r): r is WhitelistRequest =>
				!!r && typeof r.name === 'string' && isName(r.name) && typeof r.by === 'string' && typeof r.by_name === 'string' && Number.isFinite(r.at)
		)
		.sort((a, b) => a.at - b.at);
}

export const pending = (requests: WhitelistRequest[], name: string) =>
	requests.find((r) => r.name.toLowerCase() === name.toLowerCase()) ?? null;

export function addRequest(requests: WhitelistRequest[], request: WhitelistRequest): WhitelistRequest[] {
	if (pending(requests, request.name)) return requests;
	if (requests.length >= MAX_REQUESTS) throw new WhitelistError(`${MAX_REQUESTS} requests are already waiting; ask an admin`);
	return checkRequests([...requests, request]);
}

export const dropRequest = (requests: WhitelistRequest[], name: string) =>
	requests.filter((r) => r.name.toLowerCase() !== name.toLowerCase());
