import { useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  ArrowDown,
  Loader2,
  RefreshCw,
  Send,
  Terminal,
  Trash2,
  Wifi,
  WifiOff,
} from "lucide-react";
import type { ConsoleWsStatus } from "../api/types";

interface ConsoleViewProps {
  serverName: string;
  isRunning: boolean;
  logs: string[];
  logsLoading: boolean;
  logsError: string | null;
  wsStatus: ConsoleWsStatus;
  wsError: string | null;
  commandBusy: boolean;
  commandFeedback: { kind: "success" | "error"; text: string } | null;
  onReloadLogs: () => void;
  onClearLogs: () => void;
  onSendCommand: (command: string) => Promise<boolean>;
}

function wsBadge(status: ConsoleWsStatus) {
  switch (status) {
    case "connected":
      return {
        label: "Conectado ao vivo",
        classes: "border-emerald-500/30 bg-emerald-500/15 text-emerald-300",
        icon: <Wifi className="h-3.5 w-3.5" aria-hidden="true" />,
      };
    case "connecting":
      return {
        label: "Conectando…",
        classes: "border-sky-500/30 bg-sky-500/15 text-sky-300",
        icon: <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />,
      };
    case "reconnecting":
      return {
        label: "Reconectando…",
        classes: "border-amber-500/30 bg-amber-500/15 text-amber-300",
        icon: <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />,
      };
    case "error":
      return {
        label: "Erro na conexão",
        classes: "border-rose-500/30 bg-rose-500/15 text-rose-300",
        icon: <WifiOff className="h-3.5 w-3.5" aria-hidden="true" />,
      };
    default:
      return {
        label: "Desconectado",
        classes: "border-zinc-700 bg-zinc-800/80 text-zinc-300",
        icon: <WifiOff className="h-3.5 w-3.5" aria-hidden="true" />,
      };
  }
}

