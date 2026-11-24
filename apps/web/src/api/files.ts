import { ApiError, requestJson, resolveApiUrl } from "./client";
import type {
  FileContent,
  FileEntry,
  FileListing,
  ServerConfigPatch,
} from "./types";

export const MAX_UPLOAD_BYTES = 25 * 1024 * 1024;
export const MAX_TEXT_BYTES = 2 * 1024 * 1024;

type Rec = Record<string, unknown>;

function rec(value: unknown): Rec {
  return value && typeof value === "object" && !Array.isArray(value)
    ? (value as Rec)
    : {};
}

function str(value: unknown): string | null {
  return typeof value === "string" && value.trim() !== "" ? value : null;
}

function base(serverId: string): string {
  return `/api/servers/${encodeURIComponent(serverId)}`;
}

function normalizeEntry(raw: unknown): FileEntry | null {
  const r = rec(raw);
  const name = str(r.name);
  const path = str(r.path) ?? name;
  if (!name || !path) return null;
  return {
    name,
    path,
    isDir: r.is_dir === true,
    size: str(r.size),
    modified: str(r.modified),
    canOpen: r.can_open === true,
    mime: str(r.mime),
  };
}

export async function listFiles(
  serverId: string,
  path: string,
  signal?: AbortSignal,
): Promise<FileListing> {
  const payload = rec(
    await requestJson(
      `${base(serverId)}/files?path=${encodeURIComponent(path)}`,
      signal ? { signal } : {},
    ),
  );
  const entries = Array.isArray(payload.entries)
    ? payload.entries
        .map(normalizeEntry)
        .filter((e): e is FileEntry => e !== null)
    : [];
  return { path: str(payload.path) ?? path, entries };
}

export async function readFile(
  serverId: string,
  path: string,
  signal?: AbortSignal,
): Promise<FileContent> {
  const payload = rec(
    await requestJson(
      `${base(serverId)}/files/content?path=${encodeURIComponent(path)}`,
      signal ? { signal } : {},
    ),
  );
  const epoch = rec(payload.attributes).modified_epoch;
  return {
    path: str(payload.path) ?? path,
    content: typeof payload.content === "string" ? payload.content : "",
    modifiedEpoch: typeof epoch === "number" && Number.isFinite(epoch) ? epoch : null,
  };
}

/** Salva texto. Com `modifiedEpoch` e `overwrite=false`, o servidor devolve 409 se houve conflito. */
export async function saveFile(
  serverId: string,
  path: string,
  content: string,
  opts: { modifiedEpoch: number | null; overwrite: boolean },
): Promise<number | null> {
  const body: Rec = { path, content, overwrite: opts.overwrite };
  if (opts.modifiedEpoch !== null && !opts.overwrite) {
    body.modified_epoch = opts.modifiedEpoch;
  }
  const payload = rec(
    await requestJson(`${base(serverId)}/files/content`, {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  );
  const epoch = rec(payload.attributes).modified_epoch;
  return typeof epoch === "number" && Number.isFinite(epoch) ? epoch : null;
}

export async function createEntry(
  serverId: string,
  parent: string,
  name: string,
  isDir: boolean,
): Promise<string> {
  const payload = rec(
    await requestJson(`${base(serverId)}/files/create`, {
      method: "POST",
      body: JSON.stringify({ parent, name, is_dir: isDir }),
    }),
  );
  return str(payload.path) ?? (parent ? `${parent}/${name}` : name);
}

export async function renameEntry(
  serverId: string,
  path: string,
  newName: string,
): Promise<string> {
  const payload = rec(
    await requestJson(`${base(serverId)}/files/rename`, {
      method: "PATCH",
      body: JSON.stringify({ path, new_name: newName }),
    }),
  );
  return str(payload.new_path) ?? newName;
}

export async function deleteEntry(
  serverId: string,
  path: string,
): Promise<void> {
  await requestJson(
    `${base(serverId)}/files?path=${encodeURIComponent(path)}`,
    { method: "DELETE" },
  );
}

export async function uploadFile(
  serverId: string,
  dir: string,
  file: File,
): Promise<void> {
  if (file.size > MAX_UPLOAD_BYTES) {
    throw new ApiError(
      "Arquivo excede o limite máximo permitido para upload (25 MB).",
      413,
    );
  }
  await requestJson(
    `${base(serverId)}/files/upload?filename=${encodeURIComponent(file.name)}&path=${encodeURIComponent(dir)}`,
    {
      method: "POST",
      body: file,
      headers: { "Content-Type": "application/octet-stream" },
    },
  );
}

/** URL de download (GET same-origin com cookie): o navegador baixa via `<a download>`. */
export function downloadUrl(serverId: string, path: string): string {
  return resolveApiUrl(
    `${base(serverId)}/files/download?path=${encodeURIComponent(path)}`,
  );
}

export async function updateServerConfig(
  serverId: string,
  patch: ServerConfigPatch,
): Promise<string[]> {
  const payload = rec(
    await requestJson(`${base(serverId)}/config`, {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),
  );
  return Array.isArray(payload.updated)
    ? payload.updated.filter((x): x is string => typeof x === "string")
    : Object.keys(patch);
}

export function joinPath(dir: string, name: string): string {
  return dir ? `${dir}/${name}` : name;
}

export function parentPath(path: string): string {
  const i = path.lastIndexOf("/");
  return i < 0 ? "" : path.slice(0, i);
}

/** Mensagem clara para erros de arquivos (403 sem logout; 404/409/413 explícitos). */
export function fileErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError) {
    if (err.status === 404) return err.message || "Arquivo ou diretório não encontrado.";
    if (err.status === 413)
      return err.message || "O arquivo excede o limite de tamanho permitido.";
    if (err.status === 409)
      return err.message || "Conflito: o item já existe ou foi alterado.";
    if (err.status === 403)
      return err.message || "Sem permissão para gerenciar arquivos deste servidor.";
    return err.message || fallback;
  }
  return err instanceof Error ? err.message : fallback;
}
