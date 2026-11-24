import { ApiError, requestJson } from "./client";
import type {
  CatalogCategory,
  CatalogServerType,
  ImportArchiveEntry,
  ImportInspectResult,
  ImportUploadResult,
  ServerCloneResult,
  ServerCreatePayload,
  ServerCreatedResult,
  ServerDeleteResult,
  ServerImportPayload,
  ServerImportResult,
} from "./types";

export const MAX_IMPORT_BYTES = 100 * 1024 * 1024;

type Rec = Record<string, unknown>;
const rec = (v: unknown): Rec =>
  v && typeof v === "object" && !Array.isArray(v) ? (v as Rec) : {};
const str = (v: unknown): string => (typeof v === "string" ? v : "");
const num = (v: unknown, fb = 0): number =>
  typeof v === "number" && Number.isFinite(v) ? v : fb;

export function validateServerName(raw: string): string | null {
  const trimmed = raw.trim();
  if (trimmed.length < 2 || trimmed.length > 64) {
    return "O nome do servidor deve ter entre 2 e 64 caracteres.";
  }
  if (/[/\\#]/.test(trimmed)) {
    return "O nome do servidor não pode conter /, \\ ou #.";
  }
  return null;
}

export async function getServerCatalog(
  signal?: AbortSignal,
): Promise<CatalogCategory[]> {
  const payload = rec(
    await requestJson("/api/servers/catalog", signal ? { signal } : {}),
  );
  const rawCats = Array.isArray(payload.categories) ? payload.categories : [];
  return rawCats
    .map((c): CatalogCategory | null => {
      const r = rec(c);
      const id = str(r.id);
      if (!id) return null;
      const rawTypes = Array.isArray(r.types) ? r.types : [];
      const types: CatalogServerType[] = rawTypes
        .map((t): CatalogServerType | null => {
          const tr = rec(t);
          const tid = str(tr.id);
          if (!tid) return null;
          const versions = Array.isArray(tr.versions)
            ? tr.versions.filter((v): v is string => typeof v === "string")
            : [];
          return { id: tid, versions };
        })
        .filter((t): t is CatalogServerType => t !== null);
      return { id, name: str(r.name) || id, types };
    })
    .filter((c): c is CatalogCategory => c !== null);
}

export async function createServer(
  body: ServerCreatePayload,
): Promise<ServerCreatedResult> {
  const payload = rec(
    await requestJson("/api/servers", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  );
  const serverId = str(payload.server_id);
  if (!serverId) {
    throw new ApiError("Resposta inválida ao criar servidor.", 502);
  }
  return {
    server_id: serverId,
    name: str(payload.name) || body.name,
    server_type:
      payload.server_type === "minecraft_bedrock"
        ? "minecraft_bedrock"
        : "minecraft_java",
  };
}

export async function uploadImportArchive(
  file: File,
): Promise<ImportUploadResult> {
  if (!file.name.toLowerCase().endsWith(".zip")) {
    throw new ApiError("Selecione um arquivo com extensão .zip.", 400, "INVALID_ZIP");
  }
  if (file.size > MAX_IMPORT_BYTES) {
    throw new ApiError(
      "O arquivo .zip excede o limite máximo permitido para importação (100 MB).",
      413,
    );
  }
  const payload = rec(
    await requestJson(
      `/api/servers/import/upload?filename=${encodeURIComponent(file.name)}`,
      {
        method: "POST",
        body: file,
        headers: { "Content-Type": "application/octet-stream" },
      },
    ),
  );
  const archiveName = str(payload.archive_name);
  if (!archiveName) {
    throw new ApiError("Resposta inválida ao enviar arquivo .zip.", 502);
  }
  return {
    archive_name: archiveName,
    size: num(payload.size, file.size),
  };
}

export async function inspectImportArchive(
  archiveName: string,
  internalPath = "",
): Promise<ImportInspectResult> {
  const payload = rec(
    await requestJson("/api/servers/import/inspect", {
      method: "POST",
      body: JSON.stringify({
        archive_name: archiveName,
        internal_path: internalPath,
      }),
    }),
  );
  const rawEntries = Array.isArray(payload.entries) ? payload.entries : [];
  const entries: ImportArchiveEntry[] = rawEntries
    .map((e): ImportArchiveEntry | null => {
      const r = rec(e);
      const name = str(r.name);
      const path = str(r.path);
      if (!name || !path) return null;
      return { name, path, is_dir: Boolean(r.is_dir) };
    })
    .filter((e): e is ImportArchiveEntry => e !== null);
  return {
    archive_name: str(payload.archive_name) || archiveName,
    internal_path: str(payload.internal_path),
    entries,
  };
}

export async function importServer(
  body: ServerImportPayload,
): Promise<ServerImportResult> {
  const payload = rec(
    await requestJson("/api/servers/import", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  );
  const serverId = str(payload.server_id);
  if (!serverId) {
    throw new ApiError("Resposta inválida ao importar servidor.", 502);
  }
  return {
    server_id: serverId,
    name: str(payload.name) || body.name,
    archive_name: str(payload.archive_name) || body.archive_name,
  };
}

export async function cloneServer(serverId: string): Promise<ServerCloneResult> {
  const payload = rec(
    await requestJson(
      `/api/servers/${encodeURIComponent(serverId)}/clone`,
      { method: "POST" },
    ),
  );
  const newId = str(payload.new_server_id);
  if (!newId) {
    throw new ApiError(
      "O Crafty Controller não retornou o identificador do servidor clonado.",
      502,
    );
  }
  return {
    source_server_id: str(payload.source_server_id) || serverId,
    new_server_id: newId,
  };
}

export async function deleteServer(
  serverId: string,
  confirmServerName: string,
  removeFiles: boolean,
): Promise<ServerDeleteResult> {
  const payload = rec(
    await requestJson(`/api/servers/${encodeURIComponent(serverId)}`, {
      method: "DELETE",
      body: JSON.stringify({
        confirm: true,
        confirm_server_name: confirmServerName,
        remove_files: removeFiles,
      }),
    }),
  );
  return {
    server_id: str(payload.server_id) || serverId,
    removed_files: Boolean(payload.removed_files),
  };
}

export function lifecycleErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError) {
    const msg = err.message || "";
    if (err.code === "INVALID_ZIP" || /INVALID_ZIP/i.test(msg)) {
      return "Arquivo .zip inválido ou corrompido. Envie um pacote .zip válido.";
    }
    if (err.code === "PATH_TRAVERSAL" || /PATH_TRAVERSAL/i.test(msg)) {
      return "O arquivo contém caminhos inválidos ou não permitidos.";
    }
    if (err.code === "ZIP_BOMB" || /ZIP_BOMB/i.test(msg)) {
      return "O arquivo .zip excede os limites seguros de descompactação (ZIP_BOMB).";
    }
    if (err.status === 413) {
      return msg || "O arquivo .zip excede o limite máximo permitido (100 MB).";
    }
    if (err.status === 403) {
      return msg || "Você não tem permissão para executar esta operação.";
    }
    if (err.status === 409) {
      return msg || "Conflito: verifique se o servidor está parado ou se já existe conflito de nome/porta.";
    }
    if (err.status === 502 || err.status === 503) {
      return msg || "O Crafty Controller não confirmou a operação.";
    }
    return msg || fallback;
  }
  return err instanceof Error ? err.message : fallback;
}
