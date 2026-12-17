// storage.json in the WEB bucket: every R2 bucket's size, measured by
// `bin/server vault` after each vault copy (scripts/storage.py), and what R2
// roughly charges for it. Pure, so it runs in tests.

export interface Bucket {
	/** backups, vault, world or web. */
	role: string;
	bucket: string;
	bytes: number;
	objects: number;
}

export interface Storage {
	/** Unix seconds. */
	measured: number;
	buckets: Bucket[];
}

/** R2's free tier: 10 GB-month of storage per account (GB = 10^9 bytes). */
export const FREE_BYTES = 10e9;
/** R2 Standard storage above the free tier, US dollars per GB-month. */
export const USD_PER_GB_MONTH = 0.015;

export interface StorageSummary {
	measured: number;
	buckets: Bucket[];
	totalBytes: number;
	/** Share of the free tier in use; over 1 means it's exceeded. */
	freeShare: number;
	/** US dollars a month for the storage above the free tier (0 within it). */
	monthlyUsd: number;
}

export function summarize(storage: Storage | null): StorageSummary | null {
	if (!storage || !Array.isArray(storage.buckets) || !storage.buckets.length) return null;
	const totalBytes = storage.buckets.reduce((sum, b) => sum + b.bytes, 0);
	return {
		measured: storage.measured,
		buckets: storage.buckets,
		totalBytes,
		freeShare: totalBytes / FREE_BYTES,
		monthlyUsd: (Math.max(0, totalBytes - FREE_BYTES) / 1e9) * USD_PER_GB_MONTH
	};
}

/** "1.99 GB", "456 MB", "12 KB" (decimal units, like R2's billing). */
export function size(bytes: number): string {
	if (bytes >= 1e9) return `${(bytes / 1e9).toFixed(2)} GB`;
	if (bytes >= 1e6) return `${Math.round(bytes / 1e6)} MB`;
	return `${Math.max(1, Math.round(bytes / 1e3))} KB`;
}

/** What each bucket holds, for the admin page. */
export const ROLES: Record<string, string> = {
	backups: 'restic backups',
	vault: 'locked copy of the backups',
	world: 'public world.zip and map',
	web: "this site's data"
};
