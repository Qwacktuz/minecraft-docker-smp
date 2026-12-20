// Types for embeds.js, for the web app's TypeScript (web/). The Worker ignores this file.
export const COLORS: { up: number; stopped: number; failed: number; warning: number; working: number; info: number };
export interface EmbedField {
  name: string;
  value: string | null | undefined | false;
  inline?: boolean;
}
export interface Embed {
  title?: string;
  description?: string;
  color?: number;
  url?: string;
  fields?: { name: string; value: string; inline: boolean }[];
  footer?: { text: string };
  thumbnail?: { url: string };
  timestamp?: string;
}
export function embed(input: {
  title?: string;
  description?: string;
  color?: number;
  url?: string | null;
  fields?: EmbedField[];
  footer?: string;
  thumbnail?: string;
  timestamp?: string;
}): Embed;
export function embeds(...list: Embed[]): { content: string; embeds: Embed[] };
