import { useRef, useState } from "react";
import {
  AlertCircle,
  Archive,
  CheckCircle2,
  Cpu,
  FolderOpen,
  Globe,
  HardDrive,
  LayoutDashboard,
  Loader2,
  Play,
  Power,
  RefreshCw,
  RotateCw,
  Server,
  Settings,
  Terminal,
  Users,
} from "lucide-react";
import type {
  BackupOperationState,
  ConsoleWsStatus,
  HistoryPoint,
  ServerAction,
  ServerDetail,
  ServerSummary,
} from "../api/types";
import { ConfirmActionModal } from "./ConfirmActionModal";
import { ConsoleView } from "./ConsoleView";
import { FilesView } from "./FilesView";
import { BackupsView } from "./BackupsView";
import { SettingsView } from "./SettingsView";
import { HistoryChart } from "./HistoryChart";

export type ServerTab = "dashboard" | "console" | "files" | "backups" | "settings";

interface ServerPanelProps {
  selectedSummary: ServerSummary | null;
  detail: ServerDetail | null;
  loading: boolean;
  error: string | null;
  actionBusy: ServerAction | null;
  feedback: { kind: "success" | "error"; text: string } | null;
  history: HistoryPoint[];
  historyLoading: boolean;
  historyError: string | null;
  logs: string[];
  logsLoading: boolean;
  logsError: string | null;
  wsStatus: ConsoleWsStatus;
  wsError: string | null;
  commandBusy: boolean;
  commandFeedback: { kind: "success" | "error"; text: string } | null;
  onRefresh: () => void;
  onExecuteAction: (action: ServerAction) => Promise<void>;
  onReloadLogs: () => void;
  onClearLogs: () => void;
  onSendCommand: (command: string) => Promise<boolean>;
  onServerCloned?: (result: { sourceName: string; newServerId: string }) => void;
  onServerDeleted?: (result: { serverId: string; serverName: string; removedFiles: boolean }) => void;
  onUnauthorized: () => void;
}

function statusBadge(detail: ServerDetail | null, summary: ServerSummary | null) {
  const crashed = detail?.metrics.crashed ?? false;
  const updating = detail?.metrics.updating ?? false;
  const waitingStart = detail?.metrics.waitingStart ?? false;
  const running = detail?.metrics.running ?? summary?.running ?? false;

  if (crashed) {
    return {
      label: "Falha (crash)",
      classes: "border-rose-500/35 bg-rose-500/15 text-rose-300",
      dot: "bg-rose-400",
    };
  }
  if (updating) {
    return {
      label: "Atualizando",
      classes: "border-amber-500/35 bg-amber-500/15 text-amber-300",
      dot: "bg-amber-400",
    };
  }
  if (waitingStart) {
    return {
      label: "Iniciando",
      classes: "border-amber-500/35 bg-amber-500/15 text-amber-300",
      dot: "bg-amber-400",
    };
  }
  if (running) {
    return {
      label: "Online",
      classes: "border-emerald-500/30 bg-emerald-500/15 text-emerald-300",
      dot: "bg-emerald-400",
    };
  }
  return {
    label: "Parado",
    classes: "border-zinc-700 bg-zinc-800/80 text-zinc-300",
    dot: "bg-zinc-500",
  };
}

function clampPercent(value: number | null): number {
  if (value === null) return 0;
  return Math.max(0, Math.min(100, value));
}

function formatMemoryValue(metrics: ServerDetail["metrics"] | undefined): string {
  if (!metrics) return "—";
  if (metrics.memoryUsage) return metrics.memoryUsage;
  if (metrics.memoryMb !== null && metrics.memoryMb !== undefined) {
    return `${metrics.memoryMb.toFixed(0)} MB`;
  }
  if (metrics.memoryPercent !== null && metrics.memoryPercent !== undefined) {
    return `${metrics.memoryPercent.toFixed(1)}%`;
  }
  return "—";
}

