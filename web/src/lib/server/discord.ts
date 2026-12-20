// The Discord bot's interactions (routes/discord/): what each /mc subcommand
// and button does. Slow work (pings, GitHub) runs after a deferred reply, in
// `later`, and edits the reply; run progress after a start or stop is left to
// the watchdog's RunProgress Durable Object (watchdog/src/progress-do.js),
// because a Worker may only work ~30 s after it answers.
import { dispatch, editInteraction, followUp, runsInFlight } from '../../../../watchdog/src/minecraft.js';
import { progressText } from '../../../../watchdog/src/progress.js';
import {
	APPLICATION_COMMAND,
	CHANNEL_MESSAGE,
	DEFERRED_CHANNEL_MESSAGE,
	DEFERRED_UPDATE_MESSAGE,
	EPHEMERAL,
	MESSAGE_COMPONENT,
	PING,
	PONG,
	STOP_BUTTON,
	UPDATE_MESSAGE,
	WHITELIST_BUTTON,
	adminPing,
	backupsText,
	boardText,
	canStart,
	isAdmin,
	message,
	plain,
	statusText,
	stopConfirmation,
	subcommand,
	whitelistRequest,
	type Interaction,
	type Roles
} from '../discord';
import { current } from '../vps';
import { add, addRequest, dropRequest, has, isName, pending, remove } from '../whitelist';
import { getBackups } from './backups';
import type { Env } from './env';
import { getLeaderboard, getVps } from './published';
import { getStatusAndAddress } from './status';
import { applyNow, changeRequests, changeWhitelist, getWhitelist, minecraftName } from './whitelist';

type Later = (work: Promise<unknown>) => void;

const now = () => Math.floor(Date.now() / 1000);
const roles = (env: Env): Roles => ({ starter: env.DISCORD_STARTER_ROLE_ID, admin: env.DISCORD_ADMIN_ROLE_ID });
const refuse = (content: string) => ({ type: CHANNEL_MESSAGE, data: message(content, { ephemeral: true }) });

/**
 * Answers now (deferred: "thinking…"), then runs `work` and puts its text in
 * the reply. An error becomes the reply too, so it never hangs at "thinking".
 */
function deferred(interaction: Interaction, later: Later, work: () => Promise<string>, ephemeral = false) {
	later(
		(async () => {
			let content: string;
			try {
				content = await work();
			} catch (e) {
				console.error(JSON.stringify({ event: 'discord-failed', error: (e as Error).message }));
				content = `⚠️ That didn't work: ${(e as Error).message}`;
			}
			await editInteraction(interaction.application_id, interaction.token, '@original', { content });
		})().catch((e) => console.error(JSON.stringify({ event: 'discord-edit-failed', error: (e as Error).message })))
	);
	return { type: DEFERRED_CHANNEL_MESSAGE, data: ephemeral ? { flags: EPHEMERAL } : {} };
}

/**
 * Starts the Server workflow (like /admin's buttons), then hands the reply to
 * RunProgress. Returns the reply's first text.
 */
async function startRun(env: Env, interaction: Interaction, action: 'start' | 'stop', messageId: string) {
	const user = interaction.member!.user;
	if ((await runsInFlight(env)) > 0) return '⏳ A start or stop is already running; wait for it to finish.';
	const since = new Date().toISOString();
	await dispatch(env, action);
	console.log(JSON.stringify({ event: 'dispatch', action, discord_user: user.username, discord_id: user.id }));
	try {
		const stub = env.PROGRESS.get(env.PROGRESS.newUniqueId());
		const response = await stub.fetch('https://progress/', {
			method: 'POST',
			body: JSON.stringify({ application_id: interaction.application_id, token: interaction.token, message: messageId, action, by: user.id, since })
		});
		if (!response.ok) throw new Error(`RunProgress answered ${response.status}`);
	} catch (e) {
		// The run goes on regardless; the reply just won't follow it.
		console.error(JSON.stringify({ event: 'progress-start-failed', error: (e as Error).message }));
	}
	return progressText({ action, by: user.id, host: env.HOST, run: null });
}

