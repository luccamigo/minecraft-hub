import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertCircle,
  Archive,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Download,
  Loader2,
  Plus,
  RefreshCw,
  RotateCcw,
  Save,
  Settings2,
  ShieldAlert,
  Trash2,
} from "lucide-react";
import { ApiError } from "../api/client";
import {
  backupDownloadUrl,
  backupErrorMessage,
  buildBackupFileItem,
  createBackupConfig,
  deleteBackupConfig,
  deleteBackupFile,
  listBackupConfigs,
  listBackupFiles,
  restoreBackup,
  runBackup,
  sortBackupFilesDesc,
  updateBackupConfig,
} from "../api/backups";
import type {
  BackupConfig,
  BackupFileItem,
  BackupOperationState,
  BackupType,
} from "../api/types";
import { BackupDeleteModal } from "./BackupDeleteModal";
import { BackupRestoreModal } from "./BackupRestoreModal";

interface BackupsViewProps {
  serverId: string;
  serverName: string;
  isRunning: boolean;
  activeOperation: BackupOperationState | null;
  onOperationChange: (op: BackupOperationState | null) => void;
  onServerRefresh: () => void;
  onUnauthorized: () => void;
}

interface ConfigFormState {
  mode: "create" | "edit";
  backupId: string | null;
  backupName: string;
  backupType: BackupType;
  maxBackups: string;
  compress: boolean;
  shutdown: boolean;
  before: string;
  after: string;
  excludedDirs: string;
}

const FOCUS_RING =
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/80 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090b0f]";
const INPUT_CLS =
  "h-11 w-full rounded-xl border border-white/10 bg-[#090b0f] px-3.5 text-base text-zinc-100 placeholder:text-zinc-500 focus:border-emerald-500/50 focus:outline-none focus:ring-2 focus:ring-emerald-500/25 disabled:opacity-50 sm:h-10 sm:text-sm";
const BTN_SECONDARY =
  "btn-press inline-flex min-h-11 items-center justify-center gap-1.5 rounded-xl border border-white/10 bg-white/[0.04] px-3.5 text-xs font-medium text-zinc-200 hover:bg-white/[0.08] disabled:cursor-not-allowed disabled:opacity-50 sm:min-h-10 " +
  FOCUS_RING;

function emptyForm(): ConfigFormState {
  return {
    mode: "create",
    backupId: null,
    backupName: "",
    backupType: "zip_vault",
    maxBackups: "5",
    compress: true,
    shutdown: false,
    before: "",
    after: "",
    excludedDirs: "",
  };
}

function formFromConfig(cfg: BackupConfig): ConfigFormState {
  return {
    mode: "edit",
    backupId: cfg.backup_id,
    backupName: cfg.backup_name,
    backupType: cfg.backup_type,
    maxBackups: String(cfg.max_backups),
    compress: cfg.compress,
    shutdown: cfg.shutdown,
    before: cfg.before,
    after: cfg.after,
    excludedDirs: cfg.excluded_dirs.join("\n"),
  };
}

function formatElapsed(ms: number): string {
  const totalSec = Math.max(0, Math.floor(ms / 1000));
  const min = Math.floor(totalSec / 60);
  const sec = totalSec % 60;
  return min > 0
    ? `${min}m ${String(sec).padStart(2, "0")}s`
    : `${sec}s`;
}

