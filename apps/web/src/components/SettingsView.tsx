import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertCircle, Copy, Loader2, RefreshCw, Save, Settings2, Trash2 } from "lucide-react";
import { ApiError } from "../api/client";
import {
  fileErrorMessage,
  readFile,
  saveFile,
  updateServerConfig,
} from "../api/files";
import type { ServerConfigPatch } from "../api/types";
import { cloneServer, deleteServer, lifecycleErrorMessage } from "../api/servers";
import { CloneServerModal, DeleteServerModal } from "./ServerLifecycleModals";

const PROPERTIES_PATH = "server.properties";

interface SettingsViewProps {
  serverId: string;
  serverName: string;
  isRunning?: boolean;
  serverPort?: number | null;
  playersOnline?: number | null;
  onServerCloned?: (result: { sourceName: string; newServerId: string }) => void;
  onServerDeleted?: (result: { serverId: string; serverName: string; removedFiles: boolean }) => void;
  onUnauthorized: () => void;
}

type Feedback = { kind: "success" | "error"; text: string } | null;

interface PropLine {
  raw: string;
  key: string | null;
  value: string;
}

export function parseProperties(text: string): PropLine[] {
  return text.split(/\r?\n/).map((raw) => {
    const trimmed = raw.trim();
    if (!trimmed || trimmed.startsWith("#") || trimmed.startsWith("!")) {
      return { raw, key: null, value: "" };
    }
    const idx = raw.indexOf("=");
    if (idx < 0) return { raw, key: null, value: "" };
    return { raw, key: raw.slice(0, idx).trim(), value: raw.slice(idx + 1) };
  });
}

export function serializeProperties(
  lines: PropLine[],
  edits: Record<string, string>,
): string {
  return lines
    .map((line) =>
      line.key !== null && line.key in edits && edits[line.key] !== line.value
        ? `${line.key}=${edits[line.key]}`
        : line.raw,
    )
    .join("\n");
}

type TriState = "" | "true" | "false";

const inputCls =
  "h-11 w-full rounded-xl border border-white/10 bg-[#050709] px-3.5 text-base text-zinc-100 placeholder:text-zinc-500 focus:border-emerald-500/50 focus:outline-none focus:ring-2 focus:ring-emerald-500/25 sm:text-sm";
const labelCls = "block text-xs font-medium text-zinc-400";

function FeedbackBox({ feedback }: { feedback: Feedback }) {
  if (!feedback) return null;
  return (
    <div
      role={feedback.kind === "error" ? "alert" : "status"}
      className={`mt-4 rounded-xl border px-3.5 py-2.5 text-xs ${
        feedback.kind === "error"
          ? "border-rose-500/30 bg-rose-500/10 text-rose-200"
          : "border-emerald-500/30 bg-emerald-500/10 text-emerald-200"
      }`}
    >
      {feedback.text}
    </div>
  );
}

