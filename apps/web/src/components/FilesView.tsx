import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  ChevronRight,
  Download,
  File as FileIcon,
  FilePlus2,
  Folder,
  FolderPlus,
  Loader2,
  Pencil,
  PenLine,
  RefreshCw,
  Save,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import { ApiError } from "../api/client";
import {
  MAX_TEXT_BYTES,
  createEntry,
  deleteEntry,
  downloadUrl,
  fileErrorMessage,
  listFiles,
  parentPath,
  readFile,
  renameEntry,
  saveFile,
  uploadFile,
} from "../api/files";
import type { FileEntry } from "../api/types";

interface FilesViewProps {
  serverId: string;
  serverName: string;
  onUnauthorized: () => void;
}

type Pending =
  | { kind: "create-file" }
  | { kind: "create-dir" }
  | { kind: "rename"; entry: FileEntry }
  | { kind: "delete"; entry: FileEntry };

interface Editor {
  path: string;
  original: string;
  draft: string;
  epoch: number | null;
  conflict: boolean;
}

const btn =
  "btn-press inline-flex min-h-11 sm:min-h-10 sm:h-10 items-center gap-1.5 rounded-lg border border-white/10 bg-white/[0.04] px-3 text-xs font-medium text-zinc-200 hover:bg-white/[0.08] disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/80 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090b0f]";
const iconBtn =
  "btn-press inline-flex min-h-11 min-w-11 sm:min-h-10 sm:min-w-10 sm:h-10 sm:w-10 items-center justify-center rounded-lg border border-white/10 bg-white/[0.04] text-zinc-300 hover:bg-white/[0.08] disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/80 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090b0f]";

