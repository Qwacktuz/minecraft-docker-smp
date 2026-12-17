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
