import { ApiError, requestJson, resolveApiUrl } from "./client";
import type {
  BackupAcceptedResult,
  BackupConfig,
  BackupCreatePayload,
  BackupFileItem,
  BackupFileRaw,
  BackupType,
  BackupUpdatePayload,
} from "./types";

type Rec = Record<string, unknown>;
const rec = (v: unknown): Rec =>
  v && typeof v === "object" && !Array.isArray(v) ? (v as Rec) : {};
const str = (v: unknown): string => (typeof v === "string" ? v : "");
const bool = (v: unknown, fb = false): boolean =>
  typeof v === "boolean" ? v : fb;
const num = (v: unknown, fb = 0): number =>
  typeof v === "number" && Number.isFinite(v) ? v : fb;

const base = (serverId: string) =>
  `/api/servers/${encodeURIComponent(serverId)}/backups`;

function normalizeBackupType(v: unknown): BackupType {
  return v === "snapshot" ? "snapshot" : "zip_vault";
}

function normalizeConfig(raw: unknown): BackupConfig | null {
  const r = rec(raw);
  const id = str(r.backup_id);
  const name = str(r.backup_name);
  if (!id) return null;
  const excluded = Array.isArray(r.excluded_dirs)
    ? r.excluded_dirs.filter((x): x is string => typeof x === "string")
    : [];
  return {
    backup_id: id,
    backup_name: name || "Backup",
    backup_type: normalizeBackupType(r.backup_type),
    max_backups: num(r.max_backups, 0),
    compress: bool(r.compress, false),
    shutdown: bool(r.shutdown, false),
    before: str(r.before),
    after: str(r.after),
    excluded_dirs: excluded,
    default: bool(r.default, false),
    enabled: bool(r.enabled, true),
  };
}

/**
 * Deriva data/hora a partir do formato garantido pelo BFF/Crafty:
 * - zip_vault: YYYY-MM-DD_HH-MM-SS.zip
 * - snapshot:  YYYY-MM-DD-HH-MM-SS.manifest
 */
export function parseBackupFilenameDate(name: string): {
  timestampMs: number;
  isoDate: string;
  formattedDate: string;
} | null {
  const match = name.match(
    /^(\d{4})-(\d{2})-(\d{2})[_-](\d{2})-(\d{2})-(\d{2})\.(?:zip|manifest)$/i,
  );
  if (!match) return null;
  const [, y, m, d, hh, mm, ss] = match;
  const year = Number(y);
  const month = Number(m);
  const day = Number(d);
  const hour = Number(hh);
  const minute = Number(mm);
  const second = Number(ss);
  const dt = new Date(year, month - 1, day, hour, minute, second);
  if (Number.isNaN(dt.getTime())) return null;
  const formattedDate = `${d}/${m}/${y} ${hh}:${mm}`;
  return {
    timestampMs: dt.getTime(),
    isoDate: dt.toISOString(),
    formattedDate,
  };
}

export function buildBackupFileItem(
  raw: BackupFileRaw,
  config: Pick<BackupConfig, "backup_id" | "backup_name" | "backup_type">,
): BackupFileItem {
  const parsed = parseBackupFilenameDate(raw.name);
  return {
    name: raw.name,
    size: raw.size,
    backupId: config.backup_id,
    backupName: config.backup_name,
    backupType: config.backup_type,
    timestampMs: parsed?.timestampMs ?? null,
    isoDate: parsed?.isoDate ?? null,
    formattedDate: parsed?.formattedDate ?? "—",
  };
}

export function sortBackupFilesDesc(items: BackupFileItem[]): BackupFileItem[] {
  return [...items].sort((a, b) => {
    if (a.timestampMs !== null && b.timestampMs !== null) {
      return b.timestampMs - a.timestampMs;
    }
    if (a.timestampMs !== null) return -1;
    if (b.timestampMs !== null) return 1;
    return b.name.localeCompare(a.name);
  });
}

export async function listBackupConfigs(
  serverId: string,
  signal?: AbortSignal,
): Promise<BackupConfig[]> {
  const payload = rec(
    await requestJson(base(serverId), signal ? { signal } : {}),
  );
  const list = Array.isArray(payload.backups) ? payload.backups : [];
  return list
    .map(normalizeConfig)
    .filter((c): c is BackupConfig => c !== null);
}

export async function createBackupConfig(
  serverId: string,
  body: BackupCreatePayload,
): Promise<BackupConfig> {
  const payload = rec(
    await requestJson(base(serverId), {
      method: "POST",
      body: JSON.stringify(body),
    }),
  );
  const cfg = normalizeConfig(payload.backup);
  if (!cfg) {
    throw new ApiError("Resposta inválida ao criar configuração de backup.", 502);
  }
  return cfg;
}

