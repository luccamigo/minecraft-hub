import { useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Cpu,
  Globe,
  HardDrive,
  Loader2,
  Play,
  Power,
  RefreshCw,
  RotateCw,
  Server,
  Users,
} from "lucide-react";
import type {
  ServerAction,
  ServerDetail,
  ServerSummary,
} from "../api/types";
import { ConfirmActionModal } from "./ConfirmActionModal";

interface ServerPanelProps {
  selectedSummary: ServerSummary | null;
  detail: ServerDetail | null;
  loading: boolean;
  error: string | null;
  actionBusy: ServerAction | null;
  feedback: { kind: "success" | "error"; text: string } | null;
  onRefresh: () => void;
  onExecuteAction: (action: ServerAction) => Promise<void>;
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

export function ServerPanel({
  selectedSummary,
  detail,
  loading,
  error,
  actionBusy,
  feedback,
  onRefresh,
  onExecuteAction,
}: ServerPanelProps) {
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
            <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-zinc-400">
              <span className="font-mono text-zinc-500">ID: {serverId}</span>
              {(detail?.type ?? selectedSummary.type) && (
                <span>Tipo: {detail?.type ?? selectedSummary.type}</span>
              )}
              {(metrics?.version ?? selectedSummary.version) && (
                <span>
                  Versão: {metrics?.version ?? selectedSummary.version}
                </span>
              )}
              {(metrics?.port ?? selectedSummary.server_port) !== null &&
                (metrics?.port ?? selectedSummary.server_port) !== undefined && (
                  <span className="tabular-nums">
                    Porta: {metrics?.port ?? selectedSummary.server_port}
                  </span>
                )}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={onRefresh}
              disabled={loading}
              aria-label="Atualizar métricas do servidor"
              className="btn-press inline-flex h-11 items-center gap-2 rounded-xl border border-white/10 bg-white/[0.03] px-3.5 text-sm font-medium text-zinc-200 hover:bg-white/[0.07] disabled:opacity-50"
            >
              <RefreshCw
                className={`h-4 w-4 ${loading ? "animate-spin" : ""}`}
                aria-hidden="true"
              />
              <span>Atualizar</span>
            </button>

            <button
              type="button"
              disabled={Boolean(actionBusy) || isRunning}
              onClick={() => void onExecuteAction("start_server")}
              className="btn-press inline-flex h-11 items-center gap-2 rounded-xl bg-emerald-500 px-4 text-sm font-semibold text-zinc-950 hover:bg-emerald-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400 disabled:cursor-not-allowed disabled:opacity-45"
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
              disabled={Boolean(actionBusy) || !isRunning}
              onClick={() => setPendingAction("restart_server")}
              className="btn-press inline-flex h-11 items-center gap-2 rounded-xl border border-amber-500/35 bg-amber-500/10 px-4 text-sm font-semibold text-amber-300 hover:bg-amber-500/20 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-400 disabled:cursor-not-allowed disabled:opacity-45"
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
              disabled={Boolean(actionBusy) || !isRunning}
              onClick={() => setPendingAction("stop_server")}
              className="btn-press inline-flex h-11 items-center gap-2 rounded-xl border border-rose-500/40 bg-rose-500/15 px-4 text-sm font-semibold text-rose-300 hover:bg-rose-500/25 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rose-400 disabled:cursor-not-allowed disabled:opacity-45"
            >
              {actionBusy === "stop_server" ? (
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              ) : (
                <Power className="h-4 w-4" aria-hidden="true" />
              )}
              <span>Parar</span>
            </button>
          </div>
        </div>

        {feedback && (
          <div
            role={feedback.kind === "error" ? "alert" : "status"}
            className={`mt-4 flex items-start gap-2.5 rounded-xl border px-3.5 py-3 text-sm ${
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
            className="mt-4 flex items-start gap-2.5 rounded-xl border border-rose-500/30 bg-rose-500/10 px-3.5 py-3 text-sm text-rose-200"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" aria-hidden="true" />
            <span>{error}</span>
          </div>
        )}
      </section>

      {loading && !detail ? (
        <div className="flex items-center gap-2.5 rounded-2xl border border-white/[0.07] bg-[#10131a] p-6 text-sm text-zinc-400">
          <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
          <span>Carregando métricas reais do servidor...</span>
        </div>
      ) : (
        <section
          aria-label="Métricas do servidor"
          className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4"
        >
          <article className="rounded-2xl border border-white/[0.07] bg-[#10131a] p-5">
            <div className="flex items-center justify-between text-xs font-medium uppercase tracking-wider text-zinc-400">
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
                className="h-full rounded-full bg-emerald-400 transition-[width] duration-200"
                style={{ width: `${clampPercent(metrics?.cpu ?? null)}%` }}
              />
            </div>
          </article>

          <article className="rounded-2xl border border-white/[0.07] bg-[#10131a] p-5">
            <div className="flex items-center justify-between text-xs font-medium uppercase tracking-wider text-zinc-400">
              <span>Memória RAM</span>
              <HardDrive className="h-4 w-4 text-zinc-500" aria-hidden="true" />
            </div>
            <div className="tabular-nums mt-3 text-2xl font-semibold text-zinc-100">
              {metrics?.memoryUsage ??
                (metrics?.memoryPercent !== null &&
                metrics?.memoryPercent !== undefined
                  ? `${metrics.memoryPercent.toFixed(1)}%`
                  : "—")}
            </div>
            <div className="mt-1 text-xs text-zinc-500 tabular-nums">
              {metrics?.memoryPercent !== null &&
              metrics?.memoryPercent !== undefined
                ? `${metrics.memoryPercent.toFixed(1)}% em uso`
                : "Sem leitura de percentual"}
            </div>
            <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-white/[0.06]">
              <div
                className="h-full rounded-full bg-sky-400 transition-[width] duration-200"
                style={{
                  width: `${clampPercent(metrics?.memoryPercent ?? null)}%`,
                }}
              />
            </div>
          </article>

          <article className="rounded-2xl border border-white/[0.07] bg-[#10131a] p-5">
            <div className="flex items-center justify-between text-xs font-medium uppercase tracking-wider text-zinc-400">
              <span>Jogadores</span>
              <Users className="h-4 w-4 text-zinc-500" aria-hidden="true" />
            </div>
            <div className="tabular-nums mt-3 text-2xl font-semibold text-zinc-100">
              {metrics?.playersOnline !== null &&
              metrics?.playersOnline !== undefined
                ? `${metrics.playersOnline}${
                    metrics.playersMax !== null && metrics.playersMax !== undefined
                      ? ` / ${metrics.playersMax}`
                      : ""
                  }`
                : "—"}
            </div>
            <div className="mt-2 truncate text-xs text-zinc-500">
              {metrics?.players && metrics.players.length > 0
                ? metrics.players.join(", ")
                : "Nenhum jogador listado"}
            </div>
          </article>

          <article className="rounded-2xl border border-white/[0.07] bg-[#10131a] p-5">
            <div className="flex items-center justify-between text-xs font-medium uppercase tracking-wider text-zinc-400">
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