export function ServerPanel({
  selectedSummary,
  detail,
  loading,
  error,
  actionBusy,
  feedback,
  history,
  historyLoading,
  historyError,
  logs,
  logsLoading,
  logsError,
  wsStatus,
  wsError,
  commandBusy,
  commandFeedback,
  onRefresh,
  onExecuteAction,
  onReloadLogs,
  onClearLogs,
  onSendCommand,
  onServerCloned,
  onServerDeleted,
  onUnauthorized,
}: ServerPanelProps) {
  const [activeTab, setActiveTab] = useState<ServerTab>("dashboard");
  const [backupOps, setBackupOps] = useState<Record<string, BackupOperationState>>({});
  const tabRefs = useRef<Partial<Record<ServerTab, HTMLButtonElement | null>>>({});
  const [pendingAction, setPendingAction] = useState<
    Exclude<ServerAction, "start_server"> | null
  >(null);

  if (!selectedSummary) {
    return (
      <section className="flex flex-1 flex-col items-center justify-center rounded-2xl border border-dashed border-white/10 bg-[#10131a]/60 px-6 py-16 text-center">
        <Server className="h-10 w-10 text-zinc-600" aria-hidden="true" />
        <h2 className="mt-4 text-base font-semibold text-zinc-200">
          Nenhum servidor selecionado
        </h2>
        <p className="mt-1.5 max-w-md text-sm text-zinc-400">
          Selecione um servidor na barra lateral para ver status, métricas reais
          e controles de energia.
        </p>
      </section>
    );
  }

  const serverName = detail?.server_name ?? selectedSummary.server_name;
  const serverId = detail?.server_id ?? selectedSummary.server_id;
  const badge = statusBadge(detail, selectedSummary);
  const isRunning = detail?.metrics.running ?? selectedSummary.running ?? false;
  const metrics = detail?.metrics;

  async function handleConfirmPending() {
    if (!pendingAction) return;
    const action = pendingAction;
    await onExecuteAction(action);
    setPendingAction(null);
  }

  return (
    <div className="space-y-6">
      <section
        aria-label="Contexto do servidor selecionado"
        className="rounded-2xl border border-white/[0.07] bg-[#10131a] p-5 sm:p-6"
      >
        <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="truncate text-xl font-semibold tracking-tight text-zinc-50 sm:text-2xl">
                {serverName}
              </h1>
              <span
                className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${badge.classes}`}
              >
                <span className={`h-1.5 w-1.5 rounded-full ${badge.dot}`} aria-hidden="true" />
                {badge.label}
              </span>
            </div>
            <p className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-zinc-400">
              <span className="font-mono text-zinc-400">ID: {serverId}</span>
              {(detail?.type ?? selectedSummary.type) && (
                <span>Tipo: {detail?.type ?? selectedSummary.type}</span>
              )}
              {(metrics?.port ?? selectedSummary.server_port) !== null &&
                (metrics?.port ?? selectedSummary.server_port) !== undefined && (
                  <span className="tabular-nums">
                    Porta: {metrics?.port ?? selectedSummary.server_port}
                  </span>
                )}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => void onExecuteAction("start_server")}
              disabled={actionBusy !== null || isRunning}
              className="btn-press inline-flex h-11 items-center justify-center gap-2 rounded-xl bg-emerald-500 px-4 text-sm font-semibold text-zinc-950 hover:bg-emerald-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/80 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090b0f] disabled:cursor-not-allowed disabled:opacity-45"
            >
              {actionBusy === "start_server" ? (
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              ) : (
                <Play className="h-4 w-4" aria-hidden="true" />
              )}
              <span>Iniciar</span>
            </button>

            <button
              type="button"
              onClick={() => setPendingAction("restart_server")}
              disabled={actionBusy !== null || !isRunning}
              className="btn-press inline-flex h-11 items-center justify-center gap-2 rounded-xl border border-white/15 bg-white/[0.05] px-4 text-sm font-medium text-zinc-100 hover:bg-white/[0.1] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/80 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090b0f] disabled:cursor-not-allowed disabled:opacity-45"
            >
              {actionBusy === "restart_server" ? (
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              ) : (
                <RotateCw className="h-4 w-4" aria-hidden="true" />
              )}
              <span>Reiniciar</span>
            </button>

            <button
              type="button"
              onClick={() => setPendingAction("stop_server")}
              disabled={actionBusy !== null || !isRunning}
              className="btn-press inline-flex h-11 items-center justify-center gap-2 rounded-xl border border-rose-500/35 bg-rose-500/10 px-4 text-sm font-medium text-rose-200 hover:bg-rose-500/20 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/80 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090b0f] disabled:cursor-not-allowed disabled:opacity-45"
            >
              {actionBusy === "stop_server" ? (
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              ) : (
                <Power className="h-4 w-4" aria-hidden="true" />
              )}
              <span>Parar</span>
            </button>

            <button
              type="button"
              onClick={onRefresh}
              disabled={loading}
              aria-label="Atualizar métricas do servidor"
              className="btn-press inline-flex h-11 items-center justify-center gap-2 rounded-xl border border-white/10 bg-white/[0.04] px-3.5 text-sm font-medium text-zinc-200 hover:bg-white/[0.08] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/80 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090b0f] disabled:opacity-50"
            >
              <RefreshCw
                className={`h-4 w-4 ${loading ? "animate-spin" : ""}`}
                aria-hidden="true"
              />
              <span className="hidden sm:inline">Atualizar</span>
            </button>
          </div>
        </div>

        <div
          role="tablist"
          aria-label="Visões do servidor"
          className="mt-5 flex gap-2 overflow-x-auto border-t border-white/[0.06] pt-4"
          onKeyDown={(e) => {
            const order: ServerTab[] = [
              "dashboard",
              "console",
              "files",
              "backups",
              "settings",
            ];
            const idx = order.indexOf(activeTab);
            let nextIdx = -1;
            if (e.key === "ArrowRight") nextIdx = (idx + 1) % order.length;
            else if (e.key === "ArrowLeft")
              nextIdx = (idx - 1 + order.length) % order.length;
            else if (e.key === "Home") nextIdx = 0;
            else if (e.key === "End") nextIdx = order.length - 1;
            if (nextIdx >= 0) {
              e.preventDefault();
              const nextTab = order[nextIdx];
              setActiveTab(nextTab);
              tabRefs.current[nextTab]?.focus();
            }
          }}
        >
          {(
            [
              {
                id: "dashboard",
                label: "Dashboard",
                icon: <LayoutDashboard className="h-4 w-4" aria-hidden="true" />,
              },
              {
                id: "console",
                label: "Console ao vivo",
                icon: <Terminal className="h-4 w-4" aria-hidden="true" />,
              },
              {
                id: "files",
                label: "Arquivos",
                icon: <FolderOpen className="h-4 w-4" aria-hidden="true" />,
              },
              {
                id: "backups",
                label: "Backups",
                icon: <Archive className="h-4 w-4" aria-hidden="true" />,
              },
              {
                id: "settings",
                label: "Configurações",
                icon: <Settings className="h-4 w-4" aria-hidden="true" />,
              },
            ] as const
          ).map((tab) => {
            const active = activeTab === tab.id;
            const showWsDot = tab.id === "console" && wsStatus === "connected";
            const showBackupDot =
              tab.id === "backups" && !active && Boolean(backupOps[serverId]);
            return (
              <button
                key={tab.id}
                ref={(el) => {
                  tabRefs.current[tab.id] = el;
                }}
                type="button"
                role="tab"
                id={`tab-${tab.id}`}
                aria-selected={active}
                aria-controls={`panel-${tab.id}`}
                tabIndex={active ? 0 : -1}
                onClick={() => setActiveTab(tab.id)}
                className={`btn-press inline-flex min-h-11 sm:min-h-10 sm:h-10 shrink-0 items-center gap-2 rounded-xl px-3.5 text-sm font-medium transition-colors ${
                  active
                    ? "bg-emerald-500/15 text-emerald-300 ring-1 ring-emerald-500/30"
                    : "text-zinc-400 hover:bg-white/[0.04] hover:text-zinc-200"
                } focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/80 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090b0f]`}
              >
                {tab.icon}
                <span>{tab.label}</span>
                {showWsDot && (
                  <span
                    className="h-2 w-2 rounded-full bg-emerald-400"
                    aria-label="WebSocket conectado"
                  />
                )}
                {showBackupDot && (
                  <span
                    className="h-2 w-2 rounded-full bg-sky-400"
                    aria-label="Operação de backup em andamento"
                  />
                )}
              </button>
            );
          })}
        </div>

        {feedback && (
          <div
            role={feedback.kind === "error" ? "alert" : "status"}
            className={`mt-4 flex items-start gap-2.5 rounded-xl border px-3.5 py-2.5 text-sm ${
              feedback.kind === "error"
                ? "border-rose-500/30 bg-rose-500/10 text-rose-200"
                : "border-emerald-500/30 bg-emerald-500/10 text-emerald-200"
            }`}
          >
            {feedback.kind === "error" ? (
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" aria-hidden="true" />
            ) : (
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" aria-hidden="true" />
            )}
            <span>{feedback.text}</span>
          </div>
        )}

        {error && (
          <div
            role="alert"
            className="mt-4 flex items-start gap-2.5 rounded-xl border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-sm text-rose-200"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" aria-hidden="true" />
            <span>{error}</span>
          </div>
        )}
      </section>

      <div
        role="tabpanel"
        id={`panel-${activeTab}`}
        aria-labelledby={`tab-${activeTab}`}
        className="space-y-6"
      >
      {activeTab === "dashboard" ? (
        <>
          {!loading && detail && !isRunning && (
            <div
              role="status"
              className="rounded-xl border border-zinc-700/80 bg-zinc-900/70 px-4 py-3 text-xs text-zinc-300"
            >
              Servidor offline no momento. Use <strong>Iniciar</strong> para
              subir o processo e coletar telemetria em tempo real.
            </div>
          )}

          {loading && !detail ? (
            <section
              aria-label="Carregando métricas"
              className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4"
            >
              {Array.from({ length: 4 }).map((_, index) => (
                <div
                  key={index}
                  className="h-32 animate-pulse rounded-2xl border border-white/[0.06] bg-[#10131a]"
                />
              ))}
            </section>
          ) : (
            <section
              aria-label="Métricas em tempo real"
              className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4"
            >
              <article className="rounded-2xl border border-white/[0.07] bg-[#10131a] p-5">
                <div className="flex items-center justify-between text-xs font-medium text-zinc-400">
                  <span>CPU</span>
                  <Cpu className="h-4 w-4 text-zinc-500" aria-hidden="true" />
                </div>
                <div className="tabular-nums mt-3 text-2xl font-semibold text-zinc-100">
                  {metrics?.cpu !== null && metrics?.cpu !== undefined
                    ? `${metrics.cpu.toFixed(1)}%`
                    : "—"}
                </div>
                <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-white/[0.06]">
                  <div
                    className="h-full w-full origin-left rounded-full bg-emerald-400 transition-transform duration-200"
                    style={{ transform: `scaleX(${clampPercent(metrics?.cpu ?? null) / 100})` }}
                  />
                </div>
              </article>

              <article className="rounded-2xl border border-white/[0.07] bg-[#10131a] p-5">
                <div className="flex items-center justify-between text-xs font-medium text-zinc-400">
                  <span>Memória RAM</span>
                  <HardDrive className="h-4 w-4 text-zinc-500" aria-hidden="true" />
                </div>
                <div className="tabular-nums mt-3 text-2xl font-semibold text-zinc-100">
                  {formatMemoryValue(metrics)}
                </div>
                <div className="mt-1 text-xs text-zinc-400 tabular-nums">
                  {metrics?.memoryPercent !== null &&
                  metrics?.memoryPercent !== undefined
                    ? `${metrics.memoryPercent.toFixed(1)}% em uso`
                    : "Sem leitura de percentual"}
                </div>
                <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-white/[0.06]">
                  <div
                    className={`h-full w-full origin-left rounded-full transition-transform duration-200 ${
                      (metrics?.memoryPercent ?? 0) >= 92
                        ? "bg-rose-400"
                        : (metrics?.memoryPercent ?? 0) >= 80
                          ? "bg-amber-400"
                          : "bg-sky-400"
                    }`}
                    style={{
                      transform: `scaleX(${clampPercent(metrics?.memoryPercent ?? null) / 100})`,
                    }}
                  />
                </div>
              </article>

              <article className="rounded-2xl border border-white/[0.07] bg-[#10131a] p-5">
                <div className="flex items-center justify-between text-xs font-medium text-zinc-400">
                  <span>Jogadores</span>
                  <Users className="h-4 w-4 text-zinc-500" aria-hidden="true" />
                </div>
                <div className="tabular-nums mt-3 text-2xl font-semibold text-zinc-100">
                  {metrics?.playersOnline !== null &&
                  metrics?.playersOnline !== undefined
                    ? `${metrics.playersOnline}${
                        metrics.playersMax !== null &&
                        metrics.playersMax !== undefined
                          ? ` / ${metrics.playersMax}`
                          : ""
                      }`
                    : "—"}
                </div>
                <div className="mt-2 truncate text-xs text-zinc-400">
                  {metrics?.players && metrics.players.length > 0
                    ? metrics.players.join(", ")
                    : "Nenhum jogador listado"}
                </div>
              </article>

              <article className="rounded-2xl border border-white/[0.07] bg-[#10131a] p-5">
                <div className="flex items-center justify-between text-xs font-medium text-zinc-400">
                  <span>Ambiente</span>
                  <Globe className="h-4 w-4 text-zinc-500" aria-hidden="true" />
                </div>
                <dl className="mt-3 space-y-1.5 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <dt className="text-zinc-500">Mundo</dt>
                    <dd className="truncate font-medium text-zinc-200">
                      {metrics?.worldName ?? "—"}
                    </dd>
                  </div>
                  <div className="flex items-center justify-between gap-2">
                    <dt className="text-zinc-500">Versão</dt>
                    <dd className="truncate font-medium text-zinc-200">
                      {metrics?.version ?? "—"}
                    </dd>
                  </div>
                  <div className="flex items-center justify-between gap-2">
                    <dt className="text-zinc-500">Iniciado</dt>
                    <dd className="truncate tabular-nums font-medium text-zinc-200">
                      {metrics?.uptime ?? "—"}
                    </dd>
                  </div>
                </dl>
              </article>
            </section>
          )}

          <HistoryChart
            history={history}
            loading={historyLoading}
            error={historyError}
          />
        </>
      ) : activeTab === "files" ? (
        <FilesView
          key={serverId}
          serverId={serverId}
          serverName={serverName}
          onUnauthorized={onUnauthorized}
        />
      ) : activeTab === "backups" ? (
        <BackupsView
          key={serverId}
          serverId={serverId}
          serverName={serverName}
          isRunning={isRunning}
          activeOperation={backupOps[serverId] ?? null}
          onOperationChange={(op) =>
            setBackupOps((prev) => {
              const next = { ...prev };
              if (op) next[serverId] = op;
              else delete next[serverId];
              return next;
            })
          }
          onServerRefresh={onRefresh}
          onUnauthorized={onUnauthorized}
        />
      ) : activeTab === "settings" ? (
        <SettingsView
          key={serverId}
          serverId={serverId}
          serverName={serverName}
          isRunning={isRunning}
          serverPort={metrics?.port ?? selectedSummary.server_port ?? null}
          playersOnline={metrics?.playersOnline ?? null}
          onServerCloned={onServerCloned}
          onServerDeleted={onServerDeleted}
          onUnauthorized={onUnauthorized}
        />
      ) : (
        <ConsoleView
          key={serverId}
          serverName={serverName}
          isRunning={isRunning}
          logs={logs}
          logsLoading={logsLoading}
          logsError={logsError}
          wsStatus={wsStatus}
          wsError={wsError}
          commandBusy={commandBusy}
          commandFeedback={commandFeedback}
          onReloadLogs={onReloadLogs}
          onClearLogs={onClearLogs}
          onSendCommand={onSendCommand}
        />
      )}

      </div>

      <ConfirmActionModal
        open={pendingAction !== null}
        action={pendingAction}
        serverName={serverName}
        serverId={serverId}
        playersOnline={metrics?.playersOnline ?? null}
        busy={actionBusy !== null}
        onCancel={() => setPendingAction(null)}
        onConfirm={() => void handleConfirmPending()}
      />
    </div>
  );
}
