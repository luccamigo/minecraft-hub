import type {
  ActionResult,
  HealthStatus,
  ServerAction,
  ServerDetail,
  ServerMetrics,
  ServerSummary,
  UserSession,
} from "./types";

export class ApiError extends Error {
  readonly status: number;
  readonly code?: string;

  constructor(message: string, status: number, code?: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

type JsonRecord = Record<string, unknown>;

function asRecord(value: unknown): JsonRecord | null {
  return value && typeof value === "object" && !Array.isArray(value)
    ? (value as JsonRecord)
    : null;
}

const EMPTY_DISPLAY_SENTINELS = new Set([
  "false",
  "none",
  "null",
  "n/a",
  "undefined",
]);

function asString(value: unknown): string | null {
  return typeof value === "string" && value.trim().length > 0 ? value : null;
}

function asDisplayString(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const trimmed = value.trim();
  if (!trimmed || EMPTY_DISPLAY_SENTINELS.has(trimmed.toLowerCase())) {
    return null;
  }
  return trimmed;
}

export function resolveApiUrl(
  path: string,
  baseUrl: string | undefined = import.meta.env.VITE_API_BASE_URL,
): string {
  const trimmed =
    typeof baseUrl === "string" ? baseUrl.trim().replace(/\/+$/, "") : "";
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  if (!trimmed) return normalizedPath;
  return `${trimmed}${normalizedPath}`;
}

function asId(value: unknown): string | undefined {
  if (typeof value === "string" && value.trim().length > 0) return value;
  if (typeof value === "number" && Number.isFinite(value)) return String(value);
  return undefined;
}

function asNumber(value: unknown): number | null {
  if (typeof value === "number" && Number.isFinite(value)) return value;
  if (typeof value === "string" && value.trim() !== "") {
    const parsed = Number(value);
    if (Number.isFinite(parsed)) return parsed;
  }
  return null;
}

function asBoolean(value: unknown): boolean | null {
  if (typeof value === "boolean") return value;
  return null;
}

function asStringArray(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is string => typeof item === "string");
}

function extractErrorMessage(payload: unknown, fallback: string): string {
  const rec = asRecord(payload);
  if (!rec) return fallback;
  const direct =
    asString(rec.detail) ??
    asString(rec.message) ??
    asString(rec.error) ??
    asString(asRecord(rec.error)?.message);
  return direct ?? fallback;
}

export function isAbortError(err: unknown): boolean {
  return (
    (err instanceof DOMException && err.name === "AbortError") ||
    (err instanceof Error && err.name === "AbortError")
  );
}

async function requestJson(
  path: string,
  init: RequestInit = {},
): Promise<unknown> {
  const method = (init.method ?? "GET").toUpperCase();
  const headers: Record<string, string> = {
    Accept: "application/json",
    ...(init.body ? { "Content-Type": "application/json" } : {}),
    ...(method === "POST" ? { "X-Requested-With": "MinecraftHub" } : {}),
  };

  if (init.headers) {
    const extra = new Headers(init.headers);
    extra.forEach((value, key) => {
      headers[key] = value;
    });
  }

  let response: Response;
  try {
    response = await fetch(resolveApiUrl(path), {
      ...init,
      credentials: "include",
      headers,
    });
  } catch (err) {
    if (isAbortError(err) || init.signal?.aborted) {
      throw err;
    }
    throw new ApiError(
      "Não foi possível conectar à API do Minecraft Hub. Verifique se o backend está ativo.",
      0,
      "network_error",
    );
  }

  const contentType = response.headers.get("content-type") ?? "";
  let payload: unknown = null;
  if (contentType.includes("application/json")) {
    try {
      payload = await response.json();
    } catch {
      payload = null;
    }
  } else if (response.status !== 204) {
    try {
      const text = await response.text();
      payload = text ? { detail: text } : null;
    } catch {
      payload = null;
    }
  }

  if (!response.ok) {
    const fallback =
      response.status === 401
        ? "Sessão expirada ou credenciais inválidas."
        : response.status === 403
          ? "Você não tem permissão para executar esta operação."
          : response.status === 502 || response.status === 503
            ? "O Crafty Controller está inacessível no momento."
            : `Erro na requisição (HTTP ${response.status}).`;
    const rec = asRecord(payload);
    throw new ApiError(
      extractErrorMessage(payload, fallback),
      response.status,
      asString(rec?.code) ?? undefined,
    );
  }

  return payload;
}

export async function getHealth(): Promise<HealthStatus> {
  const payload = await requestJson("/api/health");
  const rec = asRecord(payload) ?? {};
  const craftyObj = asRecord(rec.crafty);
  const rawStatus = (asString(rec.status) ?? "ok").toLowerCase();

  const craftyConnected =
    asBoolean(rec.crafty_connected) ??
    asBoolean(craftyObj?.reachable) ??
    asBoolean(craftyObj?.connected) ??
    (asString(craftyObj?.status)?.toLowerCase() === "ok" ? true : null) ??
    rawStatus === "ok";

  const status: HealthStatus["status"] =
    rawStatus === "ok" && craftyConnected
      ? "ok"
      : rawStatus === "error"
        ? "error"
        : "degraded";

  return {
    status,
    craftyConnected,
    craftyStatus:
      asString(rec.crafty_status) ?? asString(craftyObj?.status) ?? undefined,
    detail:
      asString(rec.detail) ??
      asString(rec.crafty_error) ??
      asString(craftyObj?.detail) ??
      asString(craftyObj?.error) ??
      undefined,
    version: asString(rec.version) ?? undefined,
  };
}

function normalizeUser(payload: unknown): UserSession {
  const root = asRecord(payload) ?? {};
  const userObj = asRecord(root.user) ?? asRecord(root.data) ?? root;
  const username =
    asString(userObj.username) ??
    asString(userObj.name) ??
    asString(userObj.email) ??
    "operador";
  return {
    username,
    userId: asId(userObj.user_id) ?? asId(userObj.id),
    roles: asStringArray(userObj.roles),
    permissions: asStringArray(userObj.permissions),
    superuser: asBoolean(userObj.superuser) ?? undefined,
  };
}

export async function getMe(): Promise<UserSession> {
  const payload = await requestJson("/api/auth/me");
  return normalizeUser(payload);
}

export async function login(
  username: string,
  password: string,
): Promise<UserSession> {
  const payload = await requestJson("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });
  return normalizeUser(payload);
}

export async function logout(): Promise<void> {
  await requestJson("/api/auth/logout", { method: "POST" });
}

function normalizeServerSummary(raw: unknown): ServerSummary | null {
  const rec = asRecord(raw);
  if (!rec) return null;
  const id = asId(rec.server_id) ?? asId(rec.id);
  if (!id) return null;
  const name = asString(rec.server_name) ?? asString(rec.name) ?? id;
  const runtime = asRecord(rec.runtime);
  const stats = asRecord(rec.stats) ?? asRecord(rec.metrics);
  const running =
    asBoolean(runtime?.running) ??
    asBoolean(rec.running) ??
    asBoolean(stats?.running) ??
    null;
  const status =
    asString(runtime?.status) ??
    asString(rec.status) ??
    asString(stats?.status) ??
    (running === true ? "running" : running === false ? "stopped" : null);

  return {
    server_id: id,
    server_name: name,
    type: asDisplayString(rec.type) ?? asDisplayString(rec.server_type) ?? null,
    running,
    status,
    version:
      asDisplayString(rec.version) ??
      asDisplayString(runtime?.version) ??
      asDisplayString(stats?.version) ??
      null,
    server_port:
      asNumber(rec.server_port) ??
      asNumber(rec.port) ??
      asNumber(runtime?.port) ??
      asNumber(stats?.port),
  };
}

export async function listServers(): Promise<ServerSummary[]> {
  const payload = await requestJson("/api/servers");
  let list: unknown[] = [];
  if (Array.isArray(payload)) {
    list = payload;
  } else {
    const rec = asRecord(payload);
    if (Array.isArray(rec?.servers)) list = rec.servers;
    else if (Array.isArray(rec?.data)) list = rec.data;
  }
  return list
    .map(normalizeServerSummary)
    .filter((item): item is ServerSummary => item !== null);
}

export async function getServer(
  serverId: string,
  signal?: AbortSignal,
): Promise<ServerDetail> {
  const payload = await requestJson(
    `/api/servers/${encodeURIComponent(serverId)}`,
    signal ? { signal } : {},
  );
  const root = asRecord(payload) ?? {};
  const data = asRecord(root.data) ?? root;
  const serverNode = asRecord(data.server) ?? data;
  const runtimeNode =
    asRecord(data.runtime) ?? asRecord(serverNode.runtime) ?? null;
  const statsNode =
    asRecord(data.stats) ??
    asRecord(data.metrics) ??
    asRecord(serverNode.stats) ??
    asRecord(serverNode.metrics) ??
    data;

  const summary = normalizeServerSummary(serverNode) ?? {
    server_id: serverId,
    server_name: asString(data.server_name) ?? serverId,
  };

  const running =
    asBoolean(statsNode.running) ??
    asBoolean(runtimeNode?.running) ??
    asBoolean(serverNode.running) ??
    asBoolean(data.running) ??
    asString(statsNode.status)?.toLowerCase() === "running";

  const crashed = asBoolean(statsNode.crashed) ?? false;
  const updating = asBoolean(statsNode.updating) ?? false;
  const waitingStart = asBoolean(statsNode.waiting_start) ?? false;

  const status =
    asString(statsNode.status) ??
    asString(runtimeNode?.status) ??
    asString(serverNode.status) ??
    (crashed
      ? "crashed"
      : updating
        ? "updating"
        : waitingStart
          ? "starting"
          : running
            ? "running"
            : "stopped");

  const playersRaw = statsNode.players;
  const players = Array.isArray(playersRaw)
    ? playersRaw.filter((p): p is string => typeof p === "string")
    : [];

  const metrics: ServerMetrics = {
    running,
    status,
    cpu: asNumber(statsNode.cpu) ?? asNumber(statsNode.cpu_percent),
    memoryPercent:
      asNumber(statsNode.mem_percent) ?? asNumber(statsNode.memory_percent),
    memoryUsage:
      asDisplayString(statsNode.mem) ??
      asDisplayString(statsNode.memory_usage) ??
      asDisplayString(statsNode.memory),
    playersOnline:
      asNumber(statsNode.online) ?? asNumber(statsNode.players_online),
    playersMax: asNumber(statsNode.max) ?? asNumber(statsNode.players_max),
    players,
    version:
      asDisplayString(statsNode.version) ??
      asDisplayString(serverNode.version) ??
      summary.version ??
      null,
    worldName:
      asDisplayString(statsNode.world_name) ??
      asDisplayString(serverNode.world_name) ??
      null,
    uptime:
      asDisplayString(statsNode.started) ??
      asDisplayString(statsNode.uptime) ??
      asDisplayString(data.uptime) ??
      null,
    port:
      asNumber(serverNode.server_port) ??
      asNumber(statsNode.port) ??
      asNumber(data.port) ??
      summary.server_port ??
      null,
    updating,
    waitingStart,
    crashed,
  };

  return {
    ...summary,
    running: metrics.running,
    status: metrics.status,
    metrics,
  };
}

export async function sendServerAction(
  serverId: string,
  action: ServerAction,
): Promise<ActionResult> {
  const payload = await requestJson(
    `/api/servers/${encodeURIComponent(serverId)}/action/${action}`,
    { method: "POST" },
  );
  const rec = asRecord(payload) ?? {};
  return {
    ok: asBoolean(rec.ok) ?? (asString(rec.status)?.toLowerCase() === "ok" || true),
    action,
    server_id: serverId,
    message: asString(rec.message) ?? asString(rec.detail) ?? undefined,
  };
}