export async function updateBackupConfig(
  serverId: string,
  backupId: string,
  body: BackupUpdatePayload,
): Promise<BackupConfig> {
  const payload = rec(
    await requestJson(`${base(serverId)}/${encodeURIComponent(backupId)}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  );
  const cfg = normalizeConfig(payload.backup);
  if (!cfg) {
    throw new ApiError("Resposta inválida ao atualizar configuração de backup.", 502);
  }
  return cfg;
}

export async function deleteBackupConfig(
  serverId: string,
  backupId: string,
): Promise<void> {
  await requestJson(`${base(serverId)}/${encodeURIComponent(backupId)}`, {
    method: "DELETE",
  });
}

export async function listBackupFiles(
  serverId: string,
  backupId: string,
  signal?: AbortSignal,
): Promise<{ backupType: BackupType; files: BackupFileRaw[] }> {
  const payload = rec(
    await requestJson(
      `${base(serverId)}/${encodeURIComponent(backupId)}/files`,
      signal ? { signal } : {},
    ),
  );
  const rawFiles = Array.isArray(payload.files) ? payload.files : [];
  const files: BackupFileRaw[] = rawFiles
    .map((item) => {
      const r = rec(item);
      const name = str(r.name);
      if (!name) return null;
      const size = typeof r.size === "string" && r.size.trim() ? r.size.trim() : null;
      return { name, size };
    })
    .filter((f): f is BackupFileRaw => f !== null);
  return {
    backupType: normalizeBackupType(payload.backup_type),
    files,
  };
}

export async function runBackup(
  serverId: string,
  backupId: string,
): Promise<BackupAcceptedResult> {
  const payload = rec(
    await requestJson(
      `${base(serverId)}/${encodeURIComponent(backupId)}/run`,
      { method: "POST" },
    ),
  );
  return {
    status: str(payload.status) || "accepted",
    server_id: str(payload.server_id) || serverId,
    backup_id: str(payload.backup_id) || backupId,
    message:
      str(payload.message) ||
      "Backup solicitado ao Crafty Controller. Aguardando criação do arquivo.",
  };
}

export async function restoreBackup(
  serverId: string,
  backupId: string,
  filename: string,
  inPlace = true,
): Promise<BackupAcceptedResult> {
  const payload = rec(
    await requestJson(
      `${base(serverId)}/${encodeURIComponent(backupId)}/restore`,
      {
        method: "POST",
        body: JSON.stringify({
          filename,
          in_place: inPlace,
          confirm: true,
        }),
      },
    ),
  );
  return {
    status: str(payload.status) || "accepted",
    server_id: str(payload.server_id) || serverId,
    backup_id: str(payload.backup_id) || backupId,
    message:
      str(payload.message) ||
      "Solicitação de restauração aceita pelo Crafty Controller. Confira o status e os logs do servidor para acompanhar a conclusão.",
  };
}

export async function deleteBackupFile(
  serverId: string,
  backupId: string,
  filename: string,
): Promise<void> {
  await requestJson(
    `${base(serverId)}/${encodeURIComponent(backupId)}/files?file=${encodeURIComponent(filename)}`,
    { method: "DELETE" },
  );
}

export function backupDownloadUrl(
  serverId: string,
  backupId: string,
  filename: string,
): string {
  return resolveApiUrl(
    `${base(serverId)}/${encodeURIComponent(backupId)}/download?file=${encodeURIComponent(filename)}`,
  );
}

export function backupErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError) {
    if (err.code === "NO_BACKUP_LOCATION" || /NO_BACKUP_LOCATION/i.test(err.message)) {
      return "O Crafty ainda não definiu um diretório de backup para este servidor. Crie ou verifique a configuração padrão no Crafty Controller primeiro.";
    }
    if (err.code === "DEFAULT_BACKUP" || /DEFAULT_BACKUP/i.test(err.message)) {
      return "A configuração padrão de backup não pode ser excluída.";
    }
    if (err.status === 403) {
      return (
        err.message ||
        "Você não tem permissão para executar esta operação de backup."
      );
    }
    if (err.status === 404) {
      return err.message || "Backup ou arquivo não encontrado.";
    }
    if (err.status === 409) {
      return err.message || "Conflito ao processar a operação de backup.";
    }
    if (err.status === 502 || err.status === 503) {
      return (
        err.message ||
        "O Crafty Controller não confirmou a operação de backup. Verifique o estado do servidor e tente novamente."
      );
    }
    return err.message || fallback;
  }
  return err instanceof Error ? err.message : fallback;
}
