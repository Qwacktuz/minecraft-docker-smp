// The Worker's bindings and vars (web/wrangler.toml). adapter-cloudflare gives
// them through `cloudflare:workers`, in `npm run dev` too (local KV and R2).
import { env as bindings } from 'cloudflare:workers';
import type { DurableObjectNamespace, KVNamespace, R2Bucket } from '@cloudflare/workers-types';

export interface Env {
	HOST: string;
	PORT: string;
	IDLE_MINUTES: string;
	MAX_DAYS: string;
	REPO: string;
	WORKFLOW: string;
	WORLD_URL: string;
	MAP_URL: string;
	/** Euros per hour per server type ([vars.HOURLY_PRICES_EUR]). */
	HOURLY_PRICES_EUR: Record<string, number>;
	ACCESS_TEAM_DOMAIN: string;
	ACCESS_AUD: string;
	/** A secret: `wrangler secret put GITHUB_TOKEN` (server web), or .dev.vars. */
	GITHUB_TOKEN: string;
	/** The Discord bot (docs/discord-bot.md): the application's public key and the guild's ids, all public. */
	DISCORD_PUBLIC_KEY: string;
	DISCORD_GUILD_ID: string;
	DISCORD_STARTER_ROLE_ID: string;
	DISCORD_ADMIN_ROLE_ID: string;
	STATE: KVNamespace;
	/** The watchdog's RunProgress Durable Object: follows a run for the Discord bot. */
	PROGRESS: DurableObjectNamespace;
	WEB: R2Bucket;
}

export const env = bindings as unknown as Env;
