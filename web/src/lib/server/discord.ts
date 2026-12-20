// The Discord bot's interactions (routes/discord/): what each /mc subcommand
// and button does. Slow work (pings, GitHub) runs after a deferred reply, in
// `later`, and edits the reply; run progress after a start or stop is left to
// the watchdog's RunProgress Durable Object (watchdog/src/progress-do.js),
// because a Worker may only work ~30 s after it answers.
import { dispatch, editInteraction, followUp, runsInFlight } from '../../../../watchdog/src/minecraft.js';
import { embeds, type Embed } from '../../../../watchdog/src/embeds.js';
import { progressEmbed } from '../../../../watchdog/src/progress.js';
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
	alreadyWhitelisted,
	backupsEmbed,
	boardEmbed,
	canStart,
	denied,
	failedEmbed,
	isAdmin,
	message,
	noSuchPlayer,
	plain,
	statusEmbed,
	stopConfirmation,
	subcommand,
	unwhitelisted,
	whitelisted,
	whitelistRequest,
	type Interaction,
	type Roles
} from '../discord';
import { current } from '../vps';
import { add, has, isName, remove } from '../whitelist';
import { getBackups } from './backups';
import type { Env } from './env';
import { getLeaderboard, getVps } from './published';
import { getStatusAndAddress } from './status';
import { applyNow, changeWhitelist, getWhitelist, minecraftName } from './whitelist';

type Later = (work: Promise<unknown>) => void;

const now = () => Math.floor(Date.now() / 1000);
const roles = (env: Env): Roles => ({ starter: env.DISCORD_STARTER_ROLE_ID, admin: env.DISCORD_ADMIN_ROLE_ID });
const refuse = (content: string) => ({ type: CHANNEL_MESSAGE, data: message(content, { ephemeral: true }) });

/**
 * Answers now (deferred: "thinking…"), then runs `work` and puts its embed in
 * the reply. An error becomes the reply too, so it never hangs at "thinking".
 */
function deferred(interaction: Interaction, later: Later, work: () => Promise<Embed>, ephemeral = false) {
	later(
		(async () => {
			let reply: Embed;
			try {
				reply = await work();
			} catch (e) {
				console.error(JSON.stringify({ event: 'discord-failed', error: (e as Error).message }));
				reply = failedEmbed("⚠️ That didn't work", (e as Error).message);
			}
			await editInteraction(interaction.application_id, interaction.token, '@original', embeds(reply));
		})().catch((e) => console.error(JSON.stringify({ event: 'discord-edit-failed', error: (e as Error).message })))
	);
	return { type: DEFERRED_CHANNEL_MESSAGE, data: ephemeral ? { flags: EPHEMERAL } : {} };
}

/**
 * Starts the Server workflow (like /admin's buttons), then hands the reply to
 * RunProgress. Returns the reply's first embed.
 */
async function startRun(env: Env, interaction: Interaction, action: 'start' | 'stop', messageId: string): Promise<Embed> {
	const user = interaction.member!.user;
	if ((await runsInFlight(env)) > 0) return failedEmbed('⏳ Already running', 'A start or stop is already running; wait for it to finish.');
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
	return progressEmbed({ action, by: user.id, host: env.HOST, run: null });
}

async function command(env: Env, interaction: Interaction, later: Later) {
	const sub = subcommand(interaction);
	const member = interaction.member;
	switch (sub?.name) {
		case 'status':
			return deferred(interaction, later, async () => {
				const [{ status, address }, vps] = await Promise.all([getStatusAndAddress(env), getVps(env).catch(() => null)]);
				return statusEmbed(status, env.HOST, current(vps, address), now());
			});
		case 'top':
			return deferred(interaction, later, async () => boardEmbed(await getLeaderboard(env), sub.options.board ?? 'play_hours', now()));
		case 'backups':
			if (!canStart(member, roles(env))) return refuse('Only the starter role and admins can see the backups.');
			return deferred(interaction, later, async () => backupsEmbed(await getBackups(env), now()), true);
		case 'start':
			if (!canStart(member, roles(env))) return refuse('Only the starter role and admins can start the server.');
			return deferred(interaction, later, () => startRun(env, interaction, 'start', '@original'));
		case 'whitelist': {
			const name = sub.options.name ?? '';
			if (!isName(name)) return refuse(`“${name}” isn't a Minecraft name.`);
			const by = member!.user.id;
			later(
				(async () => {
					const { application_id, token } = interaction;
					let reply: { content: string; embeds: Embed[]; components?: unknown[] };
					try {
						const real = await minecraftName(name);
						const names = await getWhitelist(env);
						if (!real) reply = noSuchPlayer(name);
						else if (names && has(names, real)) reply = alreadyWhitelisted(real);
						else reply = whitelistRequest(by, real);
					} catch (e) {
						reply = embeds(failedEmbed("⚠️ Couldn't check that name", (e as Error).message));
					}
					await editInteraction(application_id, token, '@original', reply);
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
				return unwhitelisted(name, member!.user.id, await applyNow(env));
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
			const id = await followUp(application_id, token, embeds(progressEmbed({ action: 'stop', by: interaction.member!.user.id, host: env.HOST, run: null })));
			let reply: Embed;
			try {
				reply = await startRun(env, interaction, 'stop', id);
			} catch (e) {
				reply = failedEmbed("⚠️ The stop didn't start", (e as Error).message);
			}
			await editInteraction(application_id, token, id, embeds(reply));
		})().catch((e) => console.error(JSON.stringify({ event: 'discord-stop-failed', error: (e as Error).message })))
	);
	return { type: UPDATE_MESSAGE, data: { content: 'Stop confirmed.', components: [] } };
}

/** Approve or Deny under a whitelist request: admins only. */
function whitelistDecision(env: Env, interaction: Interaction, later: Later, decision: string, name: string) {
	if (!isAdmin(interaction.member, roles(env))) return refuse('Only admins can approve or deny whitelist requests.');
	const admin = interaction.member!.user;
	if (decision === 'deny')
		return { type: UPDATE_MESSAGE, data: { ...embeds(denied(name, admin.id)), components: [] } };
	later(
		(async () => {
			const { application_id, token } = interaction;
			try {
				await changeWhitelist(env, (names) => add(names, name));
				console.log(JSON.stringify({ event: 'whitelist', name, discord_user: admin.username }));
				await editInteraction(application_id, token, '@original', { ...embeds(whitelisted(name, admin.id, await applyNow(env))), components: [] });
			} catch (e) {
				// The buttons stay, so it can be pressed again.
				await editInteraction(application_id, token, '@original', embeds(failedEmbed(`⚠️ Couldn't whitelist ${plain(name)}`, (e as Error).message)));
			}
		})().catch((e) => console.error(JSON.stringify({ event: 'discord-approve-failed', error: (e as Error).message })))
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
