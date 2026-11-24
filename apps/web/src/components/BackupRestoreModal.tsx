import { useEffect, useRef, useState } from "react";
import { AlertTriangle, Loader2, RotateCcw } from "lucide-react";
import type { BackupFileItem } from "../api/types";

interface BackupRestoreModalProps {
  open: boolean;
  file: BackupFileItem | null;
  serverId: string;
  serverName: string;
  isRunning: boolean;
  busy: boolean;
  error: string | null;
  onCancel: () => void;
  onConfirm: () => Promise<void>;
}

const FOCUS_RING =
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/80 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090b0f]";

export function BackupRestoreModal({
  open,
  file,
  serverId,
  serverName,
  isRunning,
  busy,
  error,
  onCancel,
  onConfirm,
}: BackupRestoreModalProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);
  const [confirmText, setConfirmText] = useState("");

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && file) {
      previousFocusRef.current = document.activeElement as HTMLElement | null;
      setConfirmText("");
      if (typeof dialog.showModal === "function") {
        if (!dialog.open) dialog.showModal();
      } else {
        dialog.setAttribute("open", "");
      }
      inputRef.current?.focus();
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
  }, [open, file]);

  if (!open || !file) return null;

  const exactMatch = confirmText.trim() === serverName;

  function handleDialogCancel(e: React.SyntheticEvent<HTMLDialogElement>) {
    e.preventDefault();
    if (!busy) onCancel();
  }

  function handleBackdropClick(e: React.MouseEvent<HTMLDialogElement>) {
    if (e.target === dialogRef.current && !busy) {
      onCancel();
    }
  }

  return (
    <dialog
      ref={dialogRef}
      aria-modal="true"
      aria-labelledby="restore-backup-title"
      aria-describedby="restore-backup-desc"
      onCancel={handleDialogCancel}
      onClick={handleBackdropClick}
      className="hub-dialog"
    >
      <div className="modal-enter w-full max-w-lg rounded-2xl border border-white/10 bg-[#141822] p-6 shadow-2xl shadow-black/60">
        <div className="flex items-start gap-3.5">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-rose-500/30 bg-rose-500/15 text-rose-400">
            <AlertTriangle className="h-5 w-5" aria-hidden="true" />
          </div>
          <div className="min-w-0 flex-1">
            <h2
              id="restore-backup-title"
              className="text-base font-semibold text-zinc-100"
            >
              Restaurar backup em {serverName}
            </h2>
            <p
              id="restore-backup-desc"
              className="mt-1.5 text-sm leading-relaxed text-zinc-400"
            >
              Esta operação substitui os arquivos atuais do servidor pelo
              conteúdo deste backup. Alterações feitas após{" "}
              <span className="tabular-nums text-zinc-200">
                {file.formattedDate}
              </span>{" "}
              serão perdidas.
            </p>
          </div>
        </div>

        <div className="mt-4 space-y-1.5 rounded-xl border border-white/[0.07] bg-[#090b0f] px-3.5 py-3 text-xs text-zinc-400">
          <div className="flex items-center justify-between gap-2">
            <span>Servidor</span>
            <span className="truncate font-medium text-zinc-100">
              {serverName}{" "}
              <span className="font-mono text-zinc-400">({serverId})</span>
            </span>
          </div>
          <div className="flex items-start justify-between gap-2">
            <span className="shrink-0">Arquivo</span>
            <span className="break-all text-right font-mono text-zinc-200">
              {file.name}
            </span>
          </div>
          <div className="flex items-center justify-between gap-2">
            <span>Data / Tamanho</span>
            <span className="tabular-nums text-zinc-200">
              {file.formattedDate} · {file.size ?? "—"}
            </span>
          </div>
          <div className="flex items-center justify-between gap-2">
            <span>Estado atual</span>
            <span className="font-medium text-zinc-200">
              {isRunning ? "Online" : "Parado"}
            </span>
          </div>
        </div>

        {isRunning && (
          <div
            role="note"
            className="mt-3 rounded-xl border border-amber-500/30 bg-amber-500/10 px-3.5 py-2.5 text-xs leading-relaxed text-amber-200"
          >
            O servidor está online e será parado durante a restauração.
            Jogadores conectados serão desconectados.
          </div>
        )}

        {error && (
          <div
            role="alert"
            className="mt-3 rounded-xl border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-xs leading-relaxed text-rose-200"
          >
            <p className="font-medium text-rose-100">{error}</p>
            <p className="mt-1 text-rose-200/90">
              A restauração falhou e o servidor não foi marcado como recuperado.
              Verifique o estado dos arquivos e os logs antes de iniciar o
              servidor.
            </p>
          </div>
        )}

        <form
          className="mt-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (!exactMatch || busy) return;
            void onConfirm();
          }}
        >
          <label
            htmlFor="restore-confirm-server-name"
            className="block text-xs font-medium text-zinc-300"
          >
            Digite o nome exato do servidor para confirmar
          </label>
          <p
            id="restore-confirm-hint"
            className="mt-1 text-xs text-zinc-400"
          >
            Servidor alvo:{" "}
            <code className="select-text rounded border border-white/10 bg-[#090b0f] px-1.5 py-0.5 font-mono text-zinc-200">
              {serverName}
            </code>
          </p>
          <input
            ref={inputRef}
            id="restore-confirm-server-name"
            type="text"
            value={confirmText}
            onChange={(e) => setConfirmText(e.target.value)}
            disabled={busy}
            autoComplete="off"
            spellCheck={false}
            aria-describedby="restore-confirm-hint"
            placeholder={serverName}
            className="mt-2 h-11 w-full rounded-xl border border-white/10 bg-[#090b0f] px-3.5 text-base text-zinc-100 placeholder:text-zinc-500 focus:border-emerald-500/50 focus:outline-none focus:ring-2 focus:ring-emerald-500/25 disabled:opacity-50 sm:text-sm"
          />

          <div className="mt-5 flex flex-col-reverse gap-2.5 sm:flex-row sm:justify-end">
            <button
              type="button"
              disabled={busy}
              onClick={onCancel}
              className={`btn-press inline-flex min-h-11 items-center justify-center rounded-xl border border-white/10 bg-white/[0.04] px-4 text-sm font-medium text-zinc-200 hover:bg-white/[0.08] disabled:opacity-50 ${FOCUS_RING}`}
            >
              Cancelar
            </button>
            <button
              type="submit"
              disabled={!exactMatch || busy}
              className={`btn-press inline-flex min-h-11 items-center justify-center gap-2 rounded-xl bg-rose-600 px-4 text-sm font-semibold text-white hover:bg-rose-500 disabled:cursor-not-allowed disabled:opacity-45 ${FOCUS_RING}`}
            >
              {busy ? (
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              ) : (
                <RotateCcw className="h-4 w-4" aria-hidden="true" />
              )}
              <span>{busy ? "Restaurando…" : "Restaurar backup"}</span>
            </button>
          </div>
        </form>
      </div>
    </dialog>
  );
}
