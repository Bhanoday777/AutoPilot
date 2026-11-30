/**
 * Defence in depth: the API already redacts secrets and absolute paths, but anything the UI shows
 * from the backend goes through here too, so a gap on the server never reaches the screen.
 */
const SECRET_PATTERNS: RegExp[] = [
  /\bgsk_[A-Za-z0-9]{8,}/g,
  /\bsk-or-[A-Za-z0-9-]{8,}/g,
  /\bsk-[A-Za-z0-9]{20,}/g,
  /\bgithub_pat_[A-Za-z0-9_]{8,}/g,
  /\bgh[pousr]_[A-Za-z0-9]{8,}/g,
  /\bAIza[0-9A-Za-z_-]{20,}/g,
  /\bBearer\s+[A-Za-z0-9._~+/=-]{16,}/g,
];

// C:\Users\name\..., C:/Users/name/..., /home/name/..., /Users/name/... (also with doubled backslashes)
const HOME_PATH = /(?:\b[A-Za-z]:(?:\\{1,2}|\/)(?:Users|Documents and Settings)(?:\\{1,2}|\/)[^\\/\s"'`]+|\/(?:home|Users)\/[^/\s"'`]+)((?:(?:\\{1,2}|\/)[^\\/\s"'`:]+)*)/gi;

export function sanitize(text: string | null | undefined): string {
  if (!text) return "";
  let out = text;
  for (const re of SECRET_PATTERNS) out = out.replace(re, "***");
  out = out.replace(/\borg_[A-Za-z0-9]{10,}/g, "org_***");
  out = out.replace(HOME_PATH, (_m, rest: string) => {
    const parts = rest.split(/\\{1,2}|\//).filter(Boolean);
    return `<local>/${parts.at(-1) ?? ""}`.replace(/\/$/, "");
  });
  return out;
}
