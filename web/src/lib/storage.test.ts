import { expect, test } from 'vitest';
import { FREE_BYTES, size, summarize } from './storage';

const bucket = (role: string, bytes: number) => ({ role, bucket: `b-${role}`, bytes, objects: 1 });

test('within the free tier costs nothing', () => {
	const summary = summarize({ measured: 1, buckets: [bucket('backups', 2e9), bucket('vault', 3e9)] });
	expect(summary?.totalBytes).toBe(5e9);
	expect(summary?.freeShare).toBeCloseTo(0.5);
	expect(summary?.monthlyUsd).toBe(0);
});

test('only the storage above the free tier is charged', () => {
	const summary = summarize({ measured: 1, buckets: [bucket('backups', FREE_BYTES), bucket('world', 20e9)] });
	expect(summary?.freeShare).toBeCloseTo(3);
	expect(summary?.monthlyUsd).toBeCloseTo(20 * 0.015);
});

test('nothing measured is no summary', () => {
	expect(summarize(null)).toBeNull();
	expect(summarize({ measured: 1, buckets: [] })).toBeNull();
	expect(summarize({ measured: 1 } as never)).toBeNull();
});

test('sizes in decimal units', () => {
	expect(size(1_991_000_000)).toBe('1.99 GB');
	expect(size(456_400_000)).toBe('456 MB');
	expect(size(12_345)).toBe('12 KB');
	expect(size(10)).toBe('1 KB');
});
