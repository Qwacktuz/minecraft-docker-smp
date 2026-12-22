import { fail } from '@sveltejs/kit';
import { dispatch, runsInFlight } from '../../../../watchdog/src/minecraft.js';
import { env } from '#lib/server/env.ts';
import { getBackups } from '#lib/server/backups.ts';
import { getRuns } from '#lib/server/runs.ts';
import { getPlayers, getStorage, getVps } from '#lib/server/published.ts';
import { getStatusAndAddress } from '#lib/server/status.ts';
import { getUsage } from '#lib/server/usage.ts';
import { applyNow, changeRequests, changeWhitelist, getRequests, getWhitelist } from '#lib/server/whitelist.ts';
import { add, dropRequest, isName, pending, remove } from '#lib/whitelist.ts';
import { summarize } from '#lib/storage.ts';
import { current } from '#lib/vps.ts';
import type { Actions, PageServerLoad } from './$types';

export const load: PageServerLoad = async ({ locals }) => {
	const [{ status, address }, runs, backups, vps, players, usage, storage, whitelist, requests] = await Promise.all([
		getStatusAndAddress(env),
		getRuns(env).catch((e: Error) => e.message),
		getBackups(env).catch(() => null),
		getVps(env).catch(() => null),
		getPlayers(env).catch(() => null),
		getUsage(env).catch(() => null),
		getStorage(env).catch(() => null),
		getWhitelist(env).catch(() => null),
		getRequests(env).catch(() => [])
	]);
	return {
		admin: locals.admin,
		status,
		runs,
		backups,
		vps: current(vps, address),
		players,
		usage,
		storage: summarize(storage),
		whitelist,
		requests,
		host: env.HOST
	};
};

// Start/stop run the same GitHub workflow as the "Run workflow" button and the
// watchdog: bin/server on a runner, always from main.
async function run(action: 'start' | 'stop', admin?: string) {
	try {
		if ((await runsInFlight(env)) > 0)
			return fail(409, { message: 'A start or stop is already running; wait for it to finish.' });
		await dispatch(env, action);
	} catch (e) {
		return fail(502, { message: (e as Error).message });
	}
	console.log(JSON.stringify({ event: 'dispatch', action, admin }));
	return { message: `Requested a ${action}. It shows up below in a few seconds.` };
}

// whitelist.json in the web bucket (docs/discord-bot.md#the-whitelist), like
// `server whitelist add|remove` and the Discord bot. Adding a name also settles
// its pending /mc whitelist request; denying only drops the request.
async function editWhitelist(request: Request, action: 'add' | 'remove' | 'deny', admin?: string) {
	const name = String((await request.formData()).get('name') ?? '').trim();
	if (!isName(name)) return fail(400, { whitelist: `“${name}” isn't a Minecraft name.`, failed: true });
	try {
		if (action !== 'deny') await changeWhitelist(env, (names) => (action === 'add' ? add(names, name) : remove(names, name)));
		if (action !== 'remove') await changeRequests(env, (requests) => (pending(requests, name) ? dropRequest(requests, name) : requests));
	} catch (e) {
		return fail(400, { whitelist: (e as Error).message, failed: true });
	}
	console.log(JSON.stringify({ event: { add: 'whitelist', remove: 'unwhitelist', deny: 'whitelist-deny' }[action], name, admin }));
	if (action === 'deny') return { whitelist: `Denied the request for ${name}.` };
	return { whitelist: `${action === 'add' ? 'Added' : 'Removed'} ${name}. ${await applyNow(env)}` };
}

export const actions: Actions = {
	start: ({ locals }) => run('start', locals.admin),
	stop: ({ locals }) => run('stop', locals.admin),
	whitelistAdd: ({ request, locals }) => editWhitelist(request, 'add', locals.admin),
	whitelistRemove: ({ request, locals }) => editWhitelist(request, 'remove', locals.admin),
	whitelistDeny: ({ request, locals }) => editWhitelist(request, 'deny', locals.admin)
};
