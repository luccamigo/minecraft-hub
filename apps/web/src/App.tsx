import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, Loader2, Menu, Plus, RefreshCw, Server, X } from "lucide-react";
import {
  ApiError,
  getHealth,
  getMe,
  getServer,
  getServerHistory,
  getServerLogs,
  getServerStats,
  isAbortError,
  listServers,
  logout,
  parseConsoleWsMessage,
  resolveWsUrl,
  sendServerAction,
  sendServerStdin,
} from "./api/client";
import type {
  ConsoleWsStatus,
  HealthStatus,
  HistoryPoint,
  ServerAction,
  ServerDetail,
  ServerSummary,
  UserSession,
} from "./api/types";
import { HealthBadge } from "./components/HealthBadge";
import { LoginView } from "./components/LoginView";
import { ServerPanel } from "./components/ServerPanel";
import { Sidebar } from "./components/Sidebar";
import { CreateServerModal } from "./components/CreateServerModal";

const ACTION_LABELS: Record<ServerAction, string> = {
  start_server: "Comando de inicialização enviado.",
  stop_server: "Comando de parada enviado.",
  restart_server: "Comando de reinicialização enviado.",
};

const MAX_LOG_LINES = 1000;

const WS_MAX_RECONNECT_ATTEMPTS = 5;

