import { useEffect, useRef, useState } from "react";
import { AlertTriangle, Copy, Loader2, Trash2 } from "lucide-react";

const FOCUS_RING =
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/80 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090b0f]";

interface CloneServerModalProps {
  open: boolean;
  serverId: string;
  serverName: string;
  port: number | null;
  isRunning: boolean;
  busy: boolean;
  error: string | null;
  onCancel: () => void;
  onConfirm: () => Promise<void>;
}

export function CloneServerModal({
  open,
  serverId,
  serverName,
  port,
  isRunning,
  busy,
  error,
  onCancel,
  onConfirm,
}: CloneServerModalProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const cancelBtnRef = useRef<HTMLButtonElement | null>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open) {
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
  }, [open]);

  if (!open) return null;

  return (
    <dialog
      ref={dialogRef}
      aria-modal="true"
      aria-labelledby="clone-server-title"
      aria-describedby="clone-server-desc"
      onCancel={(e) => {
        e.preventDefault();
        if (!busy) onCancel();
      }}
      onClick={(e) => {
        if (e.target === dialogRef.current && !busy) onCancel();
      }}
      className="hub-dialog"
    >
      <div className="modal-enter w-[calc(100vw-2rem)] max-w-md rounded-2xl border border-white/10 bg-[#141822] p-6 shadow-2xl shadow-black/60">
        <div className="flex items-start gap-3.5">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-white/15 bg-white/[0.06] text-zinc-200">
            <Copy className="h-5 w-5" aria-hidden="true" />
          </div>
          <div className="min-w-0 flex-1">
            <h2
              id="clone-server-title"
              className="text-base font-semibold text-zinc-100"
            >
              Clonar servidor
            </h2>
            <p
              id="clone-server-desc"
              className="mt-1.5 text-sm leading-relaxed text-zinc-400"
            >
              Todos os arquivos do servidor serão copiados para uma nova
              instância. O servidor original não será alterado.
            </p>
          </div>
        </div>

        <div className="mt-4 space-y-1.5 rounded-xl border border-white/[0.07] bg-[#090b0f] px-3.5 py-3 text-xs text-zinc-400">
          <div className="flex items-center justify-between gap-2">
            <span>Origem</span>
            <span className="truncate font-medium text-zinc-100">
              {serverName}
            </span>
          </div>
          <div className="flex items-center justify-between gap-2">
            <span>ID</span>
            <span className="truncate font-mono text-zinc-400">{serverId}</span>
          </div>
          {port !== null && (
            <div className="flex items-center justify-between gap-2">
              <span>Porta atual</span>
              <span className="tabular-nums text-zinc-200">{port}</span>
            </div>
          )}
        </div>

        <p className="mt-3 text-xs leading-relaxed text-zinc-400">
          O Crafty criará a cópia com nome automático. Você poderá renomeá-la em
          Configurações após a clonagem.
        </p>
        <p className="mt-1.5 text-xs leading-relaxed text-zinc-400">
          Ajuste a porta do clone em Configurações antes de iniciá-lo ao mesmo
          tempo que o servidor original.
        </p>

        {isRunning && (
          <div
            role="alert"
            className="mt-3 rounded-xl border border-amber-500/30 bg-amber-500/10 px-3.5 py-2.5 text-xs leading-relaxed text-amber-200"
          >
            O servidor de origem está online. Pare o servidor antes de clonar
            para evitar inconsistência nos arquivos do mundo.
          </div>
        )}

        {error && (
          <div
            role="alert"
            className="mt-3 rounded-xl border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-200"
          >
            {error}
          </div>
        )}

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
            disabled={busy || isRunning}
            onClick={() => void onConfirm()}
            className={`btn-press inline-flex min-h-11 items-center justify-center gap-2 rounded-xl bg-emerald-500 px-4 text-sm font-semibold text-zinc-950 hover:bg-emerald-400 disabled:cursor-not-allowed disabled:opacity-45 ${FOCUS_RING}`}
          >
            {busy ? (
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            ) : (
              <Copy className="h-4 w-4" aria-hidden="true" />
            )}
            <span>{busy ? "Clonando…" : "Clonar servidor"}</span>
          </button>
        </div>
      </div>
    </dialog>
  );
}

interface DeleteServerModalProps {
  open: boolean;
  serverId: string;
  serverName: string;
  isRunning: boolean;
  playersOnline: number | null;
  busy: boolean;
  error: string | null;
  onCancel: () => void;
  onConfirm: (removeFiles: boolean) => Promise<void>;
}