export function FilesView({ serverId, serverName, onUnauthorized }: FilesViewProps) {
  const [dir, setDir] = useState("");
  const [entries, setEntries] = useState<FileEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ kind: "success" | "error"; text: string } | null>(null);
  const [pending, setPending] = useState<Pending | null>(null);
  const [nameInput, setNameInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [editor, setEditor] = useState<Editor | null>(null);
  const [editorBusy, setEditorBusy] = useState(false);
  const uploadRef = useRef<HTMLInputElement>(null);
  const [discardAction, setDiscardAction] = useState<(() => void) | null>(null);
  const discardDialogRef = useRef<HTMLDialogElement | null>(null);
  const deleteDialogRef = useRef<HTMLDialogElement | null>(null);
  const deleteCancelRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    const dlg = discardDialogRef.current;
    if (!dlg) return;
    if (discardAction) {
      if (typeof dlg.showModal === "function") {
        if (!dlg.open) dlg.showModal();
      } else {
        dlg.setAttribute("open", "");
      }
    } else if (typeof dlg.close === "function") {
      if (dlg.open) dlg.close();
    } else {
      dlg.removeAttribute("open");
    }
  }, [discardAction]);

  useEffect(() => {
    const dlg = deleteDialogRef.current;
    if (!dlg) return;
    if (pending?.kind === "delete") {
      if (typeof dlg.showModal === "function") {
        if (!dlg.open) dlg.showModal();
      } else {
        dlg.setAttribute("open", "");
      }
      deleteCancelRef.current?.focus();
    } else if (typeof dlg.close === "function") {
      if (dlg.open) dlg.close();
    } else {
      dlg.removeAttribute("open");
    }
  }, [pending]);

  const fail = useCallback(
    (err: unknown, fallback: string): string => {
      if (err instanceof ApiError && err.status === 401) onUnauthorized();
      return fileErrorMessage(err, fallback);
    },
    [onUnauthorized],
  );

  const load = useCallback(
    async (path: string, signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      try {
        const listing = await listFiles(serverId, path, signal);
        if (signal?.aborted) return;
        setEntries(listing.entries);
        setDir(path);
      } catch (err) {
        if (signal?.aborted) return;
        setError(fail(err, "Não foi possível listar os arquivos do servidor."));
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [serverId, fail],
  );

  useEffect(() => {
    const controller = new AbortController();
    void load("", controller.signal);
    return () => controller.abort();
  }, [load]);

  const dirty = editor !== null && editor.draft !== editor.original;

  function runWithDiscardGuard(action: () => void) {
    if (!dirty) {
      action();
      return;
    }
    setDiscardAction(() => action);
  }

  function navigate(path: string) {
    runWithDiscardGuard(() => {
      setEditor(null);
      setPending(null);
      setNotice(null);
      void load(path);
    });
  }

  async function openFileNow(entry: FileEntry) {
    setNotice(null);
    setEditorBusy(true);
    try {
      const file = await readFile(serverId, entry.path);
      setEditor({
        path: file.path,
        original: file.content,
        draft: file.content,
        epoch: file.modifiedEpoch,
        conflict: false,
      });
    } catch (err) {
      setEditor(null);
      setNotice({ kind: "error", text: fail(err, "Não foi possível ler o arquivo solicitado.") });
    } finally {
      setEditorBusy(false);
    }
  }

  function openFile(entry: FileEntry) {
    runWithDiscardGuard(() => {
      void openFileNow(entry);
    });
  }

  async function handleSave(overwrite: boolean) {
    if (!editor) return;
    const bytes = new TextEncoder().encode(editor.draft).length;
    if (bytes > MAX_TEXT_BYTES) {
      setNotice({
        kind: "error",
        text: "Arquivo excede o limite máximo permitido para edição (2 MB).",
      });
      return;
    }
    setEditorBusy(true);
    setNotice(null);
    try {
      const epoch = await saveFile(serverId, editor.path, editor.draft, {
        modifiedEpoch: editor.epoch,
        overwrite: overwrite || editor.epoch === null,
      });
      setEditor({
        ...editor,
        original: editor.draft,
        epoch: epoch ?? editor.epoch,
        conflict: false,
      });
      setNotice({ kind: "success", text: `Arquivo ${editor.path} salvo.` });
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setEditor({ ...editor, conflict: true });
        return;
      }
      setNotice({ kind: "error", text: fail(err, "Não foi possível salvar o arquivo.") });
    } finally {
      setEditorBusy(false);
    }
  }

  async function reloadEditor() {
    if (!editor) return;
    setEditorBusy(true);
    try {
      const file = await readFile(serverId, editor.path);
      setEditor({
        path: file.path,
        original: file.content,
        draft: file.content,
        epoch: file.modifiedEpoch,
        conflict: false,
      });
      setNotice({ kind: "success", text: "Conteúdo recarregado do servidor." });
    } catch (err) {
      setNotice({ kind: "error", text: fail(err, "Não foi possível recarregar o arquivo.") });
    } finally {
      setEditorBusy(false);
    }
  }

  function startPending(next: Pending) {
    setNotice(null);
    setPending(next);
    setNameInput(next.kind === "rename" ? next.entry.name : "");
  }

  async function handlePending(e: React.FormEvent) {
    e.preventDefault();
    if (!pending || busy) return;
    const name = nameInput.trim();
    if (pending.kind !== "delete" && !name) return;
    setBusy(true);
    setNotice(null);
    try {
      if (pending.kind === "create-file" || pending.kind === "create-dir") {
        await createEntry(serverId, dir, name, pending.kind === "create-dir");
        setNotice({
          kind: "success",
          text: `${pending.kind === "create-dir" ? "Pasta" : "Arquivo"} “${name}” criado.`,
        });
      } else if (pending.kind === "rename") {
        await renameEntry(serverId, pending.entry.path, name);
        if (editor?.path === pending.entry.path) setEditor(null);
        setNotice({ kind: "success", text: `Renomeado para “${name}”.` });
      } else {
        await deleteEntry(serverId, pending.entry.path);
        if (
          editor &&
          (editor.path === pending.entry.path ||
            editor.path.startsWith(`${pending.entry.path}/`))
        ) {
          setEditor(null);
        }
        setNotice({ kind: "success", text: `“${pending.entry.name}” excluído.` });
      }
      setPending(null);
      await load(dir);
    } catch (err) {
      setNotice({ kind: "error", text: fail(err, "Não foi possível concluir a operação.") });
    } finally {
      setBusy(false);
    }
  }

  async function handleUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setBusy(true);
    setNotice(null);
    try {
      await uploadFile(serverId, dir, file);
      setNotice({ kind: "success", text: `“${file.name}” enviado.` });
      await load(dir);
    } catch (err) {
      setNotice({ kind: "error", text: fail(err, "Não foi possível enviar o arquivo.") });
    } finally {
      setBusy(false);
    }
  }

  const crumbs = dir ? dir.split("/") : [];

  return (
    <section
      aria-label={`Arquivos de ${serverName}`}
      className="overflow-hidden rounded-2xl border border-white/[0.07] bg-[#10131a]"
    >
      <div className="flex flex-col gap-3 border-b border-white/[0.07] px-4 py-3 sm:flex-row sm:items-center sm:justify-between sm:px-5">
        <nav aria-label="Caminho atual" className="flex min-w-0 flex-wrap items-center gap-1 text-sm">
          <button
            type="button"
            onClick={() => navigate("")}
            className="min-h-10 rounded-md px-1.5 py-1 font-medium text-emerald-300 hover:bg-white/[0.05]"
          >
            Raiz
          </button>
          {crumbs.map((part, i) => {
            const path = crumbs.slice(0, i + 1).join("/");
            const last = i === crumbs.length - 1;
            return (
              <span key={path} className="flex items-center gap-1">
                <ChevronRight className="h-3.5 w-3.5 text-zinc-600" aria-hidden="true" />
                <button
                  type="button"
                  onClick={() => navigate(path)}
                  aria-current={last ? "page" : undefined}
                  className={`min-h-10 max-w-[10rem] truncate rounded-md px-1.5 py-1 hover:bg-white/[0.05] ${
                    last ? "font-semibold text-zinc-100" : "text-zinc-300"
                  }`}
                >
                  {part}
                </button>
              </span>
            );
          })}
        </nav>

        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className={btn} onClick={() => startPending({ kind: "create-file" })} disabled={busy}>
            <FilePlus2 className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Novo arquivo</span>
          </button>
          <button type="button" className={btn} onClick={() => startPending({ kind: "create-dir" })} disabled={busy}>
            <FolderPlus className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Nova pasta</span>
          </button>
          <button type="button" className={btn} onClick={() => uploadRef.current?.click()} disabled={busy}>
            <Upload className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Enviar arquivo</span>
          </button>
          <input
            ref={uploadRef}
            type="file"
            className="sr-only"
            aria-label="Selecionar arquivo para enviar"
            tabIndex={-1}
            onChange={(e) => void handleUpload(e)}
          />
          <button type="button" className={btn} onClick={() => void load(dir)} disabled={loading}>
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} aria-hidden="true" />
            <span>Atualizar</span>
          </button>
        </div>
      </div>

      {pending && pending.kind !== "delete" && (
        <form
          onSubmit={(e) => void handlePending(e)}
          aria-label={pending.kind === "rename" ? "Renomear item" : "Criar item"}
          className="border-b border-white/[0.07] bg-[#0c0f15] px-4 py-3 sm:px-5"
        >
          <div>
            <label htmlFor="files-name-input" className="text-xs font-medium text-zinc-400">
              {pending.kind === "create-dir"
                ? "Nome da nova pasta"
                : pending.kind === "create-file"
                  ? "Nome do novo arquivo"
                  : "Novo nome"}
            </label>
            <input
              id="files-name-input"
              value={nameInput}
              onChange={(e) => setNameInput(e.target.value)}
              autoFocus
              autoComplete="off"
              spellCheck={false}
              maxLength={255}
              className="mt-1.5 h-11 w-full rounded-xl border border-white/10 bg-[#050709] px-3.5 font-mono text-base text-zinc-100 focus:border-emerald-500/50 focus:outline-none focus:ring-2 focus:ring-emerald-500/25 sm:text-sm"
            />
          </div>
          <div className="mt-3 flex flex-wrap justify-end gap-2">
            <button type="button" className={btn} onClick={() => setPending(null)} disabled={busy}>
              Cancelar
            </button>
            <button
              type="submit"
              disabled={busy || nameInput.trim() === ""}
              className="btn-press inline-flex min-h-11 sm:min-h-10 sm:h-10 items-center gap-1.5 rounded-lg bg-emerald-500 px-4 text-sm font-semibold text-zinc-950 hover:bg-emerald-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/80 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090b0f] disabled:opacity-50"
            >
              {busy && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
              <span>{pending.kind === "rename" ? "Renomear" : "Criar"}</span>
            </button>
          </div>
        </form>
      )}

      {notice && (
        <div
          role={notice.kind === "error" ? "alert" : "status"}
          className={`border-b px-4 py-2.5 text-xs sm:px-5 ${
            notice.kind === "error"
              ? "border-rose-500/25 bg-rose-500/10 text-rose-200"
              : "border-emerald-500/25 bg-emerald-500/10 text-emerald-200"
          }`}
        >
          {notice.text}
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="flex items-start gap-2 border-b border-rose-500/25 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-200 sm:px-5"
        >
          <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-400" aria-hidden="true" />
          <span>{error}</span>
        </div>
      )}

      {loading && entries.length === 0 ? (
        <div className="flex items-center gap-2 p-5 text-sm text-zinc-500">
          <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
          <span>Carregando arquivos…</span>
        </div>
      ) : (
        <ul aria-label="Itens da pasta" className="divide-y divide-white/[0.05]">
          {dir && (
            <li>
              <button
                type="button"
                onClick={() => navigate(parentPath(dir))}
                className="flex min-h-11 w-full items-center gap-2.5 px-4 py-2 text-left text-sm text-zinc-400 hover:bg-white/[0.03] sm:px-5"
              >
                <Folder className="h-4 w-4 text-zinc-500" aria-hidden="true" />
                <span>.. (voltar)</span>
              </button>
            </li>
          )}
          {!loading && !error && entries.length === 0 && (
            <li className="px-4 py-6 text-sm text-zinc-500 sm:px-5">Pasta vazia.</li>
          )}
          {entries.map((entry) => (
            <li
              key={entry.path}
              className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2 sm:px-5"
            >
              <div className="flex min-w-0 flex-1 basis-48 items-center gap-2.5">
                {entry.isDir ? (
                  <Folder className="h-4 w-4 shrink-0 text-amber-300" aria-hidden="true" />
                ) : (
                  <FileIcon className="h-4 w-4 shrink-0 text-zinc-500" aria-hidden="true" />
                )}
                {entry.isDir ? (
                  <button
                    type="button"
                    onClick={() => navigate(entry.path)}
                    className="min-h-10 truncate text-left text-sm font-medium text-zinc-100 hover:text-emerald-300"
                  >
                    {entry.name}
                  </button>
                ) : entry.canOpen ? (
                  <button
                    type="button"
                    onClick={() => void openFile(entry)}
                    className="min-h-10 truncate text-left text-sm text-zinc-100 hover:text-emerald-300"
                  >
                    {entry.name}
                  </button>
                ) : (
                  <span className="truncate text-sm text-zinc-300">{entry.name}</span>
                )}
              </div>
              <span className="w-20 text-xs tabular-nums text-zinc-500">
                {entry.isDir ? "—" : (entry.size ?? "—")}
              </span>
              <span className="hidden w-36 text-xs tabular-nums text-zinc-500 md:inline">
                {entry.modified ?? "—"}
              </span>
              <div className="flex items-center gap-1.5">
                {!entry.isDir && entry.canOpen && (
                  <button
                    type="button"
                    className={iconBtn}
                    aria-label={`Editar ${entry.name}`}
                    onClick={() => void openFile(entry)}
                  >
                    <Pencil className="h-4 w-4" aria-hidden="true" />
                  </button>
                )}
                {!entry.isDir && (
                  <a
                    className={iconBtn}
                    aria-label={`Baixar ${entry.name}`}
                    href={downloadUrl(serverId, entry.path)}
                    download={entry.name}
                  >
                    <Download className="h-4 w-4" aria-hidden="true" />
                  </a>
                )}
                <button
                  type="button"
                  className={iconBtn}
                  aria-label={`Renomear ${entry.name}`}
                  onClick={() => startPending({ kind: "rename", entry })}
                >
                  <PenLine className="h-4 w-4" aria-hidden="true" />
                </button>
                <button
                  type="button"
                  className={`${iconBtn} text-rose-300 hover:bg-rose-500/15`}
                  aria-label={`Excluir ${entry.name}`}
                  onClick={() => startPending({ kind: "delete", entry })}
                >
                  <Trash2 className="h-4 w-4" aria-hidden="true" />
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}

      {editor && (
        <div
          role="group"
          aria-label={`Editor de ${editor.path}`}
          className="border-t border-white/[0.07] bg-[#0c0f15] p-4 sm:px-5"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="min-w-0 truncate font-mono text-sm font-semibold text-zinc-100">
              {editor.path}
              {dirty && (
                <span className="ml-2 text-xs font-medium text-amber-300">
                  • Alterações não salvas
                </span>
              )}
            </h3>
            <button
              type="button"
              className={iconBtn}
              aria-label="Fechar editor"
              onClick={() => {
                runWithDiscardGuard(() => setEditor(null));
              }}
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>

          {editor.conflict && (
            <div
              role="alert"
              className="mt-3 rounded-xl border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-100"
            >
              <p>
                <strong>Conflito:</strong> o arquivo foi modificado por outro processo
                desde que você o abriu. Recarregue para ver a versão atual ou
                sobrescreva com a sua.
              </p>
              <div className="mt-2.5 flex flex-wrap gap-2">
                <button type="button" className={btn} onClick={() => void reloadEditor()} disabled={editorBusy}>
                  <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Recarregar do servidor</span>
                </button>
                <button
                  type="button"
                  className="btn-press inline-flex h-10 items-center rounded-lg bg-amber-400 px-3 text-xs font-semibold text-zinc-950 hover:bg-amber-300 disabled:opacity-50"
                  onClick={() => void handleSave(true)}
                  disabled={editorBusy}
                >
                  Sobrescrever mesmo assim
                </button>
              </div>
            </div>
          )}

          <label htmlFor="file-editor" className="sr-only">
            Conteúdo de {editor.path}
          </label>
          <textarea
            id="file-editor"
            value={editor.draft}
            onChange={(e) => setEditor({ ...editor, draft: e.target.value })}
            spellCheck={false}
            className="mt-3 h-72 w-full resize-y rounded-xl border border-white/10 bg-[#050709] p-3 font-mono text-base leading-relaxed text-zinc-100 focus:border-emerald-500/50 focus:outline-none focus:ring-2 focus:ring-emerald-500/25 sm:text-xs"
          />
          <div className="mt-3 flex justify-end">
            <button
              type="button"
              onClick={() => void handleSave(false)}
              disabled={editorBusy || !dirty}
              className="btn-press inline-flex h-11 items-center gap-2 rounded-xl bg-emerald-500 px-4 text-sm font-semibold text-zinc-950 hover:bg-emerald-400 disabled:cursor-not-allowed disabled:opacity-45"
            >
              {editorBusy ? (
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              ) : (
                <Save className="h-4 w-4" aria-hidden="true" />
              )}
              <span>Salvar</span>
            </button>
          </div>
        </div>
      )}

      {pending?.kind === "delete" && (
        <dialog
          ref={deleteDialogRef}
          aria-modal="true"
          aria-labelledby="files-delete-title"
          onCancel={(e) => {
            e.preventDefault();
            if (!busy) setPending(null);
          }}
          className="hub-dialog"
        >
          <form
            aria-label="Confirmar exclusão"
            onSubmit={(e) => void handlePending(e)}
            className="modal-enter w-full max-w-md rounded-2xl border border-white/10 bg-[#141822] p-6 shadow-2xl shadow-black/60"
          >
            <h3
              id="files-delete-title"
              className="text-base font-semibold text-zinc-100"
            >
              Confirmar exclusão
            </h3>
            <p className="mt-2 text-sm leading-relaxed text-zinc-400">
              Excluir{" "}
              <span className="font-mono text-zinc-100">
                {pending.entry.path}
              </span>{" "}
              de {serverName}? Esta ação não pode ser desfeita.
            </p>
            <div className="mt-5 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
              <button
                ref={deleteCancelRef}
                type="button"
                className={btn}
                onClick={() => setPending(null)}
                disabled={busy}
              >
                Cancelar
              </button>
              <button
                type="submit"
                disabled={busy}
                className={`btn-press inline-flex min-h-11 sm:min-h-10 items-center justify-center gap-1.5 rounded-lg bg-rose-600 px-4 text-sm font-semibold text-white hover:bg-rose-500 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/80 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090b0f]`}
              >
                {busy && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
                <span>Excluir</span>
              </button>
            </div>
          </form>
        </dialog>
      )}

      {discardAction && (
        <dialog
          ref={discardDialogRef}
          aria-modal="true"
          aria-labelledby="files-discard-title"
          onCancel={(e) => {
            e.preventDefault();
            setDiscardAction(null);
          }}
          className="hub-dialog"
        >
          <div className="modal-enter w-full max-w-md rounded-2xl border border-white/10 bg-[#141822] p-6 shadow-2xl shadow-black/60">
            <h3
              id="files-discard-title"
              className="text-base font-semibold text-zinc-100"
            >
              Descartar alterações não salvas
            </h3>
            <p className="mt-2 text-sm leading-relaxed text-zinc-400">
              Existem alterações não salvas neste arquivo. Se continuar, o
              rascunho atual será perdido.
            </p>
            <div className="mt-5 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
              <button
                type="button"
                className={btn}
                onClick={() => setDiscardAction(null)}
              >
                Continuar editando
              </button>
              <button
                type="button"
                onClick={() => {
                  const fn = discardAction;
                  setDiscardAction(null);
                  fn();
                }}
                className={`btn-press inline-flex min-h-11 sm:min-h-10 items-center justify-center rounded-lg bg-rose-600 px-4 text-sm font-semibold text-white hover:bg-rose-500 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/80 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090b0f]`}
              >
                Descartar
              </button>
            </div>
          </div>
        </dialog>
      )}
    </section>
  );
}