export function App() {
  const [sessionState, setSessionState] = useState<
    "checking" | "authenticated" | "unauthenticated"
  >("checking");
  const [user, setUser] = useState<UserSession | null>(null);

  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [healthLoading, setHealthLoading] = useState(true);
  const [healthError, setHealthError] = useState<string | null>(null);

  const [servers, setServers] = useState<ServerSummary[]>([]);
  const [serversLoading, setServersLoading] = useState(true);
  const [serversError, setServersError] = useState<string | null>(null);

  const [selectedServerId, setSelectedServerId] = useState<string | null>(null);
  const [serverDetail, setServerDetail] = useState<ServerDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);

  const [history, setHistory] = useState<HistoryPoint[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState<string | null>(null);

  const [logs, setLogs] = useState<string[]>([]);
  const [logsLoading, setLogsLoading] = useState(false);
  const [logsError, setLogsError] = useState<string | null>(null);

  const [wsStatus, setWsStatus] = useState<ConsoleWsStatus>("disconnected");
  const [wsError, setWsError] = useState<string | null>(null);

  const [commandBusy, setCommandBusy] = useState(false);
  const [commandFeedback, setCommandFeedback] = useState<{
    kind: "success" | "error";
    text: string;
  } | null>(null);

  const [actionBusy, setActionBusy] = useState<ServerAction | null>(null);
  const [feedback, setFeedback] = useState<{
    kind: "success" | "error";
    text: string;
  } | null>(null);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [createModalOpen, setCreateModalOpen] = useState(false);
  const [lifecycleNotice, setLifecycleNotice] = useState<{
    text: string;
    actionLabel?: string;
    targetServerId?: string;
  } | null>(null);
  const [loggingOut, setLoggingOut] = useState(false);

  const detailAbortRef = useRef<AbortController | null>(null);
  const detailReqSeqRef = useRef(0);
  const wsRef = useRef<WebSocket | null>(null);
  const wsReconnectTimerRef = useRef<number | null>(null);
  const wsPingTimerRef = useRef<number | null>(null);
  const selectedIdRef = useRef<string | null>(null);
  selectedIdRef.current = selectedServerId;

  const closeConsoleWs = useCallback(() => {
    if (wsReconnectTimerRef.current !== null) {
      window.clearTimeout(wsReconnectTimerRef.current);
      wsReconnectTimerRef.current = null;
    }
    if (wsPingTimerRef.current !== null) {
      window.clearInterval(wsPingTimerRef.current);
      wsPingTimerRef.current = null;
    }
    if (wsRef.current) {
      const sock = wsRef.current;
      wsRef.current = null;
      try {
        sock.close(1000, "closed");
      } catch {
        // ignore close errors
      }
    }
    setWsStatus("disconnected");
  }, []);

  const cancelPendingDetail = useCallback(() => {
    detailReqSeqRef.current += 1;
    if (detailAbortRef.current) {
      detailAbortRef.current.abort();
      detailAbortRef.current = null;
    }
  }, []);

  const handleUnauthorized = useCallback(() => {
    closeConsoleWs();
    cancelPendingDetail();
    setUser(null);
    setSessionState("unauthenticated");
  }, [closeConsoleWs, cancelPendingDetail]);

  const loadHealth = useCallback(async () => {
    setHealthLoading(true);
    try {
      const status = await getHealth();
      setHealth(status);
      setHealthError(null);
    } catch (err) {
      setHealth(null);
      setHealthError(
        err instanceof Error ? err.message : "Erro ao verificar saúde da API.",
      );
    } finally {
      setHealthLoading(false);
    }
  }, []);

  const loadServers = useCallback(async () => {
    setServersLoading(true);
    setServersError(null);
    try {
      const list = await listServers();
      setServers(list);
      setSelectedServerId((current) => {
        if (current && list.some((item) => item.server_id === current)) {
          return current;
        }
        return list[0]?.server_id ?? null;
      });
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        handleUnauthorized();
        return;
      }
      setServers([]);
      setSelectedServerId(null);
      setServerDetail(null);
      setServersError(
        err instanceof Error
          ? err.message
          : "Não foi possível carregar os servidores.",
      );
    } finally {
      setServersLoading(false);
    }
  }, [handleUnauthorized]);

  const loadServerDetail = useCallback(
    async (serverId: string) => {
      if (detailAbortRef.current) {
        detailAbortRef.current.abort();
      }
      const controller = new AbortController();
      detailAbortRef.current = controller;
      const seq = ++detailReqSeqRef.current;

      setDetailLoading(true);
      setDetailError(null);
      setHistoryLoading(true);
      setHistoryError(null);
      setLogsLoading(true);
      setLogsError(null);

      try {
        const detail = await getServer(serverId, controller.signal);
        if (controller.signal.aborted || seq !== detailReqSeqRef.current) {
          return;
        }
        setServerDetail(detail);
      } catch (err) {
        if (
          isAbortError(err) ||
          controller.signal.aborted ||
          seq !== detailReqSeqRef.current
        ) {
          return;
        }
        if (err instanceof ApiError && err.status === 401) {
          handleUnauthorized();
          return;
        }
        setServerDetail(null);
        setDetailError(
          err instanceof Error
            ? err.message
            : "Não foi possível carregar os detalhes do servidor.",
        );
      } finally {
        if (seq === detailReqSeqRef.current) {
          setDetailLoading(false);
        }
      }

      // Carrega histórico e logs em paralelo sem bloquear o detalhe principal
      const [histRes, logsRes] = await Promise.allSettled([
        getServerHistory(serverId, 120, controller.signal),
        getServerLogs(serverId, controller.signal),
      ]);

      if (controller.signal.aborted || seq !== detailReqSeqRef.current) {
        return;
      }

      if (histRes.status === "fulfilled") {
        setHistory(histRes.value);
        setHistoryError(null);
      } else if (!isAbortError(histRes.reason)) {
        if (histRes.reason instanceof ApiError && histRes.reason.status === 401) {
          handleUnauthorized();
          return;
        }
        setHistory([]);
        setHistoryError(
          histRes.reason instanceof Error
            ? histRes.reason.message
            : "Não foi possível carregar o histórico.",
        );
      }
      setHistoryLoading(false);

      if (logsRes.status === "fulfilled") {
        setLogs(logsRes.value.slice(-MAX_LOG_LINES));
        setLogsError(null);
      } else if (!isAbortError(logsRes.reason)) {
        if (logsRes.reason instanceof ApiError && logsRes.reason.status === 401) {
          handleUnauthorized();
          return;
        }
        setLogs([]);
        setLogsError(
          logsRes.reason instanceof Error
            ? logsRes.reason.message
            : "Não foi possível carregar os logs recentes.",
        );
      }
      setLogsLoading(false);

      if (detailAbortRef.current === controller) {
        detailAbortRef.current = null;
      }
    },
    [handleUnauthorized],
  );

  const reloadLogs = useCallback(async () => {
    const id = selectedIdRef.current;
    if (!id) return;
    setLogsLoading(true);
    setLogsError(null);
    try {
      const fresh = await getServerLogs(id);
      if (selectedIdRef.current !== id) return;
      setLogs(fresh.slice(-MAX_LOG_LINES));
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        handleUnauthorized();
        return;
      }
      setLogsError(
        err instanceof Error ? err.message : "Erro ao recarregar logs.",
      );
    } finally {
      if (selectedIdRef.current === id) {
        setLogsLoading(false);
      }
    }
  }, [handleUnauthorized]);

  const refreshLiveStats = useCallback(
    async (serverId: string) => {
      try {
        const stats = await getServerStats(serverId);
        if (selectedIdRef.current !== serverId) return;
        setServerDetail((prev) =>
          prev && prev.server_id === serverId
            ? { ...prev, running: stats.running, status: stats.status, metrics: stats }
            : prev,
        );
        setServers((prev) =>
          prev.map((s) =>
            s.server_id === serverId
              ? { ...s, running: stats.running, status: stats.status }
              : s,
          ),
        );
      } catch {
        // Atualização oportunista; erros são tratados no carregamento principal.
      }
    },
    [],
  );

  useEffect(() => {
    return () => {
      closeConsoleWs();
      cancelPendingDetail();
    };
  }, [closeConsoleWs, cancelPendingDetail]);

  useEffect(() => {
    let active = true;
    async function bootstrap() {
      void loadHealth();
      try {
        const me = await getMe();
        if (!active) return;
        setUser(me);
        setServersLoading(true);
        setSessionState("authenticated");
      } catch {
        if (!active) return;
        setUser(null);
        setSessionState("unauthenticated");
      }
    }
    void bootstrap();
    return () => {
      active = false;
    };
  }, [loadHealth]);

  useEffect(() => {
    if (sessionState !== "authenticated") return;
    void loadServers();
  }, [sessionState, loadServers]);

  useEffect(() => {
    if (sessionState !== "authenticated" || !selectedServerId) {
      closeConsoleWs();
      cancelPendingDetail();
      setServerDetail(null);
      setDetailError(null);
      setHistory([]);
      setLogs([]);
      setWsError(null);
      setCommandFeedback(null);
      return;
    }

    setFeedback(null);
    setCommandFeedback(null);
    setServerDetail(null);
    setHistory([]);
    setLogs([]);
    setWsError(null);
    void loadServerDetail(selectedServerId);

    // WebSocket ao vivo por servidor selecionado (fecha o anterior ao trocar)
    let cancelled = false;
    let attempt = 0;

    function connect() {
      if (cancelled || typeof WebSocket === "undefined") return;
      closeConsoleWs();
      setWsStatus(attempt > 0 ? "reconnecting" : "connecting");

      let ws: WebSocket;
      try {
        ws = new WebSocket(
          resolveWsUrl(
            `/api/ws/servers/${encodeURIComponent(selectedServerId as string)}/console`,
          ),
        );
      } catch {
        setWsStatus("error");
        setWsError("Não foi possível abrir o WebSocket do console.");
        return;
      }

      wsRef.current = ws;

      ws.onopen = () => {
        if (cancelled || wsRef.current !== ws) {
          ws.close(1000, "stale");
          return;
        }
        attempt = 0;
        setWsStatus("connected");
        setWsError(null);
        wsPingTimerRef.current = window.setInterval(() => {
          if (ws.readyState === WebSocket.OPEN) {
            try {
              ws.send(JSON.stringify({ type: "ping" }));
            } catch {
              // ignore ping errors
            }
          }
        }, 25000);
      };

      ws.onmessage = (event) => {
        if (cancelled || wsRef.current !== ws) return;
        if (typeof event.data !== "string") return;
        const msg = parseConsoleWsMessage(event.data);
        if (!msg) return;

        if (msg.type === "connected") {
          setWsStatus("connected");
          setWsError(null);
          return;
        }
        if (msg.type === "log") {
          if (msg.server_id && msg.server_id !== selectedServerId) return;
          setLogs((prev) => {
            const next = [...prev, msg.line];
            return next.length > MAX_LOG_LINES
              ? next.slice(-MAX_LOG_LINES)
              : next;
          });
          return;
        }
        if (msg.type === "stats") {
          if (msg.server_id && msg.server_id !== selectedServerId) return;
          const st = msg.stats;
          setServerDetail((prev) =>
            prev && prev.server_id === selectedServerId
              ? { ...prev, running: st.running, status: st.status, metrics: st }
              : prev,
          );
          setServers((prev) =>
            prev.map((s) =>
              s.server_id === selectedServerId
                ? { ...s, running: st.running, status: st.status }
                : s,
            ),
          );
          setHistory((prev) => {
            const point: HistoryPoint = {
              timestamp: new Date().toISOString(),
              running: st.running,
              cpu: st.cpu,
              memoryUsage: st.memoryUsage,
              memoryMb: st.memoryMb,
              memoryPercent: st.memoryPercent,
              playersOnline: st.playersOnline,
              playersMax: st.playersMax,
              players: st.players,
            };
            const next = [...prev, point];
            return next.length > 120 ? next.slice(-120) : next;
          });
          return;
        }
        if (msg.type === "event") {
          if (msg.server_id && msg.server_id !== selectedServerId) return;
          if (
            msg.event === "update_button_status" ||
            msg.event === "send_start_reload"
          ) {
            void refreshLiveStats(selectedServerId as string);
            void loadServers();
          }
          return;
        }
        if (msg.type === "error") {
          setWsStatus("error");
          setWsError(
            msg.detail ??
              "Stream ao vivo indisponível no Crafty Controller.",
          );
        }
      };

      ws.onerror = () => {
        if (cancelled || wsRef.current !== ws) return;
        setWsStatus("error");
      };

      ws.onclose = (ev) => {
        if (wsPingTimerRef.current !== null) {
          window.clearInterval(wsPingTimerRef.current);
          wsPingTimerRef.current = null;
        }
        if (cancelled || wsRef.current !== ws) return;
        wsRef.current = null;
        if (ev.code === 4001) {
          handleUnauthorized();
          return;
        }
        if (ev.code === 1000) {
          setWsStatus("disconnected");
          return;
        }
        if (ev.code === 1008) {
          // Violação de política (sem sessão ou origem inválida): reconectar não adianta.
          setWsStatus("error");
          setWsError(
            "O servidor recusou a conexão ao vivo (sessão ausente ou origem inválida). Recarregue a página ou entre novamente.",
          );
          return;
        }
        attempt += 1;
        if (attempt > WS_MAX_RECONNECT_ATTEMPTS) {
          setWsStatus("error");
          setWsError(
            "Não foi possível reconectar ao console ao vivo após várias tentativas. Use “Recarregar logs” ou atualize a página.",
          );
          return;
        }
        setWsStatus("reconnecting");
        const delay = Math.min(10000, 1500 * attempt);
        wsReconnectTimerRef.current = window.setTimeout(() => {
          connect();
        }, delay);
      };
    }

    connect();

    return () => {
      cancelled = true;
      closeConsoleWs();
    };
  }, [
    sessionState,
    selectedServerId,
    loadServerDetail,
    cancelPendingDetail,
    closeConsoleWs,
    handleUnauthorized,
    refreshLiveStats,
    loadServers,
  ]);

  async function handleLoginSuccess(session: UserSession) {
    setUser(session);
    setServersLoading(true);
    setSessionState("authenticated");
    void loadHealth();
  }

  async function handleLogout() {
    setLoggingOut(true);
    closeConsoleWs();
    cancelPendingDetail();
    try {
      await logout();
    } catch {
      // Even if logout fails on network, clear local authenticated view.
    } finally {
      setLoggingOut(false);
      setUser(null);
      setServers([]);
      setSelectedServerId(null);
      setServerDetail(null);
      setHistory([]);
      setLogs([]);
      setFeedback(null);
      setCommandFeedback(null);
      setSessionState("unauthenticated");
    }
  }

  async function handleServerCreated(result: { serverId: string; name: string }) {
    const cameFromEmpty = servers.length === 0 || !selectedServerId;
    await loadServers();
    if (cameFromEmpty) {
      setSelectedServerId(result.serverId);
      setLifecycleNotice({ text: `Servidor ${result.name} criado.` });
    } else {
      setLifecycleNotice({
        text: `Servidor ${result.name} criado.`,
        actionLabel: "Abrir servidor",
        targetServerId: result.serverId,
      });
    }
  }

  async function handleServerCloned(result: {
    sourceName: string;
    newServerId: string;
  }) {
    await loadServers();
    setLifecycleNotice({
      text: `Clone de ${result.sourceName} criado.`,
      actionLabel: "Abrir clone",
      targetServerId: result.newServerId,
    });
  }

  async function handleServerDeleted(result: {
    serverId: string;
    serverName: string;
    removedFiles: boolean;
  }) {
    closeConsoleWs();
    cancelPendingDetail();
    setServerDetail(null);
    setHistory([]);
    setLogs([]);
    const list = await listServers().catch(() =>
      servers.filter((srv) => srv.server_id !== result.serverId),
    );
    setServers(list);
    if (list.length > 0) {
      const next = list.find((srv) => srv.server_id !== result.serverId) ?? list[0];
      setSelectedServerId(next.server_id);
    } else {
      setSelectedServerId(null);
    }
    setLifecycleNotice({
      text: `Servidor ${result.serverName} removido.`,
    });
  }

  async function handleRefreshAll() {
    await Promise.all([
      loadHealth(),
      loadServers(),
      selectedServerId ? loadServerDetail(selectedServerId) : Promise.resolve(),
    ]);
  }

  async function handleExecuteAction(action: ServerAction) {
    if (!selectedServerId) return;
    setActionBusy(action);
    setFeedback(null);
    try {
      const result = await sendServerAction(selectedServerId, action);
      setFeedback({
        kind: "success",
        text: result.message ?? ACTION_LABELS[action],
      });
      await Promise.all([loadServers(), loadServerDetail(selectedServerId)]);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        handleUnauthorized();
        return;
      }
      setFeedback({
        kind: "error",
        text:
          err instanceof Error
            ? err.message
            : "Não foi possível enviar a ação ao servidor.",
      });
    } finally {
      setActionBusy(null);
    }
  }

  async function handleSendCommand(command: string): Promise<boolean> {
    if (!selectedServerId) return false;
    setCommandBusy(true);
    setCommandFeedback(null);
    try {
      await sendServerStdin(selectedServerId, command);
      setCommandFeedback({
        kind: "success",
        text: `Comando enviado: ${command}`,
      });
      return true;
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        handleUnauthorized();
        return false;
      }
      if (err instanceof ApiError && err.status === 409) {
        setCommandFeedback({
          kind: "error",
          text: err.message || "O servidor está parado e não aceita comandos.",
        });
        return false;
      }
      setCommandFeedback({
        kind: "error",
        text:
          err instanceof Error
            ? err.message
            : "Não foi possível enviar o comando ao servidor.",
      });
      return false;
    } finally {
      setCommandBusy(false);
    }
  }

  if (sessionState === "checking") {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#090b0f] text-zinc-400">
        <div className="flex items-center gap-2.5 text-sm">
          <Loader2 className="h-4 w-4 animate-spin text-emerald-400" aria-hidden="true" />
          <span>Verificando sessão…</span>
        </div>
      </div>
    );
  }

  if (sessionState === "unauthenticated" || !user) {
    return (
      <LoginView
        health={health}
        healthLoading={healthLoading}
        healthError={healthError}
        onSuccess={handleLoginSuccess}
      />
    );
  }

  const selectedSummary =
    servers.find((item) => item.server_id === selectedServerId) ?? null;
  const craftyDown =
    !healthLoading && (Boolean(healthError) || health?.craftyConnected === false);

  return (
    <div className="flex min-h-screen bg-[#090b0f] text-zinc-100">
      <Sidebar
        servers={servers}
        selectedServerId={selectedServerId}
        loading={serversLoading}
        error={serversError}
        user={user}
        mobileOpen={mobileMenuOpen}
        loggingOut={loggingOut}
        onSelectServer={setSelectedServerId}
        onCloseMobile={() => setMobileMenuOpen(false)}
        onCreateServer={() => setCreateModalOpen(true)}
        onRefresh={() => void handleRefreshAll()}
        onLogout={() => void handleLogout()}
      />

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-16 items-center justify-between gap-3 border-b border-white/[0.07] bg-[#090b0f]/90 px-4 backdrop-blur-md sm:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              aria-label="Abrir menu de servidores"
              className="btn-press inline-flex h-11 w-11 items-center justify-center rounded-xl border border-white/10 bg-white/[0.04] text-zinc-200 hover:bg-white/[0.08] lg:hidden focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/80 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090b0f]"
            >
              <Menu className="h-5 w-5" aria-hidden="true" />
            </button>
            <div className="min-w-0">
              <div className="text-xs font-medium text-zinc-400">
                Servidor ativo
              </div>
              <div className="truncate text-sm font-semibold text-zinc-100">
                {selectedSummary ? selectedSummary.server_name : "Nenhum"}
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            <HealthBadge
              health={health}
              loading={healthLoading}
              error={healthError}
            />
          </div>
        </header>

        <main className="flex-1 p-4 sm:p-6">
          <div className="mx-auto max-w-6xl space-y-6">
            {lifecycleNotice && (
              <div
                role="status"
                aria-live="polite"
                className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-3 text-sm text-emerald-100"
              >
                <div className="flex items-center gap-2">
                  <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" aria-hidden="true" />
                  <span>{lifecycleNotice.text}</span>
                </div>
                <div className="flex items-center gap-2">
                  {lifecycleNotice.actionLabel && lifecycleNotice.targetServerId && (
                    <button
                      type="button"
                      onClick={() => {
                        setSelectedServerId(lifecycleNotice.targetServerId!);
                        setLifecycleNotice(null);
                      }}
                      className="btn-press inline-flex min-h-10 items-center rounded-xl bg-emerald-500 px-3.5 text-xs font-semibold text-zinc-950 hover:bg-emerald-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/80 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090b0f]"
                    >
                      {lifecycleNotice.actionLabel}
                    </button>
                  )}
                  <button
                    type="button"
                    aria-label="Dispensar aviso"
                    onClick={() => setLifecycleNotice(null)}
                    className="btn-press inline-flex min-h-10 min-w-10 items-center justify-center rounded-xl border border-emerald-400/25 text-emerald-200 hover:bg-emerald-500/15 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/80 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090b0f]"
                  >
                    <X className="h-4 w-4" aria-hidden="true" />
                  </button>
                </div>
              </div>
            )}
            {craftyDown && (
              <div
                role="alert"
                className="flex flex-col gap-3 rounded-2xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-200 sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="flex items-start gap-2.5">
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" aria-hidden="true" />
                  <div>
                    <div className="font-semibold text-rose-100">
                      Crafty Controller desconectado
                    </div>
                    <p className="mt-0.5 text-xs text-rose-200/85">
                      {healthError ??
                        health?.detail ??
                        "O backend não conseguiu alcançar a instância do Crafty."}
                    </p>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => void handleRefreshAll()}
                  className="btn-press inline-flex h-10 shrink-0 items-center justify-center gap-1.5 rounded-xl border border-rose-400/30 bg-rose-500/15 px-3.5 text-xs font-semibold text-rose-100 hover:bg-rose-500/25"
                >
                  <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Tentar novamente</span>
                </button>
              </div>
            )}

            {serversError && servers.length === 0 ? (
              <section
                role="alert"
                className="rounded-2xl border border-rose-500/30 bg-[#10131a] p-8 text-center"
              >
                <AlertTriangle className="mx-auto h-9 w-9 text-rose-400" aria-hidden="true" />
                <h2 className="mt-3 text-base font-semibold text-zinc-100">
                  Não foi possível carregar os servidores
                </h2>
                <p className="mx-auto mt-1.5 max-w-md text-sm text-zinc-400">
                  {serversError}
                </p>
                <button
                  type="button"
                  onClick={() => void handleRefreshAll()}
                  className="btn-press mt-5 inline-flex h-11 items-center gap-2 rounded-xl bg-white/10 px-4 text-sm font-medium text-zinc-100 hover:bg-white/15"
                >
                  <RefreshCw className="h-4 w-4" aria-hidden="true" />
                  <span>Tentar novamente</span>
                </button>
              </section>
            ) : !serversLoading && servers.length === 0 ? (
              <section className="rounded-2xl border border-dashed border-white/10 bg-[#10131a] p-10 text-center">
                <Server className="mx-auto h-9 w-9 text-zinc-600" aria-hidden="true" />
                <h2 className="mt-3 text-base font-semibold text-zinc-100">
                  Nenhum servidor cadastrado
                </h2>
                <p className="mx-auto mt-1.5 max-w-md text-sm text-zinc-400">
                  Crie um novo servidor ou atualize a lista para sincronizar com
                  o Crafty Controller.
                </p>
                <div className="mt-5 flex flex-wrap items-center justify-center gap-2.5">
                  <button
                    type="button"
                    onClick={() => setCreateModalOpen(true)}
                    className="btn-press inline-flex min-h-11 items-center gap-2 rounded-xl bg-emerald-500 px-4 text-sm font-semibold text-zinc-950 hover:bg-emerald-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/80 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090b0f]"
                  >
                    <Plus className="h-4 w-4" aria-hidden="true" />
                    <span>Criar servidor</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleRefreshAll()}
                    className="btn-press inline-flex min-h-11 items-center gap-2 rounded-xl border border-white/10 bg-white/[0.04] px-4 text-sm font-medium text-zinc-200 hover:bg-white/[0.08] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/80 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090b0f]"
                  >
                    <RefreshCw className="h-4 w-4" aria-hidden="true" />
                    <span>Atualizar lista</span>
                  </button>
                </div>
              </section>
            ) : (
              <ServerPanel
                selectedSummary={selectedSummary}
                detail={serverDetail}
                loading={detailLoading}
                error={detailError}
                actionBusy={actionBusy}
                feedback={feedback}
                history={history}
                historyLoading={historyLoading}
                historyError={historyError}
                logs={logs}
                logsLoading={logsLoading}
                logsError={logsError}
                wsStatus={wsStatus}
                wsError={wsError}
                commandBusy={commandBusy}
                commandFeedback={commandFeedback}
                onRefresh={() => {
                  if (selectedServerId) {
                    void loadServerDetail(selectedServerId);
                    void loadHealth();
                  }
                }}
                onExecuteAction={handleExecuteAction}
                onReloadLogs={() => void reloadLogs()}
                onClearLogs={() => setLogs([])}
                onSendCommand={handleSendCommand}
                onServerCloned={(res) => void handleServerCloned(res)}
                onServerDeleted={(res) => void handleServerDeleted(res)}
                onUnauthorized={handleUnauthorized}
              />
            )}
          </div>
        </main>
      </div>
      <CreateServerModal
        open={createModalOpen}
        onClose={() => setCreateModalOpen(false)}
        onCreated={(res) => void handleServerCreated(res)}
        onUnauthorized={handleUnauthorized}
      />
    </div>
  );
}

export default App;
