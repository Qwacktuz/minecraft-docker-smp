import { expect, test } from 'vitest';
import { add, addRequest, check, checkRequests, dropRequest, has, MAX_REQUESTS, pending, remove, WhitelistError } from './whitelist';

test('check sorts, drops duplicates in any case, keeps the first spelling', () => {
	expect(check(['steve', 'Alex', 'Steve'])).toEqual(['Alex', 'steve']);
});

test('check refuses what scripts/whitelist.py refuses', () => {
	for (const bad of [[], ['no spaces'], ['x'.repeat(17)], [1], { Alex: 1 }, 'Alex'])
		expect(() => check(bad), JSON.stringify(bad)).toThrow(WhitelistError);
});

test('add, remove and has ignore case; the list is never emptied', () => {
	expect(add(['Alex'], 'Notch')).toEqual(['Alex', 'Notch']);
	expect(add(['Alex'], 'alex')).toEqual(['Alex']);
	expect(remove(['Alex', 'Notch'], 'notch')).toEqual(['Alex']);
	expect(has(['Alex'], 'ALEX')).toBe(true);
	expect(() => remove(['Alex'], 'Alex')).toThrow(/empty/);
	expect(() => remove(['Alex'], 'Steve')).toThrow(/not on the whitelist/);
	expect(() => add(['Alex'], 'bad name')).toThrow(WhitelistError);
});

const request = (name: string, at = 1) => ({ name, by: '42', by_name: 'u', at });

test('requests: one per name in any case, oldest first, malformed ones dropped', () => {
	const one = addRequest([], request('Notch', 2));
	expect(addRequest(one, request('notch', 3))).toBe(one);
	expect(addRequest(one, request('Alex', 1)).map((r) => r.name)).toEqual(['Alex', 'Notch']);
	expect(pending(one, 'NOTCH')).toMatchObject({ name: 'Notch' });
	expect(dropRequest(one, 'notch')).toEqual([]);
	expect(checkRequests([request('ok'), { name: 'bad name', by: '1', by_name: 'x', at: 1 }, null, 'x'])).toEqual([request('ok')]);
	expect(checkRequests({})).toEqual([]);
});

test('requests are capped', () => {
	const full = Array.from({ length: MAX_REQUESTS }, (_, i) => request(`p${i}`, i));
	expect(() => addRequest(full, request('Notch'))).toThrow(WhitelistError);
});
