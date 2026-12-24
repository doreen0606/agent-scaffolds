// Cloudflare Access JWT verification for a Worker. Copy as-is; do not re-implement.
// Adapted from taiwan-fin-hub (MIT). Runs on Workers and Node 22+ (WebCrypto + fetch).
//
// Checks: RS256 signature against the team's JWKS, issuer == TEAM_DOMAIN, audience in
// POLICY_AUD/POLICY_AUDS, exp in the future, nbf in the past. Any failure -> not ok.

export interface AccessAuthEnv {
  TEAM_DOMAIN?: string;
  POLICY_AUD?: string;
  POLICY_AUDS?: string;
}

export type AccessResult =
  | { ok: true; email?: string }
  | { ok: false; status: 401 | 503; message: string };

type JwtHeader = { alg?: string; kid?: string };
type JwtPayload = {
  aud?: string | string[];
  email?: string;
  exp?: number;
  iss?: string;
  nbf?: number;
};
type Jwks = { keys: Array<JsonWebKey & { kid?: string }> };

// Values the Deploy to Cloudflare form is pre-filled with. Treat them as "not configured"
// so a half-finished deploy fails closed with a clear message instead of a vague 401.
export const PLACEHOLDER_VALUES = new Set([
  "",
  "https://placeholder.invalid",
  "placeholder.invalid",
  "temporary-placeholder",
]);

// Cloudflare rotates Access signing keys rarely; one hour bounds staleness, and an unknown
// kid forces a refetch so a rotation never locks users out for the full hour. Forced refetches
// are limited to one per minute so unauthenticated junk tokens cannot amplify into JWKS fetches.
const JWKS_CACHE_MS = 60 * 60 * 1000;
const FORCED_REFRESH_INTERVAL_MS = 60 * 1000;
let cachedJwks: { url: string; expiresAt: number; value: Jwks } | undefined;
let lastForcedRefresh = 0;

export function resetJwksCache() {
  cachedJwks = undefined;
  lastForcedRefresh = 0;
}

export function accessConfigProblem(env: AccessAuthEnv): string | undefined {
  if (PLACEHOLDER_VALUES.has((env.TEAM_DOMAIN ?? "").trim())) {
    return "TEAM_DOMAIN is not configured. Enable Cloudflare Access on the Worker and set it.";
  }
  if (acceptedAudiences(env).length === 0) {
    return "POLICY_AUD is not configured. Copy the Access application's AUD tag into it.";
  }
  return undefined;
}

export async function verifyAccessRequest(
  request: Request,
  env: AccessAuthEnv,
): Promise<AccessResult> {
  const problem = accessConfigProblem(env);
  if (problem) return { ok: false, status: 503, message: problem };

  const token = tokenFromRequest(request);
  if (!token) {
    return { ok: false, status: 401, message: "Cloudflare Access JWT is required." };
  }
  try {
    const payload = await verifyJwt(token, env);
    return { ok: true, email: payload.email };
  } catch {
    // Never echo the reason: it helps an attacker tune forged tokens.
    return { ok: false, status: 401, message: "Cloudflare Access JWT is invalid." };
  }
}

function tokenFromRequest(request: Request) {
  const header = request.headers.get("Cf-Access-Jwt-Assertion");
  if (header) return header;
  for (const part of (request.headers.get("Cookie") ?? "").split(";")) {
    const [name, ...value] = part.trim().split("=");
    if (name === "CF_Authorization") return value.join("=");
  }
  return undefined;
}

async function verifyJwt(token: string, env: AccessAuthEnv): Promise<JwtPayload> {
  const parts = token.split(".");
  if (parts.length !== 3) throw new Error("Malformed JWT.");
  const [encodedHeader, encodedPayload, encodedSignature] = parts as [string, string, string];
  const header = JSON.parse(base64UrlToString(encodedHeader)) as JwtHeader;
  const payload = JSON.parse(base64UrlToString(encodedPayload)) as JwtPayload;

  // Pin the algorithm: accepting the header's alg blindly enables "alg: none" and HS/RS confusion.
  if (header.alg !== "RS256" || !header.kid) throw new Error("Unsupported JWT header.");

  const teamDomain = normalizeTeamDomain(env.TEAM_DOMAIN ?? "");
  const jwk = await signingKey(teamDomain, header.kid);
  const key = await crypto.subtle.importKey(
    "jwk",
    jwk,
    { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" },
    false,
    ["verify"],
  );
  const valid = await crypto.subtle.verify(
    { name: "RSASSA-PKCS1-v1_5" },
    key,
    base64UrlToBytes(encodedSignature),
    new TextEncoder().encode(`${encodedHeader}.${encodedPayload}`),
  );
  if (!valid) throw new Error("Invalid JWT signature.");

  const now = Math.floor(Date.now() / 1000);
  if (payload.iss !== teamDomain) throw new Error("Invalid issuer.");
  const audiences = Array.isArray(payload.aud) ? payload.aud : payload.aud ? [payload.aud] : [];
  if (!audiences.some((aud) => acceptedAudiences(env).includes(aud))) {
    throw new Error("Invalid audience.");
  }
  if (typeof payload.exp !== "number" || payload.exp <= now) throw new Error("Expired.");
  if (typeof payload.nbf === "number" && payload.nbf > now) throw new Error("Not yet valid.");
  return payload;
}

async function signingKey(teamDomain: string, kid: string) {
  let jwks = await fetchJwks(teamDomain, false);
  let jwk = jwks.keys.find((key) => key.kid === kid);
  if (!jwk && Date.now() - lastForcedRefresh >= FORCED_REFRESH_INTERVAL_MS) {
    lastForcedRefresh = Date.now();
    jwks = await fetchJwks(teamDomain, true);
    jwk = jwks.keys.find((key) => key.kid === kid);
  }
  if (!jwk) throw new Error("Signing key not found.");
  return jwk;
}

async function fetchJwks(teamDomain: string, forceRefresh: boolean): Promise<Jwks> {
  const url = `${teamDomain}/cdn-cgi/access/certs`;
  const now = Date.now();
  if (!forceRefresh && cachedJwks?.url === url && cachedJwks.expiresAt > now) {
    return cachedJwks.value;
  }
  const response = await fetch(url);
  if (!response.ok) throw new Error("Could not fetch Access signing keys.");
  const value = (await response.json()) as Jwks;
  cachedJwks = { url, expiresAt: now + JWKS_CACHE_MS, value };
  return value;
}

function normalizeTeamDomain(value: string) {
  const trimmed = value.trim().replace(/\/+$/, "");
  return trimmed.startsWith("https://") ? trimmed : `https://${trimmed}`;
}

function acceptedAudiences(env: AccessAuthEnv) {
  return [env.POLICY_AUD, env.POLICY_AUDS]
    .flatMap((value) => value?.split(/[\s,]+/) ?? [])
    .map((value) => value.trim())
    .filter((value) => value.length > 0 && !PLACEHOLDER_VALUES.has(value));
}

function base64UrlToString(value: string) {
  return new TextDecoder().decode(base64UrlToBytes(value));
}

function base64UrlToBytes(value: string) {
  const normalized = value.replace(/-/g, "+").replace(/_/g, "/");
  const padded = normalized.padEnd(Math.ceil(normalized.length / 4) * 4, "=");
  return Uint8Array.from(atob(padded), (char) => char.charCodeAt(0));
}
