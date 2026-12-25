// Fail-closed request gate: every API request must carry a valid Cloudflare Access JWT,
// except (a) localhost while LOCAL_DEV_MODE is on, (b) read-only requests in DEMO_MODE when
// the app proves the bound data is demo-only. Each exception needs two independent conditions,
// so one env flag can never open a deployed Worker that holds real data.
// Framework-agnostic: returns a Response to send, or null to continue.
//
// Hono:   api.use("*", async (c, next) => (await accessGate(c.req.raw, c.env)) ?? next());
// Plain:  const denied = await accessGate(request, env); if (denied) return denied;
// Demo:   accessGate(request, env, { isDemoData: async (env) => (await env.DB.prepare(
//           "SELECT value FROM settings WHERE key = 'demo_dataset'").first("value")) === "true" })

import { type AccessAuthEnv, verifyAccessRequest } from "./access-auth";

export interface GateEnv extends AccessAuthEnv {
  DEMO_MODE?: string | boolean;
  LOCAL_DEV_MODE?: string | boolean;
}

const LOCAL_HOSTS = new Set(["localhost", "127.0.0.1", "[::1]"]);
const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

export function isEnabled(value: string | boolean | undefined) {
  if (value === true) return true;
  return typeof value === "string" && ["1", "true", "yes", "on"].includes(value.trim().toLowerCase());
}

export interface GateOptions<E extends GateEnv> {
  /** Return true only if the bound storage holds demo data (e.g. a marker row the seed script writes). */
  isDemoData?: (env: E) => Promise<boolean>;
}

export async function accessGate<E extends GateEnv>(
  request: Request,
  env: E,
  options: GateOptions<E> = {},
): Promise<Response | null> {
  // Both conditions are required: a flag alone must never open a deployed Worker.
  if (isEnabled(env.LOCAL_DEV_MODE) && LOCAL_HOSTS.has(new URL(request.url).hostname)) {
    return null;
  }
  if (isEnabled(env.DEMO_MODE)) {
    // Without proof the data is demo-only, DEMO_MODE is ignored and the request is gated normally.
    const isDemo = options.isDemoData ? await options.isDemoData(env).catch(() => false) : false;
    if (isDemo) {
      return SAFE_METHODS.has(request.method) ? null : json(403, "FORBIDDEN", "Demo mode is read-only.");
    }
  }
  const result = await verifyAccessRequest(request, env);
  if (result.ok) return null;
  return json(result.status, result.status === 503 ? "NOT_CONFIGURED" : "UNAUTHORIZED", result.message);
}

function json(status: number, code: string, message: string) {
  return Response.json({ success: false, error: { code, message } }, { status });
}
