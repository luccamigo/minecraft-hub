export interface HealthStatus {
  status: "ok" | "degraded" | "error";
  craftyConnected: boolean;
  craftyStatus?: string;
  detail?: string;
  version?: string;
}

export interface UserSession {
  username: string;
  userId?: string;
  roles: string[];
  permissions: string[];
  superuser?: boolean;
}

export interface ServerSummary {
  server_id: string;
  server_name: string;
  type?: string | null;
  running?: boolean | null;
  status?: string | null;
  version?: string | null;
  server_port?: number | null;
}

export interface ServerMetrics {
  running: boolean;
  status: string;
  cpu: number | null;
  memoryPercent: number | null;
  memoryUsage: string | null;
  memoryMb: number | null;
  playersOnline: number | null;
  playersMax: number | null;
  players: string[];
  version: string | null;
  worldName: string | null;
  worldSize: string | null;
  uptime: string | null;
  port: number | null;
  updating: boolean;
  waitingStart: boolean;
  crashed: boolean;
}

export interface ServerDetail extends ServerSummary {
  metrics: ServerMetrics;
}

export interface HistoryPoint {
  timestamp: string;
  running: boolean;
  cpu: number | null;
  memoryUsage: string | null;
  memoryMb: number | null;
  memoryPercent: number | null;
  playersOnline: number | null;
  playersMax: number | null;
  players: string[];
}

export type ServerAction = "start_server" | "stop_server" | "restart_server";

export interface ActionResult {
  ok: boolean;
  action: ServerAction;
  server_id: string;
  message?: string;
}

export interface StdinResult {
  ok: boolean;
  server_id: string;
  command: string;
}

export type ConsoleWsStatus =
  | "connecting"
  | "connected"
  | "reconnecting"
  | "disconnected"
  | "error";

export type ConsoleWsMessage =
  | { type: "connected"; server_id: string }
  | { type: "log"; server_id: string; line: string }
  | { type: "stats"; server_id: string; stats: ServerMetrics }
  | {
      type: "event";
      server_id: string;
      event: string;
      data?: unknown;
    }
  | { type: "pong" }
  | { type: "error"; code?: string; detail?: string };

export interface FileEntry {
  name: string;
  path: string;
  isDir: boolean;
  size: string | null;
  modified: string | null;
  canOpen: boolean;
  mime: string | null;
}

export interface FileListing {
  path: string;
  entries: FileEntry[];
}

export interface FileContent {
  path: string;
  content: string;
  modifiedEpoch: number | null;
}

export interface ServerConfigPatch {
  server_name?: string;
  stop_command?: string;
  auto_start?: boolean;
  auto_start_delay?: number;
  crash_detection?: boolean;
  shutdown_timeout?: number;
  server_port?: number;
  count_players?: boolean;
  show_status?: boolean;
}

export type BackupType = "zip_vault" | "snapshot";

export interface BackupConfig {
  backup_id: string;
  backup_name: string;
  backup_type: BackupType;
  max_backups: number;
  compress: boolean;
  shutdown: boolean;
  before: string;
  after: string;
  excluded_dirs: string[];
  default: boolean;
  enabled: boolean;
}

export interface BackupFileRaw {
  name: string;
  size: string | null;
}

export interface BackupFileItem {
  name: string;
  size: string | null;
  backupId: string;
  backupName: string;
  backupType: BackupType;
  timestampMs: number | null;
  isoDate: string | null;
  formattedDate: string;
}

export interface BackupCreatePayload {
  backup_name: string;
  backup_type?: BackupType;
  max_backups?: number;
  compress?: boolean;
  shutdown?: boolean;
  before?: string;
  after?: string;
  excluded_dirs?: string[];
}

export interface BackupUpdatePayload {
  backup_name?: string;
  max_backups?: number;
  compress?: boolean;
  shutdown?: boolean;
  before?: string;
  after?: string;
  excluded_dirs?: string[];
  enabled?: boolean;
}

export interface BackupAcceptedResult {
  status: string;
  server_id: string;
  backup_id: string;
  message: string;
}

export interface BackupOperationState {
  kind: "run" | "restore";
  backupId: string;
  backupName: string;
  filename?: string;
  startedAt: number;
  message: string;
  /** Em restauração (202), aguarda confirmação externa nos logs/status do Crafty. */
  awaitingExternalCheck?: boolean;
}

export interface CatalogServerType {
  id: string;
  versions: string[];
}

export interface CatalogCategory {
  id: string;
  name: string;
  types: CatalogServerType[];
}

export type ServerCreateType = "minecraft_java" | "minecraft_bedrock";

export interface ServerCreatePayload {
  name: string;
  server_type: ServerCreateType;
  category?: string;
  jar_type?: string;
  version?: string;
  mem_min_gb?: number;
  mem_max_gb?: number;
  port?: number;
  agree_to_eula?: boolean;
}

export interface ServerCreatedResult {
  server_id: string;
  name: string;
  server_type: ServerCreateType;
}

export interface ImportUploadResult {
  archive_name: string;
  size: number;
}

export interface ImportArchiveEntry {
  name: string;
  path: string;
  is_dir: boolean;
}

export interface ImportInspectResult {
  archive_name: string;
  internal_path: string;
  entries: ImportArchiveEntry[];
}

export interface ServerImportPayload {
  name: string;
  archive_name: string;
  archive_internal_path: string;
  jarfile: string;
  mem_min_gb: number;
  mem_max_gb: number;
  port: number;
  agree_to_eula: boolean;
}

export interface ServerImportResult {
  server_id: string;
  name: string;
  archive_name: string;
}

export interface ServerCloneResult {
  source_server_id: string;
  new_server_id: string;
}

export interface ServerDeleteResult {
  server_id: string;
  removed_files: boolean;
}
