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
	EPHEMERAL,
	MESSAGE_COMPONENT,
	PING,
	PONG,
	STOP_BUTTON,
	UPDATE_MESSAGE,
	backupsText,
	boardText,
	canStart,
	isAdmin,
	message,
	statusText,
	stopConfirmation,
	subcommand,
	type Interaction,
	type Roles
} from '../discord';
import { current } from '../vps';
import { getBackups } from './backups';
import type { Env } from './env';
import { getLeaderboard, getVps } from './published';
import { getStatusAndAddress } from './status';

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

/** The reply to one signed interaction (routes/discord/+server.ts checked the signature). */
export function handle(env: Env, interaction: Interaction, later: Later) {
	if (interaction.type === PING) return { type: PONG };
	// Only in our own server: a DM or another guild has other roles.
	if (!interaction.member || interaction.guild_id !== env.DISCORD_GUILD_ID) return refuse('This bot only works in the SMP\'s Discord server.');
	if (interaction.type === APPLICATION_COMMAND && interaction.data?.name === 'mc') return command(env, interaction, later);
	if (interaction.type === MESSAGE_COMPONENT && interaction.data?.custom_id === STOP_BUTTON) return stopConfirmed(env, interaction, later);
	return refuse('Unknown command.');
}
