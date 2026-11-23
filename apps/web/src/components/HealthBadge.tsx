import { Activity, AlertTriangle, Loader2 } from "lucide-react";
import type { HealthStatus } from "../api/types";

interface HealthBadgeProps {
  health: HealthStatus | null;
  loading: boolean;
  error: string | null;
}

export function HealthBadge({ health, loading, error }: HealthBadgeProps) {
  if (loading && !health) {
    return (
      <div
        role="status"
        className="inline-flex items-center gap-2 rounded-full border border-zinc-800 bg-zinc-900/80 px-3 py-1.5 text-xs font-medium text-zinc-400"
      >
        <Loader2 className="h-3.5 w-3.5 animate-spin text-zinc-400" aria-hidden="true" />
        <span>Verificando Crafty...</span>
      </div>
    );
  }

  if (error) {
    return (
      <div
        role="status"
        title={error}
        className="inline-flex items-center gap-2 rounded-full border border-rose-500/30 bg-rose-500/10 px-3 py-1.5 text-xs font-medium text-rose-300"
      >
        <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-rose-400" aria-hidden="true" />
        <span>API indisponível</span>
      </div>
    );
  }

  if (health?.craftyConnected) {
    return (
      <div
        role="status"
        title={health.detail ?? "Conexão ativa com o Crafty Controller"}
        className="inline-flex items-center gap-2 rounded-full border border-emerald-500/25 bg-emerald-500/10 px-3 py-1.5 text-xs font-medium text-emerald-300"
      >
        <span className="h-2 w-2 rounded-full bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.7)]" aria-hidden="true" />
        <span>Crafty conectado</span>
      </div>
    );
  }

  return (
    <div
      role="status"
      title={health?.detail ?? "Sem conexão com o Crafty Controller"}
      className="inline-flex items-center gap-2 rounded-full border border-rose-500/30 bg-rose-500/10 px-3 py-1.5 text-xs font-medium text-rose-300"
    >
      <Activity className="h-3.5 w-3.5 shrink-0 text-rose-400" aria-hidden="true" />
      <span>Crafty desconectado</span>
    </div>
  );
}