export function BackupsView({
  serverId,
  serverName,
  isRunning,
  activeOperation,
  onOperationChange,
  onServerRefresh,
  onUnauthorized,
}: BackupsViewProps) {
  const [configs, setConfigs] = useState<BackupConfig[]>([]);
  const [files, setFiles] = useState<BackupFileItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [forbidden, setForbidden] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [notice, setNotice] = useState<{
    kind: "success" | "error";
    text: string;
  } | null>(null);

  const [selectedConfigId, setSelectedConfigId] = useState<string>("");
  const [configsExpanded, setConfigsExpanded] = useState<boolean>(false);
  const [configForm, setConfigForm] = useState<ConfigFormState>(emptyForm());
  const [configBusy, setConfigBusy] = useState(false);
  const [configError, setConfigError] = useState<string | null>(null);

  const [runSubmitting, setRunSubmitting] = useState(false);

  const [restoreTarget, setRestoreTarget] = useState<BackupFileItem | null>(null);
  const [restoreBusy, setRestoreBusy] = useState(false);
  const [restoreError, setRestoreError] = useState<string | null>(null);

  const [deleteTarget, setDeleteTarget] = useState<
    | { kind: "file"; file: BackupFileItem }
    | { kind: "config"; config: BackupConfig }
    | null
  >(null);
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const [nowMs, setNowMs] = useState(() => Date.now());
  const baselineFilesRef = useRef<Set<string>>(new Set());
  const hasAutoExpandedRef = useRef(false);

  const handleFailure = useCallback(
    (err: unknown, fallback: string): string => {
      if (err instanceof ApiError && err.status === 401) {
        onUnauthorized();
      }
      return backupErrorMessage(err, fallback);
    },
    [onUnauthorized],
  );

  const loadAll = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setLoadError(null);
      setForbidden(false);
      try {
        const cfgs = await listBackupConfigs(serverId, signal);
        if (signal?.aborted) return;
        setConfigs(cfgs);

        const defaultCfg = cfgs.find((c) => c.default) ?? cfgs[0];
        setSelectedConfigId((prev) =>
          cfgs.some((c) => c.backup_id === prev)
            ? prev
            : (defaultCfg?.backup_id ?? ""),
        );

        if (cfgs.length === 0) {
          setFiles([]);
          if (!hasAutoExpandedRef.current) {
            setConfigsExpanded(true);
            setConfigForm(emptyForm());
            hasAutoExpandedRef.current = true;
          }
          return;
        }

        const results = await Promise.all(
          cfgs.map(async (cfg) => {
            try {
              const res = await listBackupFiles(serverId, cfg.backup_id, signal);
              return res.files.map((f) =>
                buildBackupFileItem(f, {
                  ...cfg,
                  backup_type: res.backupType,
                }),
              );
            } catch (err) {
              if (err instanceof ApiError && err.status === 401) {
                throw err;
              }
              return [];
            }
          }),
        );
        if (signal?.aborted) return;
        const merged = sortBackupFilesDesc(results.flat());
        setFiles(merged);

        if (!hasAutoExpandedRef.current) {
          setConfigsExpanded(merged.length === 0 && cfgs.length === 0);
          if (defaultCfg) {
            setConfigForm(formFromConfig(defaultCfg));
          }
          hasAutoExpandedRef.current = true;
        }
      } catch (err) {
        if (signal?.aborted) return;
        if (err instanceof ApiError && err.status === 403) {
          setForbidden(true);
          return;
        }
        setLoadError(
          handleFailure(err, "Não foi possível carregar os backups do servidor."),
        );
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [serverId, handleFailure],
  );

  useEffect(() => {
    hasAutoExpandedRef.current = false;
    const controller = new AbortController();
    void loadAll(controller.signal);
    return () => controller.abort();
  }, [loadAll]);

  useEffect(() => {
    if (!activeOperation) return;
    setNowMs(Date.now());
    const id = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [activeOperation]);

  useEffect(() => {
    if (!activeOperation || activeOperation.kind !== "run") return;
    let cancelled = false;
    let attempts = 0;
    const maxAttempts = 20;

    const timer = window.setInterval(async () => {
      if (cancelled) return;
      attempts += 1;
      try {
        const res = await listBackupFiles(serverId, activeOperation.backupId);
        if (cancelled) return;
        const created = res.files.find(
          (f) => !baselineFilesRef.current.has(f.name),
        );
        if (created) {
          window.clearInterval(timer);
          onOperationChange(null);
          setNotice({
            kind: "success",
            text: `Backup criado com sucesso: ${created.name}.`,
          });
          void loadAll();
          return;
        }
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          window.clearInterval(timer);
          onUnauthorized();
          return;
        }
      }
      if (attempts >= maxAttempts) {
        window.clearInterval(timer);
        onOperationChange(null);
        setNotice({
          kind: "success",
          text: "O backup foi solicitado ao Crafty e pode ainda estar em andamento. Clique em Atualizar para conferir a lista.",
        });
      }
    }, 3000);

    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [activeOperation, serverId, onOperationChange, onUnauthorized, loadAll]);

  const activeConfig = useMemo(
    () => configs.find((c) => c.backup_id === selectedConfigId) ?? configs[0] ?? null,
    [configs, selectedConfigId],
  );

  const operationBusy = activeOperation !== null || runSubmitting;

  async function handleRunBackup() {
    if (!activeConfig || operationBusy) return;
    setRunSubmitting(true);
    setNotice(null);
    baselineFilesRef.current = new Set(
      files
        .filter((f) => f.backupId === activeConfig.backup_id)
        .map((f) => f.name),
    );
    try {
      const accepted = await runBackup(serverId, activeConfig.backup_id);
      onOperationChange({
        kind: "run",
        backupId: activeConfig.backup_id,
        backupName: activeConfig.backup_name,
        startedAt: Date.now(),
        message: accepted.message,
      });
    } catch (err) {
      setNotice({
        kind: "error",
        text: handleFailure(err, "Não foi possível iniciar o backup."),
      });
    } finally {
      setRunSubmitting(false);
    }
  }

  async function handleConfirmRestore() {
    if (!restoreTarget) return;
    setRestoreBusy(true);
    setRestoreError(null);
    setNotice(null);
    try {
      const accepted = await restoreBackup(
        serverId,
        restoreTarget.backupId,
        restoreTarget.name,
        true,
      );
      const restoredName = restoreTarget.name;
      const backupId = restoreTarget.backupId;
      const backupName = restoreTarget.backupName;
      setRestoreTarget(null);
      // RNF-CON-02: nunca anunciar "restauração concluída" só pelo 202 Accepted
      onOperationChange({
        kind: "restore",
        backupId,
        backupName,
        filename: restoredName,
        startedAt: Date.now(),
        message:
          accepted.message ||
          `Solicitação de restauração de ${restoredName} aceita pelo Crafty. Confira o status e os logs do servidor para confirmar a conclusão.`,
        awaitingExternalCheck: true,
      });
      onServerRefresh();
    } catch (err) {
      setRestoreError(
        handleFailure(
          err,
          "Não foi possível solicitar a restauração do backup.",
        ),
      );
    } finally {
      setRestoreBusy(false);
    }
  }

  async function handleConfirmDelete() {
    if (!deleteTarget) return;
    setDeleteBusy(true);
    setDeleteError(null);
    setNotice(null);
    try {
      if (deleteTarget.kind === "file") {
        await deleteBackupFile(
          serverId,
          deleteTarget.file.backupId,
          deleteTarget.file.name,
        );
        setNotice({
          kind: "success",
          text: `Backup ${deleteTarget.file.name} excluído com sucesso.`,
        });
      } else {
        await deleteBackupConfig(serverId, deleteTarget.config.backup_id);
        setNotice({
          kind: "success",
          text: `Configuração "${deleteTarget.config.backup_name}" excluída.`,
        });
        setConfigForm(emptyForm());
      }
      setDeleteTarget(null);
      await loadAll();
    } catch (err) {
      setDeleteError(
        handleFailure(err, "Não foi possível concluir a exclusão."),
      );
    } finally {
      setDeleteBusy(false);
    }
  }

  async function handleSaveConfig(e: React.FormEvent) {
    e.preventDefault();
    setConfigError(null);
    setNotice(null);

    const name = configForm.backupName.trim();
    if (name.length < 3 || name.length > 64) {
      setConfigError("O nome da configuração deve ter entre 3 e 64 caracteres.");
      return;
    }

    const parsedMax = Number(configForm.maxBackups.trim());
    if (
      !Number.isInteger(parsedMax) ||
      parsedMax < 0 ||
      parsedMax > 1000
    ) {
      setConfigError(
        "A retenção máxima deve ser um número inteiro entre 0 e 1000 (0 = ilimitado).",
      );
      return;
    }

    const excluded = configForm.excludedDirs
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter(Boolean);

    setConfigBusy(true);
    try {
      if (configForm.mode === "create") {
        const created = await createBackupConfig(serverId, {
          backup_name: name,
          backup_type: configForm.backupType,
          max_backups: parsedMax,
          compress: configForm.compress,
          shutdown: configForm.shutdown,
          before: configForm.before,
          after: configForm.after,
          excluded_dirs: excluded,
        });
        setNotice({
          kind: "success",
          text: `Configuração "${created.backup_name}" criada com sucesso.`,
        });
        setConfigForm(formFromConfig(created));
        setSelectedConfigId(created.backup_id);
      } else if (configForm.backupId) {
        const updated = await updateBackupConfig(serverId, configForm.backupId, {
          backup_name: name,
          max_backups: parsedMax,
          compress: configForm.compress,
          shutdown: configForm.shutdown,
          before: configForm.before,
          after: configForm.after,
          excluded_dirs: excluded,
        });
        setNotice({
          kind: "success",
          text: `Configuração "${updated.backup_name}" salva.`,
        });
        setConfigForm(formFromConfig(updated));
      }
      await loadAll();
    } catch (err) {
      setConfigError(
        handleFailure(err, "Não foi possível salvar a configuração de backup."),
      );
    } finally {
      setConfigBusy(false);
    }
  }

  const editingConfig = useMemo(
    () =>
      configForm.mode === "edit" && configForm.backupId
        ? (configs.find((c) => c.backup_id === configForm.backupId) ?? null)
        : null,
    [configs, configForm.mode, configForm.backupId],
  );

  if (forbidden) {
    return (
      <section
        aria-label={`Backups de ${serverName}`}
        className="rounded-2xl border border-amber-500/25 bg-[#10131a] p-6 text-center"
      >
        <ShieldAlert
          className="mx-auto h-8 w-8 text-amber-400"
          aria-hidden="true"
        />
        <h2 className="mt-3 text-base font-semibold text-zinc-100">
          Acesso restrito aos backups
        </h2>
        <p className="mx-auto mt-1.5 max-w-md text-sm text-zinc-400">
          Você não tem permissão para acessar os backups deste servidor.
        </p>
      </section>
    );
  }

  return (
    <div className="space-y-4">
      <section
        aria-label={`Backups de ${serverName}`}
        className="overflow-hidden rounded-2xl border border-white/[0.07] bg-[#10131a]"
      >
        <div className="flex flex-col gap-3 border-b border-white/[0.07] px-4 py-3.5 sm:px-5 md:flex-row md:items-center md:justify-between">
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="inline-flex items-center gap-2 text-sm font-semibold text-zinc-100">
              <Archive className="h-4 w-4 text-zinc-400" aria-hidden="true" />
              <span>Backups</span>
            </span>
            {!loading && (
              <span className="text-xs text-zinc-400 tabular-nums">
                {files.length} {files.length === 1 ? "arquivo" : "arquivos"}
              </span>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {configs.length > 1 && (
              <select
                aria-label="Configuração para backup"
                value={selectedConfigId}
                onChange={(e) => setSelectedConfigId(e.target.value)}
                disabled={operationBusy}
                className="h-11 rounded-xl border border-white/10 bg-[#090b0f] px-3 text-base text-zinc-100 focus:border-emerald-500/50 focus:outline-none focus:ring-2 focus:ring-emerald-500/25 disabled:opacity-50 sm:h-10 sm:text-xs"
              >
                {configs.map((c) => (
                  <option key={c.backup_id} value={c.backup_id}>
                    {c.backup_name}
                  </option>
                ))}
              </select>
            )}

            <button
              type="button"
              onClick={() => void loadAll()}
              disabled={loading}
              className={BTN_SECONDARY}
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`}
                aria-hidden="true"
              />
              <span>Atualizar</span>
            </button>

            <button
              type="button"
              onClick={() => setConfigsExpanded((v) => !v)}
              aria-expanded={configsExpanded}
              className={BTN_SECONDARY}
            >
              <Settings2 className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Configurar</span>
            </button>

            <button
              type="button"
              onClick={() => void handleRunBackup()}
              disabled={configs.length === 0 || operationBusy || loading}
              className={`btn-press inline-flex min-h-11 flex-1 items-center justify-center gap-2 rounded-xl bg-emerald-500 px-4 text-xs font-semibold text-zinc-950 hover:bg-emerald-400 disabled:cursor-not-allowed disabled:opacity-45 sm:min-h-10 sm:flex-initial ${FOCUS_RING}`}
            >
              {runSubmitting || activeOperation?.kind === "run" ? (
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              ) : (
                <Plus className="h-4 w-4" aria-hidden="true" />
              )}
              <span>
                {runSubmitting || activeOperation?.kind === "run"
                  ? "Criando backup…"
                  : "Criar backup"}
              </span>
            </button>
          </div>
        </div>

        {activeOperation && (
          <div
            role="status"
            aria-live="polite"
            className="border-b border-sky-500/25 bg-sky-500/10 px-4 py-3 text-xs text-sky-100 sm:px-5"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 font-medium">
                <Loader2
                  className="h-4 w-4 shrink-0 animate-spin text-sky-300"
                  aria-hidden="true"
                />
                <span>
                  {activeOperation.kind === "run"
                    ? `Backup em andamento no Crafty (${activeOperation.backupName})…`
                    : `Restauração solicitada (${activeOperation.filename ?? activeOperation.backupName}) — aguardando confirmação do Crafty…`}
                </span>
              </div>
              <span className="font-mono text-sky-200 tabular-nums">
                {formatElapsed(nowMs - activeOperation.startedAt)}
              </span>
            </div>
            <p className="mt-1 text-sky-200/90">{activeOperation.message}</p>
            <div
              className="mt-2 h-1.5 overflow-hidden rounded-full bg-white/10"
              aria-hidden="true"
            >
              <div className="progress-indeterminate h-full w-1/2 origin-left rounded-full bg-sky-400" />
            </div>
            {activeOperation.awaitingExternalCheck && (
              <div className="mt-2.5 flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => {
                    onServerRefresh();
                    void loadAll();
                  }}
                  className={BTN_SECONDARY}
                >
                  <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Atualizar status</span>
                </button>
                <button
                  type="button"
                  onClick={() => onOperationChange(null)}
                  className={BTN_SECONDARY}
                >
                  <span>Dispensar aviso</span>
                </button>
              </div>
            )}
          </div>
        )}

        {notice && (
          <div
            role={notice.kind === "error" ? "alert" : "status"}
            className={`flex items-start gap-2 border-b px-4 py-2.5 text-xs sm:px-5 ${
              notice.kind === "error"
                ? "border-rose-500/25 bg-rose-500/10 text-rose-200"
                : "border-emerald-500/25 bg-emerald-500/10 text-emerald-200"
            }`}
          >
            {notice.kind === "error" ? (
              <AlertCircle
                className="mt-0.5 h-4 w-4 shrink-0 text-rose-400"
                aria-hidden="true"
              />
            ) : (
              <CheckCircle2
                className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400"
                aria-hidden="true"
              />
            )}
            <span>{notice.text}</span>
          </div>
        )}

        {loading ? (
          <div
            aria-label="Carregando backups"
            className="divide-y divide-white/[0.06] px-4 py-2 sm:px-5"
          >
            {Array.from({ length: 3 }).map((_, idx) => (
              <div
                key={idx}
                className="flex items-center justify-between gap-4 py-3.5"
              >
                <div className="h-4 w-52 animate-pulse rounded bg-white/[0.06]" />
                <div className="hidden h-4 w-28 animate-pulse rounded bg-white/[0.05] md:block" />
                <div className="h-8 w-28 animate-pulse rounded-lg bg-white/[0.05]" />
              </div>
            ))}
          </div>
        ) : loadError ? (
          <div
            role="alert"
            className="flex flex-col items-start justify-between gap-3 p-5 text-xs text-rose-200 sm:flex-row sm:items-center"
          >
            <div className="flex items-start gap-2">
              <AlertCircle
                className="mt-0.5 h-4 w-4 shrink-0 text-rose-400"
                aria-hidden="true"
              />
              <span>{loadError}</span>
            </div>
            <button
              type="button"
              onClick={() => void loadAll()}
              className={BTN_SECONDARY}
            >
              Tentar novamente
            </button>
          </div>
        ) : configs.length === 0 ? (
          <div className="px-6 py-10 text-center">
            <Archive
              className="mx-auto h-8 w-8 text-zinc-500"
              aria-hidden="true"
            />
            <h3 className="mt-3 text-sm font-semibold text-zinc-100">
              Nenhuma configuração de backup
            </h3>
            <p className="mx-auto mt-1 max-w-md text-xs text-zinc-400">
              Crie uma configuração no Crafty para habilitar backups manuais e
              retenção neste servidor.
            </p>
            <button
              type="button"
              onClick={() => {
                setConfigForm(emptyForm());
                setConfigsExpanded(true);
              }}
              className={`btn-press mt-4 inline-flex min-h-11 items-center gap-2 rounded-xl bg-emerald-500 px-4 text-xs font-semibold text-zinc-950 hover:bg-emerald-400 ${FOCUS_RING}`}
            >
              <Plus className="h-4 w-4" aria-hidden="true" />
              <span>Criar configuração</span>
            </button>
          </div>
        ) : files.length === 0 ? (
          <div className="px-6 py-10 text-center">
            <Archive
              className="mx-auto h-8 w-8 text-zinc-500"
              aria-hidden="true"
            />
            <h3 className="mt-3 text-sm font-semibold text-zinc-100">
              Nenhum backup salvo
            </h3>
            <p className="mx-auto mt-1 max-w-md text-xs text-zinc-400">
              Crie um backup manual antes de alterar mundos, mods ou
              configurações.
            </p>
            <button
              type="button"
              onClick={() => void handleRunBackup()}
              disabled={operationBusy}
              className={`btn-press mt-4 inline-flex min-h-11 items-center gap-2 rounded-xl bg-emerald-500 px-4 text-xs font-semibold text-zinc-950 hover:bg-emerald-400 disabled:opacity-45 ${FOCUS_RING}`}
            >
              <Plus className="h-4 w-4" aria-hidden="true" />
              <span>Criar backup</span>
            </button>
          </div>
        ) : (
          <>
            <div className="hidden overflow-x-auto md:block">
              <table className="w-full border-collapse text-left text-sm">
                <thead>
                  <tr className="border-b border-white/[0.07] text-xs font-medium text-zinc-400">
                    <th className="px-5 py-3 font-medium">Arquivo</th>
                    {configs.length > 1 && (
                      <th className="px-4 py-3 font-medium">Configuração</th>
                    )}
                    <th className="px-4 py-3 font-medium">Data</th>
                    <th className="px-4 py-3 font-medium">Tamanho</th>
                    <th className="px-5 py-3 text-right font-medium">Ações</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/[0.06]">
                  {files.map((file) => {
                    const key = `${file.backupId}:${file.name}`;
                    const canDownload = file.backupType === "zip_vault";
                    return (
                      <tr key={key} className="hover:bg-white/[0.02]">
                        <td className="px-5 py-3 font-mono text-xs text-zinc-100">
                          {file.name}
                        </td>
                        {configs.length > 1 && (
                          <td className="px-4 py-3 text-xs text-zinc-400">
                            {file.backupName}
                          </td>
                        )}
                        <td className="px-4 py-3 text-xs text-zinc-400 tabular-nums">
                          {file.isoDate ? (
                            <time dateTime={file.isoDate}>
                              {file.formattedDate}
                            </time>
                          ) : (
                            "—"
                          )}
                        </td>
                        <td className="px-4 py-3 text-xs text-zinc-400 tabular-nums">
                          {file.size ?? "—"}
                        </td>
                        <td className="px-5 py-3">
                          <div className="flex items-center justify-end gap-1.5">
                            {canDownload ? (
                              <a
                                href={backupDownloadUrl(
                                  serverId,
                                  file.backupId,
                                  file.name,
                                )}
                                download={file.name}
                                aria-label={`Baixar backup ${file.name}`}
                                className={BTN_SECONDARY}
                              >
                                <Download
                                  className="h-3.5 w-3.5"
                                  aria-hidden="true"
                                />
                                <span>Baixar</span>
                              </a>
                            ) : (
                              <button
                                type="button"
                                disabled
                                title="Download indisponível para backups do tipo snapshot"
                                aria-label={`Download indisponível para snapshot ${file.name}`}
                                className={BTN_SECONDARY}
                              >
                                <Download
                                  className="h-3.5 w-3.5"
                                  aria-hidden="true"
                                />
                                <span>Indisponível</span>
                              </button>
                            )}

                            <button
                              type="button"
                              disabled={operationBusy}
                              onClick={() => {
                                setRestoreError(null);
                                setRestoreTarget(file);
                              }}
                              className={BTN_SECONDARY}
                            >
                              <RotateCcw
                                className="h-3.5 w-3.5"
                                aria-hidden="true"
                              />
                              <span>Restaurar</span>
                            </button>

                            <button
                              type="button"
                              disabled={operationBusy}
                              aria-label={`Excluir backup ${file.name}`}
                              onClick={() => {
                                setDeleteError(null);
                                setDeleteTarget({ kind: "file", file });
                              }}
                              className={`btn-press inline-flex min-h-10 min-w-10 items-center justify-center rounded-xl border border-white/10 bg-white/[0.04] px-2.5 text-zinc-300 hover:border-rose-500/35 hover:bg-rose-500/10 hover:text-rose-200 disabled:cursor-not-allowed disabled:opacity-45 ${FOCUS_RING}`}
                            >
                              <Trash2
                                className="h-3.5 w-3.5"
                                aria-hidden="true"
                              />
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            <ul className="divide-y divide-white/[0.06] md:hidden">
              {files.map((file) => {
                const key = `m-${file.backupId}:${file.name}`;
                const canDownload = file.backupType === "zip_vault";
                return (
                  <li key={key} className="space-y-2.5 px-4 py-3.5">
                    <div className="min-w-0">
                      <p className="break-all font-mono text-sm text-zinc-100">
                        {file.name}
                      </p>
                      {configs.length > 1 && (
                        <p className="mt-0.5 text-xs text-zinc-400">
                          {file.backupName}
                        </p>
                      )}
                      <p className="mt-1 text-xs text-zinc-400 tabular-nums">
                        {file.isoDate ? (
                          <time dateTime={file.isoDate}>
                            {file.formattedDate}
                          </time>
                        ) : (
                          "—"
                        )}{" "}
                        · {file.size ?? "—"}
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        disabled={operationBusy}
                        onClick={() => {
                          setRestoreError(null);
                          setRestoreTarget(file);
                        }}
                        className={`flex-1 ${BTN_SECONDARY}`}
                      >
                        <RotateCcw className="h-4 w-4" aria-hidden="true" />
                        <span>Restaurar</span>
                      </button>

                      {canDownload ? (
                        <a
                          href={backupDownloadUrl(
                            serverId,
                            file.backupId,
                            file.name,
                          )}
                          download={file.name}
                          aria-label={`Baixar backup ${file.name}`}
                          className={`min-w-11 ${BTN_SECONDARY}`}
                        >
                          <Download className="h-4 w-4" aria-hidden="true" />
                          <span>Baixar</span>
                        </a>
                      ) : (
                        <button
                          type="button"
                          disabled
                          title="Download indisponível para backups do tipo snapshot"
                          aria-label={`Download indisponível para snapshot ${file.name}`}
                          className={BTN_SECONDARY}
                        >
                          <Download className="h-4 w-4" aria-hidden="true" />
                          <span>Snapshot</span>
                        </button>
                      )}

                      <button
                        type="button"
                        disabled={operationBusy}
                        aria-label={`Excluir backup ${file.name}`}
                        onClick={() => {
                          setDeleteError(null);
                          setDeleteTarget({ kind: "file", file });
                        }}
                        className={`btn-press inline-flex min-h-11 min-w-11 items-center justify-center rounded-xl border border-white/10 bg-white/[0.04] text-zinc-300 hover:border-rose-500/35 hover:bg-rose-500/10 hover:text-rose-200 disabled:cursor-not-allowed disabled:opacity-45 ${FOCUS_RING}`}
                      >
                        <Trash2 className="h-4 w-4" aria-hidden="true" />
                      </button>
                    </div>
                  </li>
                );
              })}
            </ul>
          </>
        )}
      </section>

      <section
        aria-label="Configurações de backup"
        className="overflow-hidden rounded-2xl border border-white/[0.07] bg-[#10131a]"
      >
        <button
          type="button"
          onClick={() => setConfigsExpanded((v) => !v)}
          aria-expanded={configsExpanded}
          className={`flex min-h-12 w-full items-center justify-between gap-3 px-4 py-3 text-left hover:bg-white/[0.02] sm:px-5 ${FOCUS_RING}`}
        >
          <span className="flex items-center gap-2 text-sm font-semibold text-zinc-100">
            {configsExpanded ? (
              <ChevronDown
                className="h-4 w-4 text-zinc-400"
                aria-hidden="true"
              />
            ) : (
              <ChevronRight
                className="h-4 w-4 text-zinc-400"
                aria-hidden="true"
              />
            )}
            <span>Configurações de backup</span>
            <span className="text-xs font-normal text-zinc-400 tabular-nums">
              ({configs.length}{" "}
              {configs.length === 1 ? "configurada" : "configuradas"})
            </span>
          </span>
          <span className="text-xs text-zinc-400">
            {configsExpanded ? "Recolher" : "Expandir"}
          </span>
        </button>

        {configsExpanded && (
          <div className="space-y-4 border-t border-white/[0.07] p-4 sm:p-5">
            {configs.length > 0 && (
              <div className="flex flex-wrap items-center gap-2">
                {configs.map((cfg) => {
                  const selected =
                    configForm.mode === "edit" &&
                    configForm.backupId === cfg.backup_id;
                  return (
                    <button
                      key={cfg.backup_id}
                      type="button"
                      onClick={() => {
                        setConfigError(null);
                        setConfigForm(formFromConfig(cfg));
                      }}
                      className={`btn-press inline-flex min-h-11 items-center gap-2 rounded-xl border px-3 text-xs font-medium sm:min-h-9 ${
                        selected
                          ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-100"
                          : "border-white/10 bg-white/[0.03] text-zinc-300 hover:bg-white/[0.06]"
                      } ${FOCUS_RING}`}
                    >
                      <span>{cfg.backup_name}</span>
                      {cfg.default && (
                        <span className="rounded bg-white/10 px-1.5 py-0.5 text-[11px] text-zinc-300">
                          Padrão
                        </span>
                      )}
                    </button>
                  );
                })}
                <button
                  type="button"
                  onClick={() => {
                    setConfigError(null);
                    setConfigForm(emptyForm());
                  }}
                  className={BTN_SECONDARY}
                >
                  <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Nova configuração</span>
                </button>
              </div>
            )}

            {configError && (
              <div
                role="alert"
                className="flex items-start gap-2 rounded-xl border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-200"
              >
                <AlertCircle
                  className="mt-0.5 h-4 w-4 shrink-0 text-rose-400"
                  aria-hidden="true"
                />
                <span>{configError}</span>
              </div>
            )}

            <form
              onSubmit={(e) => void handleSaveConfig(e)}
              className="grid grid-cols-1 gap-4 sm:grid-cols-2"
            >
              <div>
                <label
                  htmlFor="backup-cfg-name"
                  className="mb-1.5 block text-xs font-medium text-zinc-300"
                >
                  Nome da configuração
                </label>
                <input
                  id="backup-cfg-name"
                  type="text"
                  value={configForm.backupName}
                  onChange={(e) =>
                    setConfigForm({ ...configForm, backupName: e.target.value })
                  }
                  disabled={configBusy}
                  minLength={3}
                  maxLength={64}
                  placeholder="Ex.: Backup diário"
                  className={INPUT_CLS}
                />
              </div>

              <div>
                <label
                  htmlFor="backup-cfg-max"
                  className="mb-1.5 block text-xs font-medium text-zinc-300"
                >
                  Retenção máxima (0 = ilimitado)
                </label>
                <input
                  id="backup-cfg-max"
                  type="text"
                  inputMode="numeric"
                  value={configForm.maxBackups}
                  onChange={(e) =>
                    setConfigForm({ ...configForm, maxBackups: e.target.value })
                  }
                  disabled={configBusy}
                  className={`tabular-nums ${INPUT_CLS}`}
                />
              </div>

              {configForm.mode === "create" ? (
                <div>
                  <label
                    htmlFor="backup-cfg-type"
                    className="mb-1.5 block text-xs font-medium text-zinc-300"
                  >
                    Tipo de backup
                  </label>
                  <select
                    id="backup-cfg-type"
                    value={configForm.backupType}
                    onChange={(e) =>
                      setConfigForm({
                        ...configForm,
                        backupType: e.target.value as BackupType,
                      })
                    }
                    disabled={configBusy}
                    className={INPUT_CLS}
                  >
                    <option value="zip_vault">Arquivo ZIP (zip_vault)</option>
                    <option value="snapshot">
                      Snapshot incremental (snapshot)
                    </option>
                  </select>
                </div>
              ) : (
                <div>
                  <span className="mb-1.5 block text-xs font-medium text-zinc-300">
                    Tipo de backup
                  </span>
                  <p className="flex h-11 items-center rounded-xl border border-white/[0.07] bg-[#090b0f]/60 px-3.5 text-xs text-zinc-400 sm:h-10">
                    {configForm.backupType === "snapshot"
                      ? "Snapshot incremental (imutável)"
                      : "Arquivo ZIP (zip_vault · imutável)"}
                  </p>
                </div>
              )}

              <div className="flex flex-col justify-center gap-2.5 pt-1">
                <label className="inline-flex min-h-10 cursor-pointer items-center gap-2.5 text-xs text-zinc-200">
                  <input
                    type="checkbox"
                    checked={configForm.compress}
                    onChange={(e) =>
                      setConfigForm({
                        ...configForm,
                        compress: e.target.checked,
                      })
                    }
                    disabled={configBusy}
                    className="h-4 w-4 rounded border-white/20 bg-[#090b0f] accent-emerald-500"
                  />
                  <span>Comprimir arquivo de backup</span>
                </label>

                <label className="inline-flex min-h-10 cursor-pointer items-start gap-2.5 text-xs text-zinc-200">
                  <input
                    type="checkbox"
                    checked={configForm.shutdown}
                    onChange={(e) =>
                      setConfigForm({
                        ...configForm,
                        shutdown: e.target.checked,
                      })
                    }
                    disabled={configBusy}
                    className="mt-0.5 h-4 w-4 rounded border-white/20 bg-[#090b0f] accent-emerald-500"
                  />
                  <span>
                    Parar servidor antes do backup
                    <span className="block text-[11px] text-zinc-400">
                      Garante consistência do mundo durante o backup
                    </span>
                  </span>
                </label>
              </div>

              <div>
                <label
                  htmlFor="backup-cfg-before"
                  className="mb-1.5 block text-xs font-medium text-zinc-300"
                >
                  Comando antes do backup
                </label>
                <input
                  id="backup-cfg-before"
                  type="text"
                  value={configForm.before}
                  onChange={(e) =>
                    setConfigForm({ ...configForm, before: e.target.value })
                  }
                  disabled={configBusy}
                  placeholder="Opcional (ex.: save-off)"
                  className={`font-mono ${INPUT_CLS}`}
                />
              </div>

              <div>
                <label
                  htmlFor="backup-cfg-after"
                  className="mb-1.5 block text-xs font-medium text-zinc-300"
                >
                  Comando após o backup
                </label>
                <input
                  id="backup-cfg-after"
                  type="text"
                  value={configForm.after}
                  onChange={(e) =>
                    setConfigForm({ ...configForm, after: e.target.value })
                  }
                  disabled={configBusy}
                  placeholder="Opcional (ex.: save-on)"
                  className={`font-mono ${INPUT_CLS}`}
                />
              </div>

              <div className="sm:col-span-2">
                <label
                  htmlFor="backup-cfg-excluded"
                  className="mb-1.5 block text-xs font-medium text-zinc-300"
                >
                  Pastas ou arquivos excluídos (um caminho relativo por linha)
                </label>
                <textarea
                  id="backup-cfg-excluded"
                  rows={3}
                  value={configForm.excludedDirs}
                  onChange={(e) =>
                    setConfigForm({
                      ...configForm,
                      excludedDirs: e.target.value,
                    })
                  }
                  disabled={configBusy}
                  placeholder={"logs\ncache"}
                  className="w-full rounded-xl border border-white/10 bg-[#090b0f] p-3 font-mono text-base text-zinc-100 placeholder:text-zinc-500 focus:border-emerald-500/50 focus:outline-none focus:ring-2 focus:ring-emerald-500/25 disabled:opacity-50 sm:text-xs"
                />
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 sm:col-span-2">
                <div>
                  {editingConfig && (
                    <button
                      type="button"
                      disabled={
                        editingConfig.default || configBusy || operationBusy
                      }
                      title={
                        editingConfig.default
                          ? "A configuração padrão de backup não pode ser excluída."
                          : undefined
                      }
                      onClick={() => {
                        setDeleteError(null);
                        setDeleteTarget({
                          kind: "config",
                          config: editingConfig,
                        });
                      }}
                      className={`btn-press inline-flex min-h-11 items-center gap-1.5 rounded-xl border border-rose-500/30 bg-rose-500/10 px-3.5 text-xs font-medium text-rose-200 hover:bg-rose-500/20 disabled:cursor-not-allowed disabled:opacity-45 sm:min-h-10 ${FOCUS_RING}`}
                    >
                      <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>
                        {editingConfig.default
                          ? "Configuração padrão (não excluível)"
                          : "Excluir configuração"}
                      </span>
                    </button>
                  )}
                </div>

                <button
                  type="submit"
                  disabled={configBusy}
                  className={`btn-press inline-flex min-h-11 items-center gap-2 rounded-xl bg-emerald-500 px-4 text-xs font-semibold text-zinc-950 hover:bg-emerald-400 disabled:opacity-45 sm:min-h-10 ${FOCUS_RING}`}
                >
                  {configBusy ? (
                    <Loader2
                      className="h-4 w-4 animate-spin"
                      aria-hidden="true"
                    />
                  ) : (
                    <Save className="h-4 w-4" aria-hidden="true" />
                  )}
                  <span>
                    {configForm.mode === "create"
                      ? "Criar configuração"
                      : "Salvar configuração de backup"}
                  </span>
                </button>
              </div>
            </form>
          </div>
        )}
      </section>

      <BackupRestoreModal
        open={restoreTarget !== null}
        file={restoreTarget}
        serverId={serverId}
        serverName={serverName}
        isRunning={isRunning}
        busy={restoreBusy}
        error={restoreError}
        onCancel={() => {
          if (!restoreBusy) {
            setRestoreTarget(null);
            setRestoreError(null);
          }
        }}
        onConfirm={handleConfirmRestore}
      />

      <BackupDeleteModal
        open={deleteTarget !== null}
        title={
          deleteTarget?.kind === "config"
            ? "Excluir configuração de backup"
            : "Excluir backup"
        }
        description={
          deleteTarget?.kind === "config"
            ? `Excluir a configuração "${deleteTarget.config.backup_name}" de ${serverName}? As regras de retenção desta configuração serão removidas.`
            : `Excluir ${deleteTarget?.file.name ?? ""} do servidor ${serverName}? O arquivo será removido permanentemente e não poderá ser recuperado.`
        }
        confirmLabel={
          deleteTarget?.kind === "config"
            ? "Excluir configuração"
            : "Excluir backup"
        }
        busy={deleteBusy}
        error={deleteError}
        onCancel={() => {
          if (!deleteBusy) {
            setDeleteTarget(null);
            setDeleteError(null);
          }
        }}
        onConfirm={handleConfirmDelete}
      />
    </div>
  );
}