export function DeleteServerModal({
  open,
  serverId,
  serverName,
  isRunning,
  playersOnline,
  busy,
  error,
  onCancel,
  onConfirm,
}: DeleteServerModalProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);
  const [confirmText, setConfirmText] = useState("");
  const [removeFiles, setRemoveFiles] = useState(false);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open) {
      previousFocusRef.current = document.activeElement as HTMLElement | null;
      setConfirmText("");
      setRemoveFiles(false);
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
  }, [open]);

  if (!open) return null;

  const exactMatch = confirmText.trim() === serverName;

  return (
    <dialog
      ref={dialogRef}
      aria-modal="true"
      aria-labelledby="delete-server-title"
      aria-describedby="delete-server-desc"
      onCancel={(e) => {
        e.preventDefault();
        if (!busy) onCancel();
      }}
      onClick={(e) => {
        if (e.target === dialogRef.current && !busy) onCancel();
      }}
      className="hub-dialog"
    >
      <div className="modal-enter max-h-[90dvh] w-[calc(100vw-2rem)] max-w-md overflow-y-auto rounded-2xl border border-white/10 bg-[#141822] p-6 shadow-2xl shadow-black/60">
        <div className="flex items-start gap-3.5">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-rose-500/30 bg-rose-500/15 text-rose-400">
            <AlertTriangle className="h-5 w-5" aria-hidden="true" />
          </div>
          <div className="min-w-0 flex-1">
            <h2
              id="delete-server-title"
              className="text-base font-semibold text-zinc-100"
            >
              Remover {serverName}
            </h2>
            <p
              id="delete-server-desc"
              className="mt-1.5 text-sm leading-relaxed text-zinc-400"
            >
              Esta ação remove permanentemente o servidor do Crafty Controller.
            </p>
          </div>
        </div>

        <div className="mt-4 space-y-1.5 rounded-xl border border-white/[0.07] bg-[#090b0f] px-3.5 py-3 text-xs text-zinc-400">
          <div className="flex items-center justify-between gap-2">
            <span>Servidor</span>
            <span className="truncate font-medium text-zinc-100">
              {serverName}
            </span>
          </div>
          <div className="flex items-center justify-between gap-2">
            <span>ID</span>
            <span className="truncate font-mono text-zinc-400">{serverId}</span>
          </div>
          <div className="flex items-center justify-between gap-2">
            <span>Estado atual</span>
            <span className="font-medium text-zinc-200">
              {isRunning ? "Online" : "Parado"}
            </span>
          </div>
          {playersOnline !== null && playersOnline > 0 && (
            <div className="flex items-center justify-between gap-2 border-t border-white/[0.06] pt-1.5 text-amber-300">
              <span>Jogadores online agora</span>
              <span className="tabular-nums font-semibold">
                {playersOnline}
              </span>
            </div>
          )}
        </div>

        {isRunning && (
          <div
            role="note"
            className="mt-3 rounded-xl border border-amber-500/30 bg-amber-500/10 px-3.5 py-2.5 text-xs leading-relaxed text-amber-200"
          >
            O servidor está online e será encerrado imediatamente. Jogadores
            conectados serão desconectados.
          </div>
        )}

        <div className="mt-4 rounded-xl border border-white/[0.07] bg-[#090b0f] p-3">
          <label className="inline-flex min-h-10 cursor-pointer items-start gap-2.5 text-xs font-medium text-zinc-200">
            <input
              type="checkbox"
              checked={removeFiles}
              onChange={(e) => setRemoveFiles(e.target.checked)}
              disabled={busy}
              className="mt-0.5 h-4 w-4 rounded border-white/20 bg-[#141822] accent-rose-500"
            />
            <span>Excluir também os arquivos do servidor no disco</span>
          </label>
          <p
            className={`mt-1.5 text-xs leading-relaxed ${
              removeFiles ? "text-rose-200" : "text-zinc-400"
            }`}
          >
            {removeFiles
              ? "Todos os arquivos do servidor (mundos, mods, backups locais e configurações) serão apagados permanentemente do disco."
              : "O servidor será removido do Crafty, mas a pasta com mundos e arquivos permanecerá no disco."}
          </p>
        </div>

        {error && (
          <div
            role="alert"
            className="mt-3 rounded-xl border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-xs leading-relaxed text-rose-200"
          >
            <p className="font-medium text-rose-100">{error}</p>
            <p className="mt-1 text-rose-200/90">
              Não foi possível confirmar a remoção do servidor. Atualize a lista
              para verificar o estado atual.
            </p>
          </div>
        )}

        <form
          className="mt-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (!exactMatch || busy) return;
            void onConfirm(removeFiles);
          }}
        >
          <label
            htmlFor="delete-server-confirm-name"
            className="block text-xs font-medium text-zinc-300"
          >
            Digite o nome exato do servidor para confirmar
          </label>
          <p id="delete-server-hint" className="mt-1 text-xs text-zinc-400">
            Servidor alvo:{" "}
            <code className="select-all rounded bg-white/[0.06] px-1.5 py-0.5 font-mono text-xs text-zinc-200">
              {serverName}
            </code>
          </p>
          <input
            ref={inputRef}
            id="delete-server-confirm-name"
            type="text"
            value={confirmText}
            onChange={(e) => setConfirmText(e.target.value)}
            disabled={busy}
            autoComplete="off"
            spellCheck={false}
            aria-describedby="delete-server-hint"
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
                <Trash2 className="h-4 w-4" aria-hidden="true" />
              )}
              <span>{busy ? "Removendo…" : "Remover servidor"}</span>
            </button>
          </div>
        </form>
      </div>
    </dialog>
  );
}