export function SettingsView({
  serverId,
  serverName,
  isRunning = false,
  serverPort = null,
  playersOnline = null,
  onServerCloned,
  onServerDeleted,
  onUnauthorized,
}: SettingsViewProps) {
  // --- Configuração do Crafty (PATCH /config): vazio = não alterar ---
  const [name, setName] = useState("");
  const [stopCommand, setStopCommand] = useState("");
  const [port, setPort] = useState("");
  const [autoStartDelay, setAutoStartDelay] = useState("");
  const [shutdownTimeout, setShutdownTimeout] = useState("");
  const [autoStart, setAutoStart] = useState<TriState>("");
  const [crashDetection, setCrashDetection] = useState<TriState>("");
  const [countPlayers, setCountPlayers] = useState<TriState>("");
  const [showStatus, setShowStatus] = useState<TriState>("");
  const [cfgBusy, setCfgBusy] = useState(false);
  const [cfgFeedback, setCfgFeedback] = useState<Feedback>(null);

  // --- server.properties (files/content) ---
  const [lines, setLines] = useState<PropLine[] | null>(null);
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [epoch, setEpoch] = useState<number | null>(null);
  const [propLoading, setPropLoading] = useState(true);
  const [propBusy, setPropBusy] = useState(false);
  const [propFeedback, setPropFeedback] = useState<Feedback>(null);
  const [propConflict, setPropConflict] = useState(false);
  const [filter, setFilter] = useState("");

  const fail = useCallback(
    (err: unknown, fallback: string) => {
      if (err instanceof ApiError && err.status === 401) onUnauthorized();
      return fileErrorMessage(err, fallback);
    },
    [onUnauthorized],
  );

  const loadProps = useCallback(async () => {
    setPropLoading(true);
    setPropFeedback(null);
    setPropConflict(false);
    try {
      const file = await readFile(serverId, PROPERTIES_PATH);
      setLines(parseProperties(file.content));
      setEpoch(file.modifiedEpoch);
      setEdits({});
    } catch (err) {
      setLines(null);
      setPropFeedback({
        kind: "error",
        text:
          err instanceof ApiError && err.status === 404
            ? "server.properties não encontrado. Inicie o servidor ao menos uma vez para gerá-lo."
            : fail(err, "Não foi possível ler o server.properties."),
      });
    } finally {
      setPropLoading(false);
    }
  }, [serverId, fail]);

  useEffect(() => {
    void loadProps();
  }, [loadProps]);

  function buildPatch(): { patch: ServerConfigPatch; error?: string } {
    const patch: ServerConfigPatch = {};
    if (name.trim()) {
      if (name.trim().length < 2) return { patch, error: "O nome do servidor precisa ter ao menos 2 caracteres." };
      patch.server_name = name.trim();
    }
    if (stopCommand.trim()) patch.stop_command = stopCommand.trim();
    const num = (value: string, label: string, min: number, max: number) => {
      if (!value.trim()) return undefined;
      const n = Number(value);
      if (!Number.isInteger(n) || n < min || n > max) {
        throw new Error(`${label} deve ser um número inteiro entre ${min} e ${max}.`);
      }
      return n;
    };
    try {
      const p = num(port, "Porta", 1, 65535);
      if (p !== undefined) patch.server_port = p;
      const d = num(autoStartDelay, "Atraso da inicialização automática (s)", 0, 3600);
      if (d !== undefined) patch.auto_start_delay = d;
      const t = num(shutdownTimeout, "Tempo limite de desligamento (s)", 1, 600);
      if (t !== undefined) patch.shutdown_timeout = t;
    } catch (err) {
      return { patch, error: (err as Error).message };
    }
    const tri = (v: TriState) => (v === "" ? undefined : v === "true");
    if (tri(autoStart) !== undefined) patch.auto_start = tri(autoStart);
    if (tri(crashDetection) !== undefined) patch.crash_detection = tri(crashDetection);
    if (tri(countPlayers) !== undefined) patch.count_players = tri(countPlayers);
    if (tri(showStatus) !== undefined) patch.show_status = tri(showStatus);
    return { patch };
  }

  async function handleConfigSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (cfgBusy) return;
    const { patch, error } = buildPatch();
    if (error) {
      setCfgFeedback({ kind: "error", text: error });
      return;
    }
    if (Object.keys(patch).length === 0) {
      setCfgFeedback({ kind: "error", text: "Preencha ao menos um campo para alterar." });
      return;
    }
    setCfgBusy(true);
    setCfgFeedback(null);
    try {
      const updated = await updateServerConfig(serverId, patch);
      setCfgFeedback({
        kind: "success",
        text: `Configuração atualizada (${updated.join(", ")}).`,
      });
      setName("");
      setStopCommand("");
      setPort("");
      setAutoStartDelay("");
      setShutdownTimeout("");
      setAutoStart("");
      setCrashDetection("");
      setCountPlayers("");
      setShowStatus("");
    } catch (err) {
      const text =
        err instanceof ApiError && err.status === 403
          ? err.message || "Sem permissão para alterar configurações deste servidor."
          : fail(err, "Não foi possível atualizar as configurações do servidor.");
      setCfgFeedback({ kind: "error", text });
    } finally {
      setCfgBusy(false);
    }
  }

  const changedKeys = useMemo(
    () =>
      lines
        ? lines.filter((l) => l.key !== null && l.key in edits && edits[l.key] !== l.value).map((l) => l.key as string)
        : [],
    [lines, edits],
  );

  async function handlePropsSave(overwrite: boolean) {
    if (!lines || propBusy) return;
    setPropBusy(true);
    setPropFeedback(null);
    try {
      const content = serializeProperties(lines, edits);
      const newEpoch = await saveFile(serverId, PROPERTIES_PATH, content, {
        modifiedEpoch: epoch,
        overwrite: overwrite || epoch === null,
      });
      setLines(parseProperties(content));
      setEdits({});
      setEpoch(newEpoch ?? epoch);
      setPropConflict(false);
      setPropFeedback({
        kind: "success",
        text: "server.properties salvo. Reinicie o servidor para aplicar as mudanças.",
      });
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setPropConflict(true);
        return;
      }
      setPropFeedback({ kind: "error", text: fail(err, "Não foi possível salvar o server.properties.") });
    } finally {
      setPropBusy(false);
    }
  }

  const visible = (lines ?? []).filter(
    (l) => l.key !== null && l.key.toLowerCase().includes(filter.trim().toLowerCase()),
  );

  const triSelect = (id: string, label: string, value: TriState, set: (v: TriState) => void) => (
    <div>
      <label htmlFor={id} className={labelCls}>
        {label}
      </label>
      <select
        id={id}
        value={value}
        onChange={(e) => set(e.target.value as TriState)}
        className={`${inputCls} mt-1.5`}
      >
        <option value="">Não alterar</option>
        <option value="true">Ativado</option>
        <option value="false">Desativado</option>
      </select>
    </div>
  );

  const [cloneOpen, setCloneOpen] = useState(false);
  const [cloneBusy, setCloneBusy] = useState(false);
  const [cloneError, setCloneError] = useState<string | null>(null);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  async function handleConfirmClone() {
    setCloneBusy(true);
    setCloneError(null);
    try {
      const res = await cloneServer(serverId);
      setCloneOpen(false);
      onServerCloned?.({ sourceName: serverName, newServerId: res.new_server_id });
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        onUnauthorized();
        setCloneOpen(false);
        return;
      }
      setCloneError(
        lifecycleErrorMessage(err, "Não foi possível clonar o servidor."),
      );
    } finally {
      setCloneBusy(false);
    }
  }

  async function handleConfirmDelete(removeFiles: boolean) {
    setDeleteBusy(true);
    setDeleteError(null);
    try {
      const res = await deleteServer(serverId, serverName, removeFiles);
      setDeleteOpen(false);
      onServerDeleted?.({
        serverId: res.server_id,
        serverName,
        removedFiles: res.removed_files,
      });
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        onUnauthorized();
        setDeleteOpen(false);
        return;
      }
      setDeleteError(
        lifecycleErrorMessage(err, "Não foi possível remover o servidor."),
      );
    } finally {
      setDeleteBusy(false);
    }
  }

  return (
    <div className="space-y-6" aria-label={`Configurações de ${serverName}`}>
      <section
        aria-label="Configuração do servidor no Crafty"
        className="rounded-2xl border border-white/[0.07] bg-[#10131a] p-4 sm:p-5"
      >
        <h2 className="flex items-center gap-2 text-sm font-semibold text-zinc-100">
          <Settings2 className="h-4 w-4 text-emerald-400" aria-hidden="true" />
          Configuração do servidor
        </h2>
        <p className="mt-1 text-xs text-zinc-400">
          Preencha só o que quer alterar; campos vazios ou “Não alterar” permanecem como estão no Crafty.
        </p>
        <form onSubmit={(e) => void handleConfigSubmit(e)} className="mt-4">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
            <div>
              <label htmlFor="cfg-name" className={labelCls}>Nome do servidor</label>
              <input id="cfg-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={128} placeholder={serverName} className={`${inputCls} mt-1.5`} />
            </div>
            <div>
              <label htmlFor="cfg-stop" className={labelCls}>Comando de parada</label>
              <input id="cfg-stop" value={stopCommand} onChange={(e) => setStopCommand(e.target.value)} maxLength={256} placeholder="stop" className={`${inputCls} mt-1.5 font-mono`} autoComplete="off" spellCheck={false} />
            </div>
            <div>
              <label htmlFor="cfg-port" className={labelCls}>Porta do servidor</label>
              <input id="cfg-port" inputMode="numeric" value={port} onChange={(e) => setPort(e.target.value)} placeholder="25565" className={`${inputCls} mt-1.5 tabular-nums`} />
            </div>
            <div>
              <label htmlFor="cfg-delay" className={labelCls}>Atraso da inicialização automática (s)</label>
              <input id="cfg-delay" inputMode="numeric" value={autoStartDelay} onChange={(e) => setAutoStartDelay(e.target.value)} placeholder="0–3600" className={`${inputCls} mt-1.5 tabular-nums`} />
            </div>
            <div>
              <label htmlFor="cfg-timeout" className={labelCls}>Tempo limite de desligamento (s)</label>
              <input id="cfg-timeout" inputMode="numeric" value={shutdownTimeout} onChange={(e) => setShutdownTimeout(e.target.value)} placeholder="1–600" className={`${inputCls} mt-1.5 tabular-nums`} />
            </div>
            {triSelect("cfg-autostart", "Iniciar com o Crafty", autoStart, setAutoStart)}
            {triSelect("cfg-crash", "Detectar falhas (crash)", crashDetection, setCrashDetection)}
            {triSelect("cfg-count", "Contar jogadores", countPlayers, setCountPlayers)}
            {triSelect("cfg-status", "Exibir status", showStatus, setShowStatus)}
          </div>
          <FeedbackBox feedback={cfgFeedback} />
          <div className="mt-4 flex justify-end">
            <button
              type="submit"
              disabled={cfgBusy}
              className="btn-press inline-flex h-11 items-center gap-2 rounded-xl bg-emerald-500 px-4 text-sm font-semibold text-zinc-950 hover:bg-emerald-400 disabled:cursor-not-allowed disabled:opacity-45"
            >
              {cfgBusy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <Save className="h-4 w-4" aria-hidden="true" />}
              <span>Salvar configuração</span>
            </button>
          </div>
        </form>
      </section>

      <section
        aria-label="Propriedades do Minecraft (server.properties)"
        className="rounded-2xl border border-white/[0.07] bg-[#10131a] p-4 sm:p-5"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-zinc-100">server.properties</h2>
          <button
            type="button"
            onClick={() => void loadProps()}
            disabled={propLoading || propBusy}
            className="btn-press inline-flex h-10 items-center gap-1.5 rounded-lg border border-white/10 bg-white/[0.04] px-3 text-xs font-medium text-zinc-200 hover:bg-white/[0.08] disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${propLoading ? "animate-spin" : ""}`} aria-hidden="true" />
            <span>Recarregar</span>
          </button>
        </div>

        {propConflict && (
          <div role="alert" className="mt-3 rounded-xl border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-100">
            <p>
              <strong>Conflito:</strong> o server.properties foi modificado por outro processo.
              Recarregue para ver a versão atual ou sobrescreva com as suas edições.
            </p>
            <div className="mt-2.5 flex flex-wrap gap-2">
              <button type="button" onClick={() => void loadProps()} className="btn-press inline-flex h-10 items-center rounded-lg border border-white/10 bg-white/[0.04] px-3 text-xs font-medium text-zinc-200 hover:bg-white/[0.08]">
                Recarregar do servidor
              </button>
              <button type="button" onClick={() => void handlePropsSave(true)} disabled={propBusy} className="btn-press inline-flex h-10 items-center rounded-lg bg-amber-400 px-3 text-xs font-semibold text-zinc-950 hover:bg-amber-300 disabled:opacity-50">
                Sobrescrever mesmo assim
              </button>
            </div>
          </div>
        )}

        {propLoading && !lines ? (
          <div className="mt-4 flex items-center gap-2 text-sm text-zinc-500">
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            <span>Carregando propriedades…</span>
          </div>
        ) : lines ? (
          <>
            <div className="mt-4">
              <label htmlFor="props-filter" className={labelCls}>Filtrar propriedades</label>
              <input id="props-filter" value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="ex.: max-players" className={`${inputCls} mt-1.5`} autoComplete="off" />
            </div>
            <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2">
              {visible.map((line) => {
                const key = line.key as string;
                const current = key in edits ? edits[key] : line.value;
                const changed = key in edits && edits[key] !== line.value;
                return (
                  <div key={key}>
                    <label htmlFor={`prop-${key}`} className="block font-mono text-xs text-zinc-400">
                      {key}
                      {changed && <span className="ml-2 text-amber-300">• alterado</span>}
                    </label>
                    <input
                      id={`prop-${key}`}
                      value={current}
                      onChange={(e) => setEdits({ ...edits, [key]: e.target.value })}
                      autoComplete="off"
                      spellCheck={false}
                      className={`${inputCls} mt-1.5 font-mono`}
                    />
                  </div>
                );
              })}
              {visible.length === 0 && (
                <p className="text-sm text-zinc-500">Nenhuma propriedade encontrada.</p>
              )}
            </div>
            <FeedbackBox feedback={propFeedback} />
            <div className="mt-4 flex flex-wrap items-center justify-end gap-3">
              <span className="text-xs text-zinc-500">
                {changedKeys.length > 0 ? `${changedKeys.length} alteração(ões) pendente(s)` : "Nenhuma alteração"}
              </span>
              <button
                type="button"
                onClick={() => void handlePropsSave(false)}
                disabled={propBusy || changedKeys.length === 0}
                className="btn-press inline-flex h-11 items-center gap-2 rounded-xl bg-emerald-500 px-4 text-sm font-semibold text-zinc-950 hover:bg-emerald-400 disabled:cursor-not-allowed disabled:opacity-45"
              >
                {propBusy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : <Save className="h-4 w-4" aria-hidden="true" />}
                <span>Salvar propriedades</span>
              </button>
            </div>
          </>
        ) : (
          propFeedback && (
            <div role="alert" className="mt-4 flex items-start gap-2 rounded-xl border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-200">
              <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-400" aria-hidden="true" />
              <span>{propFeedback.text}</span>
            </div>
          )
        )}
      </section>

      <section
        aria-label="Gerenciamento do servidor"
        className="space-y-3"
      >
        <h2 className="text-sm font-semibold text-zinc-100">
          Gerenciamento do servidor
        </h2>

        <div className="flex flex-col gap-3 rounded-2xl border border-white/[0.07] bg-[#10131a] p-5 sm:flex-row sm:items-center sm:justify-between">
          <div className="min-w-0">
            <h3 className="text-sm font-semibold text-zinc-100">
              Clonar servidor
            </h3>
            <p className="mt-1 text-xs text-zinc-400">
              Cria uma cópia independente deste servidor com seus arquivos.
            </p>
          </div>
          <button
            type="button"
            disabled={cloneBusy || deleteBusy}
            onClick={() => {
              setCloneError(null);
              setCloneOpen(true);
            }}
            className="btn-press inline-flex min-h-11 w-full shrink-0 items-center justify-center gap-2 rounded-xl border border-white/15 bg-white/[0.05] px-4 text-sm font-medium text-zinc-100 hover:bg-white/[0.1] disabled:opacity-45 sm:w-auto focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/80 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090b0f]"
          >
            {cloneBusy ? (
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            ) : (
              <Copy className="h-4 w-4" aria-hidden="true" />
            )}
            <span>{cloneBusy ? "Clonando…" : "Clonar servidor"}</span>
          </button>
        </div>

        <div className="flex flex-col gap-3 rounded-2xl border border-rose-500/30 bg-rose-500/[0.04] p-5 sm:flex-row sm:items-center sm:justify-between">
          <div className="min-w-0">
            <h3 className="text-sm font-semibold text-rose-200">
              Remover servidor
            </h3>
            <p className="mt-1 text-xs text-zinc-400">
              Remove permanentemente este servidor do Crafty Controller.
            </p>
          </div>
          <button
            type="button"
            disabled={cloneBusy || deleteBusy}
            onClick={() => {
              setDeleteError(null);
              setDeleteOpen(true);
            }}
            className="btn-press inline-flex min-h-11 w-full shrink-0 items-center justify-center gap-2 rounded-xl border border-rose-500/35 bg-rose-500/10 px-4 text-sm font-medium text-rose-200 hover:bg-rose-500/20 disabled:opacity-45 sm:w-auto focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/80 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090b0f]"
          >
            <Trash2 className="h-4 w-4" aria-hidden="true" />
            <span>Remover servidor</span>
          </button>
        </div>
      </section>

      <CloneServerModal
        open={cloneOpen}
        serverId={serverId}
        serverName={serverName}
        port={serverPort}
        isRunning={isRunning}
        busy={cloneBusy}
        error={cloneError}
        onCancel={() => {
          if (!cloneBusy) {
            setCloneOpen(false);
            setCloneError(null);
          }
        }}
        onConfirm={handleConfirmClone}
      />

      <DeleteServerModal
        open={deleteOpen}
        serverId={serverId}
        serverName={serverName}
        isRunning={isRunning}
        playersOnline={playersOnline}
        busy={deleteBusy}
        error={deleteError}
        onCancel={() => {
          if (!deleteBusy) {
            setDeleteOpen(false);
            setDeleteError(null);
          }
        }}
        onConfirm={handleConfirmDelete}
      />
    </div>
  );
}
