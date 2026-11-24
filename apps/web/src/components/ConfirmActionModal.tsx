import { useEffect, useRef } from "react";
import { AlertTriangle, Loader2, Power, RotateCw } from "lucide-react";
import type { ServerAction } from "../api/types";

interface ConfirmActionModalProps {
  open: boolean;
  action: Exclude<ServerAction, "start_server"> | null;
  serverName: string;
  serverId: string;
  playersOnline: number | null;
  busy: boolean;
  onCancel: () => void;
  onConfirm: () => void;
}

const FOCUS_RING =
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/80 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090b0f]";

export function ConfirmActionModal({
  open,
  action,
  serverName,
  serverId,
  playersOnline,
  busy,
  onCancel,
  onConfirm,
}: ConfirmActionModalProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const cancelBtnRef = useRef<HTMLButtonElement | null>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && action) {
      previousFocusRef.current = document.activeElement as HTMLElement | null;
      if (typeof dialog.showModal === "function") {
        if (!dialog.open) dialog.showModal();
      } else {
        dialog.setAttribute("open", "");
      }
      cancelBtnRef.current?.focus();
    } else {
      if (typeof dialog.close === "function") {
        if (dialog.open) dialog.close();
      } else {
        dialog.removeAttribute("open");
      }
      if (previousFocusRef.current?.isConnected) {
        previousFocusRef.current.focus();
        previousFocusRef.current = null;
      }
    }
  }, [open, action]);

  if (!open || !action) return null;

  const isStop = action === "stop_server";
  const title = isStop
    ? "Confirmar parada do servidor"
    : "Confirmar reinicialização";
  const description = isStop
    ? `Você está prestes a parar o servidor "${serverName}". Jogadores conectados serão desconectados imediatamente.`
    : `Você está prestes a reiniciar o servidor "${serverName}". Jogadores conectados serão desconectados temporariamente.`;
  const confirmLabel = isStop ? "Parar servidor" : "Reiniciar servidor";

  return (
    <dialog
      ref={dialogRef}
      aria-modal="true"
      aria-labelledby="confirm-action-title"
      aria-describedby="confirm-action-desc"
      onCancel={(e) => {
        e.preventDefault();
        if (!busy) onCancel();
      }}
      onClick={(e) => {
        if (e.target === dialogRef.current && !busy) onCancel();
      }}
      className="hub-dialog"
    >
      <div className="modal-enter w-full max-w-md rounded-2xl border border-white/10 bg-[#141822] p-6 shadow-2xl shadow-black/60">
        <div className="flex items-start gap-3.5">
          <div
            className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border ${
              isStop
                ? "border-rose-500/30 bg-rose-500/15 text-rose-400"
                : "border-amber-500/30 bg-amber-500/15 text-amber-400"
            }`}
          >
            <AlertTriangle className="h-5 w-5" aria-hidden="true" />
          </div>
          <div className="min-w-0 flex-1">
            <h2
              id="confirm-action-title"
              className="text-base font-semibold text-zinc-100"
            >
              {title}
            </h2>
            <p
              id="confirm-action-desc"
              className="mt-1.5 text-sm leading-relaxed text-zinc-400"
            >
              {description}
            </p>
          </div>
        </div>

        <div className="mt-4 rounded-xl border border-white/[0.07] bg-[#090b0f] px-3.5 py-2.5 text-xs text-zinc-400">
          <div className="flex items-center justify-between gap-2">
            <span>Servidor</span>
            <span className="truncate font-medium text-zinc-200">
              {serverName}
            </span>
          </div>
          <div className="mt-1 flex items-center justify-between gap-2">
            <span>ID</span>
            <span className="truncate font-mono text-zinc-400">{serverId}</span>
          </div>
          {playersOnline !== null && playersOnline > 0 && (
            <div className="mt-1.5 flex items-center justify-between gap-2 border-t border-white/[0.06] pt-1.5 text-amber-300">
              <span>Jogadores online agora</span>
              <span className="tabular-nums font-semibold">{playersOnline}</span>
            </div>
          )}
        </div>

        <div className="mt-6 flex flex-col-reverse gap-2.5 sm:flex-row sm:justify-end">
          <button
            ref={cancelBtnRef}
            type="button"
            disabled={busy}
            onClick={onCancel}
            className={`btn-press inline-flex min-h-11 items-center justify-center rounded-xl border border-white/10 bg-white/[0.04] px-4 text-sm font-medium text-zinc-200 hover:bg-white/[0.08] disabled:opacity-50 ${FOCUS_RING}`}
          >
            Cancelar
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={onConfirm}
            className={`btn-press inline-flex min-h-11 items-center justify-center gap-2 rounded-xl px-4 text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-50 ${
              isStop
                ? "bg-rose-600 text-white hover:bg-rose-500"
                : "bg-amber-500 text-zinc-950 hover:bg-amber-400"
            } ${FOCUS_RING}`}
          >
            {busy ? (
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            ) : isStop ? (
              <Power className="h-4 w-4" aria-hidden="true" />
            ) : (
              <RotateCw className="h-4 w-4" aria-hidden="true" />
            )}
            <span>{busy ? "Executando…" : confirmLabel}</span>
          </button>
        </div>
      </div>
    </dialog>
  );
}
