// Discord embeds: the colored cards the webhook posts and the /mc bot's replies
// use. Shared by the watchdog and the web app (web/src/lib/discord.ts); bin/server
// builds its own with jq, with the same colors.
// https://discord.com/developers/docs/resources/message#embed-object

/** The bar on the embed's left, by what the message is about. */
export const COLORS = {
  up: 0x57f287, // green: online, done
  stopped: 0x99aab5, // grey: off, a normal stop
  failed: 0xed4245, // red: something went wrong
  warning: 0xfee75c, // yellow: about to change on its own (auto-stop, starting up)
  working: 0x5865f2, // blurple: a run in progress, a question for admins
  info: 0x2b2d31, // dark: lists (leaderboard, backups)
};

/**
 * One embed, with empty parts left out (Discord refuses an empty field value).
 * Mentions in an embed never ping, but every message also sends
 * allowed_mentions: { parse: [] }.
 */
export function embed({ title, description, color, url, fields = [], footer, thumbnail, timestamp }) {
  const kept = fields.filter((field) => field.value).map(({ name, value, inline = true }) => ({ name, value, inline }));
  return {
    ...(title && { title }),
    ...(description && { description }),
    ...(color !== undefined && { color }),
    ...(url && { url }),
    ...(kept.length && { fields: kept }),
    ...(footer && { footer: { text: footer } }),
    ...(thumbnail && { thumbnail: { url: thumbnail } }),
    ...(timestamp && { timestamp }),
  };
}

/** A message body that is only embeds: `content: ""` clears an earlier text when editing. */
export const embeds = (...list) => ({ content: "", embeds: list });
