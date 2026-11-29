// These mirror the limits enforced by the contract. The contract is the authority; the site
// only uses them to explain what will happen before a person signs.
export const MAX_REQUIREMENTS = 12;
export const RESERVED_SLOTS = 2;
export const PROPOSAL_QUOTA = 3;
export const SUBJECTS_PER_ACCOUNT = 3;
export const MAX_SUBJECTS = 24;
export const MAX_CURATORS = 3;

export type Verdict = "PASS" | "FAIL" | "UNCLEAR";

export interface Requirement {
  id: string;
  text: string;
}
export interface StandardVersion {
  version: number;
  note: string;
  amendment_id: number;
  requirements: Requirement[];
  fingerprint: string;
}
export interface Standard {
  id: number;
  title: string;
  description: string;
  maintainer: string;
  curators: string[];
  open: boolean;
  current_version: number;
  versions: StandardVersion[];
}
export interface AccountStatus {
  is_maintainer: boolean;
  is_curator: boolean;
  is_staff: boolean;
  can_propose: boolean;
  proposals_used: number;
  proposals_left: number | null;
  subjects_held: number;
  subjects_left: number | null;
  registry_slots_left: number;
}
export interface StandardSummary {
  id: number;
  title: string;
  description: string;
  maintainer: string;
  current_version: number;
  requirement_count: number;
  open: boolean;
}
export interface Amendment {
  id: number;
  standard_id: number;
  proposer: string;
  action: "add" | "edit" | "remove" | "revert";
  req_id: string;
  old_text: string;
  new_text: string;
  reason: string;
  evidence_url: string;
  ruling: "JUSTIFIED" | "NOT_JUSTIFIED" | "UNCLEAR" | "MAINTAINER";
  ruling_reason: string;
  resulting_version: number;
}
export interface AttestationRow {
  id: string;
  text: string;
  url: string;
  verdict: Verdict;
  reason: string;
}
export interface Attestation {
  id: number;
  standard_id: number;
  standard_title: string;
  standard_version: number;
  latest_version: number;
  is_current: boolean;
  standard_fingerprint: string;
  subject: string;
  attester: string;
  status: Verdict;
  pass_count: number;
  total: number;
  results: AttestationRow[];
}

/** One requirement per line; blank lines and list markers are ignored. */
export function parseRequirementLines(text: string): string[] {
  return text
    .split("\n")
    .map((line) => line.replace(/^\s*(?:[-*•]|\d+[.)])\s+/, "").trim())
    .filter((line) => line.length > 0);
}

export function validateRequirements(lines: string[]): string | null {
  if (lines.length === 0) return "Add at least one requirement.";
  if (lines.length > MAX_REQUIREMENTS) return `Use at most ${MAX_REQUIREMENTS} requirements.`;
  if (lines.some((l) => l.length > 400)) return "Keep each requirement under 400 characters.";
  return null;
}

export function isHttpUrl(value: string): boolean {
  const v = value.trim();
  return /^https?:\/\/\S+$/i.test(v) && v.length <= 300;
}

/** Returns a message for the first missing or malformed evidence link, else null. */
export function validateEvidence(reqs: Requirement[], urls: Record<string, string>): string | null {
  for (const r of reqs) {
    const v = (urls[r.id] ?? "").trim();
    if (!v) return `Add an evidence link for “${r.text}”.`;
    if (!isHttpUrl(v)) return `The link for “${r.text}” must start with http:// or https://.`;
  }
  return null;
}

export function buildEvidenceJson(reqs: Requirement[], urls: Record<string, string>): string {
  const out: Record<string, string> = {};
  for (const r of reqs) out[r.id] = (urls[r.id] ?? "").trim();
  return JSON.stringify(out);
}

export function shortAddress(address: string): string {
  if (!address || address.length < 12) return address;
  return `${address.slice(0, 6)}…${address.slice(-4)}`;
}

export function versionBadge(attestedVersion: number, latestVersion: number): string {
  return attestedVersion === latestVersion
    ? `v${attestedVersion}, current`
    : `v${attestedVersion}, now at v${latestVersion}`;
}

export function statusLabel(status: Verdict): string {
  if (status === "PASS") return "Meets the standard";
  if (status === "FAIL") return "Does not meet it";
  return "Not enough evidence";
}

export function shortFingerprint(fp: string): string {
  return fp ? fp.slice(0, 10) : "";
}

export type RegistryFilter = "all" | "meets" | "gaps" | "current" | "outdated";

/** Search by site or standard name, then narrow by ruling or version freshness. */
export function filterRegistry(items: Attestation[], query: string, filter: RegistryFilter): Attestation[] {
  const q = query.trim().toLowerCase();
  return items.filter((a) => {
    if (q && !a.subject.toLowerCase().includes(q) && !a.standard_title.toLowerCase().includes(q)) return false;
    if (filter === "meets") return a.status === "PASS";
    if (filter === "gaps") return a.status !== "PASS";
    if (filter === "current") return a.is_current;
    if (filter === "outdated") return !a.is_current;
    return true;
  });
}

export function sameAddress(a: string, b: string): boolean {
  return !!a && !!b && a.toLowerCase() === b.toLowerCase();
}

/** How many requirement slots an outside account can still add into. */
export function publicSlotsLeft(requirementCount: number): number {
  return Math.max(MAX_REQUIREMENTS - RESERVED_SLOTS - requirementCount, 0);
}

export function isValidAddress(value: string): boolean {
  return /^0x[0-9a-fA-F]{40}$/.test(value.trim());
}

/** Turn raw wallet / node errors into something a person can act on. */
export function explainError(error: unknown): string {
  const raw = error instanceof Error ? error.message : String(error ?? "");
  const lower = raw.toLowerCase();
  if (lower.includes("user rejected") || lower.includes("user denied"))
    return "You cancelled the request in your wallet.";
  if (lower.includes("no account"))
    return "Connect your wallet first, then try again.";
  if (lower.includes("budgettoolow") || lower.includes("budget too low"))
    return "The fee budget was too low for this action. Try again; the site re-estimates the fee each time.";
  if (lower.includes("insufficient funds") || lower.includes("insufficient balance"))
    return "Your wallet does not have enough test GEN for the fee. Add test GEN in Studio, then try again.";
  if (lower.includes("chain id") || lower.includes("wrong chain") || lower.includes("invalidchainid"))
    return "Your wallet is on a different network. Disconnect and connect again so it switches to the right one.";
  if (lower.includes("nonce"))
    return "The wallet is still processing an earlier transaction. Wait a moment and try again.";
  if (lower.includes("timeout") || lower.includes("timed out"))
    return "The network took too long to confirm. Check the registry in a minute; the action may still have gone through.";
  if (lower.includes("does not exist")) return "That standard does not exist on this contract.";
  const m = raw.match(/Exception: ([^\n]+)/);
  return (m ? m[1] : raw).slice(0, 240) || "Something went wrong. Please try again.";
}
