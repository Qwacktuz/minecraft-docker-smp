import { expect, test } from 'vitest';
import { add, check, has, remove, WhitelistError } from './whitelist';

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