async function command(env: Env, interaction: Interaction, later: Later) {
	const sub = subcommand(interaction);
	const member = interaction.member;
	switch (sub?.name) {
		case 'status':
			return deferred(interaction, later, async () => {
				const [{ status, address }, vps] = await Promise.all([getStatusAndAddress(env), getVps(env).catch(() => null)]);
				return statusText(status, env.HOST, current(vps, address), now());
			});
		case 'top':
			return deferred(interaction, later, async () => boardText(await getLeaderboard(env), sub.options.board ?? 'play_hours', now()));
		case 'backups':
			if (!canStart(member, roles(env))) return refuse('Only the starter role and admins can see the backups.');
			return deferred(interaction, later, async () => backupsText(await getBackups(env), now()), true);
		case 'start':
			if (!canStart(member, roles(env))) return refuse('Only the starter role and admins can start the server.');
			return deferred(interaction, later, () => startRun(env, interaction, 'start', '@original'));
		case 'whitelist': {
			const name = sub.options.name ?? '';
			if (!isName(name)) return refuse(`“${name}” isn't a Minecraft name.`);
			const user = member!.user;
			later(
				(async () => {
					const { application_id, token } = interaction;
					let reply: { content: string; components?: unknown[] };
					let ping: string | null = null;
					try {
						const real = await minecraftName(name);
						const names = await getWhitelist(env);
						if (!real) reply = { content: `No Minecraft player is called **${plain(name)}**.` };
						else if (names && has(names, real)) reply = { content: `**${plain(real)}** is already whitelisted.` };
						else {
							// Saved first, so the request outlives its message. If it was already
							// waiting, it is posted again (the old message may be gone) without a ping.
							const request = { name: real, by: user.id, by_name: user.username, at: now() };
							let waiting = true;
							await changeRequests(env, (requests) => ((waiting = !!pending(requests, real)), addRequest(requests, request)));
							reply = whitelistRequest(user.id, real);
							if (!waiting && env.DISCORD_ADMIN_ROLE_ID) ping = real;
						}
					} catch (e) {
						reply = { content: `⚠️ Couldn't ask for that: ${(e as Error).message}` };
					}
					await editInteraction(application_id, token, '@original', reply);
					if (ping) await followUp(application_id, token, adminPing(env.DISCORD_ADMIN_ROLE_ID, ping));
				})().catch((e) => console.error(JSON.stringify({ event: 'discord-whitelist-failed', error: (e as Error).message })))
			);
			return { type: DEFERRED_CHANNEL_MESSAGE, data: {} };
		}
		case 'unwhitelist': {
			if (!isAdmin(member, roles(env))) return refuse('Only admins can take someone off the whitelist.');
			const name = sub.options.name ?? '';
			if (!isName(name)) return refuse(`“${name}” isn't a Minecraft name.`);
			return deferred(interaction, later, async () => {
				await changeWhitelist(env, (names) => remove(names, name));
				console.log(JSON.stringify({ event: 'unwhitelist', name, discord_user: member!.user.username }));
				return `🚫 **${plain(name)}** is off the whitelist (by <@${member!.user.id}>). ${await applyNow(env)}`;
			});
		}
		case 'stop':
			if (!isAdmin(member, roles(env))) return refuse('Only admins can stop the server. It also stops itself when nobody plays.');
			return { type: CHANNEL_MESSAGE, data: stopConfirmation() };
		default:
			return refuse('Unknown command.');
	}
}

