import { useEffect, useRef } from "react";
import {
  AlertCircle,
  Boxes,
  Loader2,
  LogOut,
  Plus,
  RefreshCw,
  Server,
  X,
} from "lucide-react";
import type { ServerSummary, UserSession } from "../api/types";

interface SidebarProps {
  user: UserSession;
  servers: ServerSummary[];
  selectedServerId: string | null;
  loading: boolean;
  error: string | null;
  mobileOpen: boolean;
  loggingOut: boolean;
  onSelectServer: (serverId: string) => void;
  onRefresh: () => void;
  onLogout: () => void;
  onCloseMobile: () => void;
  onCreateServer: () => void;
}

function serverStatusDot(server: ServerSummary): { color: string; label: string } {
  if (server.running === true || server.status?.toLowerCase() === "running") {
    return { color: "bg-emerald-400", label: "Online" };
  }
  if (server.running === false || server.status?.toLowerCase() === "stopped") {
    return { color: "bg-zinc-500", label: "Parado" };
  }
  return { color: "bg-amber-400", label: server.status ?? "Indefinido" };
}

export function Sidebar({
  user,
  servers,
  selectedServerId,
  loading,
  error,
  mobileOpen,
  loggingOut,
  onSelectServer,
  onRefresh,
  onLogout,
  onCloseMobile,
  onCreateServer,
}: SidebarProps) {
  const previousFocusRef = useRef<HTMLElement | null>(null);
  const drawerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!mobileOpen) {
      if (previousFocusRef.current?.isConnected) {
        previousFocusRef.current.focus();
        previousFocusRef.current = null;
      }
      return;
    }
    previousFocusRef.current = document.activeElement as HTMLElement | null;
    const firstFocusable = drawerRef.current?.querySelector<HTMLElement>("button, a, input, [tabindex]:not([tabindex='-1'])");
    firstFocusable?.focus();

    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        e.preventDefault();
        onCloseMobile();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [mobileOpen, onCloseMobile]);

  const content = (
    <div className="flex h-full flex-col bg-[#0d1017] text-zinc-100">
      <div className="flex h-16 shrink-0 items-center justify-between border-b border-white/[0.07] px-4">
        <div className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-emerald-500/25 bg-emerald-500/10 text-emerald-400">
            <Boxes className="h-5 w-5" aria-hidden="true" />
          </div>
          <div className="leading-tight">
            <div className="text-sm font-semibold tracking-tight text-zinc-100">
              Minecraft Hub
            </div>
            <div className="text-[11px] text-zinc-400">Painel de servidores</div>
          </div>
        </div>
        <button
          type="button"
          onClick={onCloseMobile}
          aria-label="Fechar menu de servidores"
          className="btn-press inline-flex h-11 w-11 items-center justify-center rounded-lg text-zinc-400 hover:bg-white/[0.06] hover:text-zinc-100 lg:hidden"
        >
          <X className="h-5 w-5" aria-hidden="true" />
        </button>
      </div>

      <div className="flex items-center justify-between px-4 pb-2 pt-4">
        <span className="text-xs font-medium text-zinc-400">
          Servidores ({servers.length})
        </span>
        <button
          type="button"
          onClick={onRefresh}
          disabled={loading}
          aria-label="Atualizar lista de servidores"
          className="btn-press inline-flex h-11 w-11 sm:h-9 sm:w-9 items-center justify-center rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/80 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090b0f] text-zinc-400 hover:bg-white/[0.06] hover:text-zinc-200 disabled:opacity-50"
        >
          <RefreshCw
            className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`}
            aria-hidden="true"
          />
        </button>
      </div>

      <nav
        aria-label="Lista de servidores Minecraft"
        className="flex-1 overflow-y-auto px-3 pb-4"
      >
        <button
          type="button"
          onClick={() => {
            onCloseMobile();
            onCreateServer();
          }}
          className="btn-press mb-2.5 inline-flex min-h-11 w-full items-center justify-center gap-2 rounded-xl border border-white/10 bg-white/[0.04] px-3 text-xs font-medium text-zinc-100 hover:bg-white/[0.08] sm:min-h-10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/80 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090b0f]"
        >
          <Plus className="h-4 w-4" aria-hidden="true" />
          <span>Novo servidor</span>
        </button>
        {loading && servers.length === 0 ? (
          <div className="flex items-center gap-2 rounded-xl border border-white/[0.06] bg-white/[0.02] px-3 py-4 text-xs text-zinc-400">
            <Loader2 className="h-4 w-4 animate-spin text-zinc-400" aria-hidden="true" />
            <span>Carregando servidores do Crafty…</span>
          </div>
        ) : error && servers.length === 0 ? (
          <div
            role="alert"
            className="rounded-xl border border-rose-500/25 bg-rose-500/10 p-3 text-xs leading-relaxed text-rose-200"
          >
            <div className="flex items-center gap-1.5 font-medium text-rose-300">
              <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>Falha ao listar servidores</span>
            </div>
            <p className="mt-1 text-rose-200/80">{error}</p>
          </div>
        ) : servers.length === 0 ? (
          <div className="rounded-xl border border-dashed border-white/10 bg-white/[0.02] px-3.5 py-5 text-center">
            <Server className="mx-auto h-5 w-5 text-zinc-600" aria-hidden="true" />
            <p className="mt-2 text-xs font-medium text-zinc-300">
              Nenhum servidor encontrado
            </p>
            <p className="mt-1 text-[11px] leading-relaxed text-zinc-400">
              Nenhum servidor real foi retornado pelo Crafty Controller.
            </p>
          </div>
        ) : (
          <ul className="space-y-1">
            {servers.map((server) => {
              const selected = server.server_id === selectedServerId;
              const dot = serverStatusDot(server);
              return (
                <li key={server.server_id}>
                  <button
                    type="button"
                    aria-current={selected ? "page" : undefined}
                    onClick={() => {
                      onSelectServer(server.server_id);
                      onCloseMobile();
                    }}
                    className={`btn-press group flex min-h-12 w-full items-center focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/80 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090b0f] gap-3 rounded-xl border px-3 py-2.5 text-left ${
                      selected
                        ? "border-emerald-500/35 bg-emerald-500/10 text-zinc-50"
                        : "border-transparent bg-transparent text-zinc-300 hover:border-white/[0.06] hover:bg-white/[0.04] hover:text-zinc-100"
                    }`}
                  >
                    <span
                      className={`h-2.5 w-2.5 shrink-0 rounded-full ${dot.color}`}
                      title={dot.label}
                      aria-hidden="true"
                    />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-medium">
                        {server.server_name}
                      </span>
                      <span className="mt-0.5 block truncate text-[11px] text-zinc-400">
                        {[server.type, server.version, dot.label]
                          .filter(Boolean)
                          .join(" · ")}
                      </span>
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </nav>

      <div className="shrink-0 border-t border-white/[0.07] p-3">
        <div className="flex items-center justify-between gap-2 rounded-xl bg-white/[0.03] px-3 py-2">
          <div className="min-w-0">
            <div className="truncate text-xs font-medium text-zinc-200">
              {user.username}
            </div>
            <div className="text-[11px] text-zinc-400">
              {user.superuser ? "Administrador" : "Sessão ativa"}
            </div>
          </div>
          <button
            type="button"
            onClick={onLogout}
            disabled={loggingOut}
            aria-label="Sair da sessão"
            className="btn-press inline-flex h-11 sm:h-10 items-center gap-1.5 rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/80 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090b0f] border border-white/10 px-2.5 text-xs font-medium text-zinc-300 hover:bg-white/[0.07] hover:text-zinc-100 disabled:opacity-50"
          >
            <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Sair</span>
          </button>
        </div>
      </div>
    </div>
  );

  return (
    <>
      <aside className="hidden w-72 shrink-0 border-r border-white/[0.07] lg:block">
        {content}
      </aside>

      {mobileOpen && (
        <div
          className="fixed inset-0 z-40 flex lg:hidden"
          role="dialog"
          aria-modal="true"
          aria-label="Menu de servidores"
        >
          <div
            className="fixed inset-0 bg-black/70 backdrop-blur-xs"
            onClick={onCloseMobile}
          />
          <div ref={drawerRef} className="drawer-enter relative z-10 w-72 max-w-[85vw] border-r border-white/10 shadow-2xl">
            {content}
          </div>
        </div>
      )}
    </>
  );
}