export function ConsoleView({
  serverName,
  isRunning,
  logs,
  logsLoading,
  logsError,
  wsStatus,
  wsError,
  commandBusy,
  commandFeedback,
  onReloadLogs,
  onClearLogs,
  onSendCommand,
}: ConsoleViewProps) {
  const [command, setCommand] = useState("");
  const [autoScroll, setAutoScroll] = useState(true);
  const outputRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!autoScroll) return;
    const el = outputRef.current;
    if (el) {
      el.scrollTop = el.scrollHeight;
    }
  }, [logs, autoScroll]);

  function handleScroll() {
    const el = outputRef.current;
    if (!el) return;
    const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight <= 32;
    setAutoScroll(nearBottom);
  }

  function scrollToBottom() {
    const el = outputRef.current;
    if (el) {
      el.scrollTop = el.scrollHeight;
    }
    setAutoScroll(true);
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const trimmed = command.trim();
    if (!trimmed || commandBusy || !isRunning) return;
    const ok = await onSendCommand(trimmed);
    if (ok) {
      setCommand("");
    }
  }

  const badge = wsBadge(wsStatus);

  return (
    <section
      aria-label={`Console ao vivo de ${serverName}`}
      className="flex flex-col overflow-hidden rounded-2xl border border-white/[0.07] bg-[#10131a]"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/[0.07] px-4 py-3 sm:px-5">
        <div className="flex flex-wrap items-center gap-2.5">
          <span className="inline-flex items-center gap-2 text-sm font-semibold text-zinc-100">
            <Terminal className="h-4 w-4 text-emerald-400" aria-hidden="true" />
            <span>Console ao vivo</span>
          </span>
          <span
            className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${badge.classes}`}
          >
            {badge.icon}
            <span>{badge.label}</span>
          </span>
        </div>

        <div className="flex items-center gap-2">
          {!autoScroll && (
            <button
              type="button"
              onClick={scrollToBottom}
              className="btn-press inline-flex min-h-11 sm:min-h-9 sm:h-9 items-center focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/80 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090b0f] gap-1.5 rounded-lg border border-emerald-500/30 bg-emerald-500/15 px-3 text-xs font-medium text-emerald-200 hover:bg-emerald-500/25"
            >
              <ArrowDown className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Ir ao final</span>
            </button>
          )}
          <button
            type="button"
            onClick={onReloadLogs}
            disabled={logsLoading}
            className="btn-press inline-flex min-h-11 sm:min-h-9 sm:h-9 items-center focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/80 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090b0f] gap-1.5 rounded-lg border border-white/10 bg-white/[0.04] px-3 text-xs font-medium text-zinc-200 hover:bg-white/[0.08] disabled:opacity-50"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${logsLoading ? "animate-spin" : ""}`}
              aria-hidden="true"
            />
            <span>Recarregar logs</span>
          </button>
          <button
            type="button"
            onClick={onClearLogs}
            className="btn-press inline-flex min-h-11 sm:min-h-9 sm:h-9 items-center focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/80 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090b0f] gap-1.5 rounded-lg border border-white/10 bg-white/[0.04] px-3 text-xs font-medium text-zinc-300 hover:bg-white/[0.08]"
          >
            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Limpar</span>
          </button>
        </div>
      </div>

      {wsError && (
        <div
          role="alert"
          className="flex items-start gap-2 border-b border-rose-500/25 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-200 sm:px-5"
        >
          <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-400" aria-hidden="true" />
          <span>{wsError}</span>
        </div>
      )}

      {logsError && (
        <div
          role="alert"
          className="flex items-start gap-2 border-b border-amber-500/25 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-200 sm:px-5"
        >
          <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" aria-hidden="true" />
          <span>{logsError}</span>
        </div>
      )}

      <div
        ref={outputRef}
        onScroll={handleScroll}
        role="log"
        aria-live="off"
        aria-label="Saída do console"
        className="h-80 overflow-y-auto bg-[#050709] p-4 font-mono text-xs leading-relaxed text-zinc-200 sm:h-96"
      >
        {logsLoading && logs.length === 0 ? (
          <div className="flex items-center gap-2 text-zinc-500">
            <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            <span>Carregando logs recentes…</span>
          </div>
        ) : logs.length === 0 ? (
          <p className="text-zinc-500">
            Nenhuma linha de log recebida ainda para este servidor.
          </p>
        ) : (
          logs.map((line, index) => (
            <div
              key={`${index}-${line.slice(0, 24)}`}
              className="whitespace-pre-wrap break-words py-0.5 text-zinc-200"
            >
              {line}
            </div>
          ))
        )}
      </div>

      <div className="border-t border-white/[0.07] bg-[#0c0f15] p-3 sm:px-5 sm:py-3.5">
        {!isRunning && (
          <p className="mb-2.5 text-xs text-amber-300">
            Servidor parado — inicie o servidor para enviar comandos pelo console.
          </p>
        )}

        {commandFeedback && (
          <div
            role={commandFeedback.kind === "error" ? "alert" : "status"}
            className={`mb-2.5 rounded-lg border px-3 py-2 text-xs ${
              commandFeedback.kind === "error"
                ? "border-rose-500/30 bg-rose-500/10 text-rose-200"
                : "border-emerald-500/30 bg-emerald-500/10 text-emerald-200"
            }`}
          >
            {commandFeedback.text}
          </div>
        )}

        <form onSubmit={(e) => void handleSubmit(e)} className="flex gap-2">
          <label htmlFor="console-command-input" className="sr-only">
            Comando do console
          </label>
          <input
            id="console-command-input"
            type="text"
            value={command}
            onChange={(e) => setCommand(e.target.value)}
            disabled={!isRunning || commandBusy}
            placeholder={
              isRunning
                ? "Enviar comando (ex.: list, say Olá)…"
                : "Servidor parado"
            }
            autoComplete="off"
            spellCheck={false}
            className="h-11 flex-1 rounded-xl border border-white/10 bg-[#050709] px-3.5 font-mono text-base sm:text-sm text-zinc-100 placeholder:text-zinc-500 focus:border-emerald-500/50 focus:outline-none focus:ring-2 focus:ring-emerald-500/25 disabled:cursor-not-allowed disabled:opacity-50"
          />
          <button
            type="submit"
            disabled={!isRunning || commandBusy || command.trim().length === 0}
            className="btn-press inline-flex h-11 items-center justify-center gap-2 rounded-xl bg-emerald-500 px-4 text-sm font-semibold text-zinc-950 hover:bg-emerald-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/80 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090b0f] disabled:cursor-not-allowed disabled:opacity-45"
          >
            {commandBusy ? (
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            ) : (
              <Send className="h-4 w-4" aria-hidden="true" />
            )}
            <span>Enviar</span>
          </button>
        </form>
      </div>
    </section>
  );
}