/** The stop button: the confirmation goes away and a public message follows the run. */
function stopConfirmed(env: Env, interaction: Interaction, later: Later) {
	if (!isAdmin(interaction.member, roles(env))) return refuse('Only admins can stop the server.');
	later(
		(async () => {
			const { application_id, token } = interaction;
			// The follow-up is public; RunProgress edits it as the run goes.
			const id = await followUp(application_id, token, { content: progressText({ action: 'stop', by: interaction.member!.user.id, host: env.HOST, run: null }) });
			let content: string;
			try {
				content = await startRun(env, interaction, 'stop', id);
			} catch (e) {
				content = `⚠️ The stop didn't start: ${(e as Error).message}`;
			}
			await editInteraction(application_id, token, id, { content });
		})().catch((e) => console.error(JSON.stringify({ event: 'discord-stop-failed', error: (e as Error).message })))
	);
	return { type: UPDATE_MESSAGE, data: { content: 'Stop confirmed.', components: [] } };
}

/** Drops a pending request; a failure only logs, since the decision itself stands. */
async function forget(env: Env, name: string) {
	await changeRequests(env, (requests) => (pending(requests, name) ? dropRequest(requests, name) : requests)).catch((e) =>
		console.error(JSON.stringify({ event: 'whitelist-request-drop-failed', name, error: (e as Error).message }))
	);
}

/**
 * Approve or Deny under a whitelist request: admins only. The request may
 * already have been decided on /admin; the message then says what happened.
 */
function whitelistDecision(env: Env, interaction: Interaction, later: Later, decision: string, name: string) {
	if (!isAdmin(interaction.member, roles(env))) return refuse('Only admins can approve or deny whitelist requests.');
	const admin = interaction.member!.user;
	later(
		(async () => {
			const { application_id, token } = interaction;
			if (decision === 'deny') {
				const names = await getWhitelist(env).catch(() => null);
				await forget(env, name);
				const content =
					names && has(names, name)
						? `**${plain(name)}** is already whitelisted; take them off with \`/mc unwhitelist\` if that was a mistake.`
						: `❌ The request for **${plain(name)}** was denied by <@${admin.id}>.`;
				await editInteraction(application_id, token, '@original', { content, components: [] });
				return;
			}
			try {
				const before = await getWhitelist(env);
				if (before && has(before, name)) {
					// Approved on /admin (or added some other way) in the meantime.
					await forget(env, name);
					await editInteraction(application_id, token, '@original', { content: `✅ **${plain(name)}** is already whitelisted.`, components: [] });
					return;
				}
				await changeWhitelist(env, (names) => add(names, name));
				console.log(JSON.stringify({ event: 'whitelist', name, discord_user: admin.username }));
				await forget(env, name);
				await editInteraction(application_id, token, '@original', {
					content: `✅ **${plain(name)}** is whitelisted (approved by <@${admin.id}>). ${await applyNow(env)}`,
					components: []
				});
			} catch (e) {
				// The buttons stay, so it can be pressed again.
				await editInteraction(application_id, token, '@original', {
					content: `⚠️ Couldn't whitelist **${plain(name)}**: ${(e as Error).message}`
				});
			}
		})().catch((e) => console.error(JSON.stringify({ event: 'discord-decision-failed', error: (e as Error).message })))
	);
	return { type: DEFERRED_UPDATE_MESSAGE };
}

/** The reply to one signed interaction (routes/discord/+server.ts checked the signature). */
export function handle(env: Env, interaction: Interaction, later: Later) {
	if (interaction.type === PING) return { type: PONG };
	// Only in our own server: a DM or another guild has other roles.
	if (!interaction.member || interaction.guild_id !== env.DISCORD_GUILD_ID) return refuse('This bot only works in the SMP\'s Discord server.');
	if (interaction.type === APPLICATION_COMMAND && interaction.data?.name === 'mc') return command(env, interaction, later);
	if (interaction.type === MESSAGE_COMPONENT && interaction.data?.custom_id === STOP_BUTTON) return stopConfirmed(env, interaction, later);
	const button = interaction.type === MESSAGE_COMPONENT ? WHITELIST_BUTTON.exec(interaction.data?.custom_id ?? '') : null;
	if (button) return whitelistDecision(env, interaction, later, button[1], button[2]);
	return refuse('Unknown command.');
}
