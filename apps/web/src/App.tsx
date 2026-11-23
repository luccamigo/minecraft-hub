import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, Loader2, Menu, RefreshCw, Server } from "lucide-react";
import {
  ApiError,
  getHealth,
  getMe,
  getServer,
  isAbortError,
  listServers,
  logout,
  sendServerAction,
} from "./api/client";
import type {
  HealthStatus,
  ServerAction,
  ServerDetail,
  ServerSummary,
  UserSession,
} from "./api/types";
import { HealthBadge } from "./components/HealthBadge";
import { LoginView } from "./components/LoginView";
import { ServerPanel } from "./components/ServerPanel";
import { Sidebar } from "./components/Sidebar";

const ACTION_LABELS: Record<ServerAction, string> = {
  start_server: "Comando de inicialização enviado.",
  stop_server: "Comando de parada enviado.",
  restart_server: "Comando de reinicialização enviado.",
};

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

  const [actionBusy, setActionBusy] = useState<ServerAction | null>(null);
  const [feedback, setFeedback] = useState<{
    kind: "success" | "error";
    text: string;
  } | null>(null);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);

  const detailAbortRef = useRef<AbortController | null>(null);
  const detailReqSeqRef = useRef(0);

  const cancelPendingDetail = useCallback(() => {
    detailReqSeqRef.current += 1;
    if (detailAbortRef.current) {
      detailAbortRef.current.abort();
      detailAbortRef.current = null;
    }
  }, []);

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
        cancelPendingDetail();
        setUser(null);
        setSessionState("unauthenticated");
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
  }, [cancelPendingDetail]);

  const loadServerDetail = useCallback(async (serverId: string) => {
    if (detailAbortRef.current) {
      detailAbortRef.current.abort();
    }
    const controller = new AbortController();
    detailAbortRef.current = controller;
    const seq = ++detailReqSeqRef.current;

    setDetailLoading(true);
    setDetailError(null);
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
        setUser(null);
        setSessionState("unauthenticated");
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
        if (detailAbortRef.current === controller) {
          detailAbortRef.current = null;
        }
        setDetailLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    return () => {
      cancelPendingDetail();
    };
  }, [cancelPendingDetail]);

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
      cancelPendingDetail();
      setServerDetail(null);
      setDetailError(null);
      return;
    }
    setFeedback(null);
    setServerDetail(null);
    void loadServerDetail(selectedServerId);
  }, [sessionState, selectedServerId, loadServerDetail, cancelPendingDetail]);

  async function handleLoginSuccess(session: UserSession) {
    setUser(session);
    setServersLoading(true);
    setSessionState("authenticated");
    void loadHealth();
  }

  async function handleLogout() {
    setLoggingOut(true);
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
      setFeedback(null);
      setSessionState("unauthenticated");
    }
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
      await Promise.all([loadServerDetail(selectedServerId), loadServers()]);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        cancelPendingDetail();
        setUser(null);
        setSessionState("unauthenticated");
        return;
      }
      setFeedback({
        kind: "error",
        text:
          err instanceof Error
            ? err.message
            : "Falha ao executar ação no servidor.",
      });
    } finally {
      setActionBusy(null);
    }
  }

  if (sessionState === "checking") {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#090b0f] text-zinc-400">
        <div className="flex items-center gap-2.5 text-sm">
          <Loader2 className="h-4 w-4 animate-spin text-emerald-400" aria-hidden="true" />
          <span>Verificando sessão...</span>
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
    Boolean(healthError) || (health !== null && !health.craftyConnected);

  return (
    <div className="flex min-h-screen bg-[#090b0f] text-zinc-100">
      <Sidebar
        user={user}
        servers={servers}
        selectedServerId={selectedServerId}
        loading={serversLoading}
        error={serversError}
        mobileOpen={mobileMenuOpen}
        loggingOut={loggingOut}
        onSelectServer={setSelectedServerId}
        onRefresh={() => void handleRefreshAll()}
        onLogout={() => void handleLogout()}
        onCloseMobile={() => setMobileMenuOpen(false)}
      />

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-16 shrink-0 items-center justify-between gap-3 border-b border-white/[0.07] bg-[#090b0f]/90 px-4 backdrop-blur-md sm:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              aria-label="Abrir lista de servidores"
              className="btn-press inline-flex h-11 w-11 items-center justify-center rounded-xl border border-white/10 bg-white/[0.03] text-zinc-300 hover:bg-white/[0.07] lg:hidden"
            >
              <Menu className="h-5 w-5" aria-hidden="true" />
            </button>
            <div className="min-w-0">
              <div className="text-[11px] font-medium uppercase tracking-wider text-zinc-500">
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
                  Nenhum servidor registrado no Crafty
                </h2>
                <p className="mx-auto mt-1.5 max-w-md text-sm text-zinc-400">
                  A instância conectada não retornou servidores Minecraft. Crie
                  ou importe um servidor no Crafty de testes e atualize a lista.
                </p>
                <button
                  type="button"
                  onClick={() => void handleRefreshAll()}
                  className="btn-press mt-5 inline-flex h-11 items-center gap-2 rounded-xl border border-white/10 bg-white/[0.04] px-4 text-sm font-medium text-zinc-200 hover:bg-white/[0.08]"
                >
                  <RefreshCw className="h-4 w-4" aria-hidden="true" />
                  <span>Atualizar lista</span>
                </button>
              </section>
            ) : (
              <ServerPanel
                selectedSummary={selectedSummary}
                detail={serverDetail}
                loading={detailLoading}
                error={detailError}
                actionBusy={actionBusy}
                feedback={feedback}
                onRefresh={() => {
                  if (selectedServerId) {
                    void loadServerDetail(selectedServerId);
                    void loadHealth();
                  }
                }}
                onExecuteAction={handleExecuteAction}
              />
            )}
          </div>
        </main>
      </div>
    </div>
  );
}

export default App;