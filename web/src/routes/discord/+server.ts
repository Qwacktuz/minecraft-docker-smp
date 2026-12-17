import { error, json } from '@sveltejs/kit';
import { verifySignature, type Interaction } from '#lib/discord.ts';
import { handle } from '#lib/server/discord.ts';
import { env } from '#lib/server/env.ts';
import type { RequestHandler } from './$types';

// Discord's Interactions Endpoint URL (docs/discord-bot.md). Not behind
// Cloudflare Access: Discord's Ed25519 signature on each request is the auth,
// and who may do what is checked per member in lib/server/discord.ts.
export const POST: RequestHandler = async ({ request, platform }) => {
	if (!/^[0-9a-f]{64}$/i.test(env.DISCORD_PUBLIC_KEY ?? '')) error(404, 'The Discord bot is not set up.');
	const body = await request.text();
	const signed = await verifySignature(
		env.DISCORD_PUBLIC_KEY,
		request.headers.get('x-signature-ed25519'),
		request.headers.get('x-signature-timestamp'),
		body
	);
	if (!signed) return new Response('invalid request signature', { status: 401 });
	const later = (work: Promise<unknown>) => (platform?.context ? platform.context.waitUntil(work) : void work);
	return json(await handle(env, JSON.parse(body) as Interaction, later));
};
