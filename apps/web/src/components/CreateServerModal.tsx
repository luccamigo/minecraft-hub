import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertCircle,
  ArrowLeft,
  FileArchive,
  FileCode2,
  Folder,
  Loader2,
  Plus,
  RefreshCw,
  Upload,
  X,
} from "lucide-react";
import { ApiError } from "../api/client";
import {
  MAX_IMPORT_BYTES,
  createServer,
  getServerCatalog,
  importServer,
  inspectImportArchive,
  lifecycleErrorMessage,
  uploadImportArchive,
  validateServerName,
} from "../api/servers";
import type {
  CatalogCategory,
  ImportArchiveEntry,
  ServerCreateType,
} from "../api/types";

interface CreateServerModalProps {
  open: boolean;
  onClose: () => void;
  onCreated: (result: { serverId: string; name: string }) => void;
  onUnauthorized: () => void;
}

type ModalMode = "create" | "import";

const FOCUS_RING =
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400/80 focus-visible:ring-offset-2 focus-visible:ring-offset-[#090b0f]";
const INPUT_CLS =
  "h-11 w-full rounded-xl border border-white/10 bg-[#090b0f] px-3.5 text-base text-zinc-100 placeholder:text-zinc-500 focus:border-emerald-500/50 focus:outline-none focus:ring-2 focus:ring-emerald-500/25 disabled:opacity-50 sm:h-10 sm:text-sm";
const LABEL_CLS = "mb-1.5 block text-xs font-medium text-zinc-400";

function parentArchivePath(p: string): string {
  const idx = p.lastIndexOf("/");
  return idx < 0 ? "" : p.slice(0, idx);
}

export function CreateServerModal({
  open,
  onClose,
  onCreated,
  onUnauthorized,
}: CreateServerModalProps) {
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);
  const nameInputRef = useRef<HTMLInputElement | null>(null);
  const createTabRef = useRef<HTMLButtonElement | null>(null);
  const importTabRef = useRef<HTMLButtonElement | null>(null);

  const [mode, setMode] = useState<ModalMode>("create");

  // Catalog state (Create mode)
  const [catalog, setCatalog] = useState<CatalogCategory[]>([]);
  const [catalogLoading, setCatalogLoading] = useState(false);
  const [catalogForbidden, setCatalogForbidden] = useState(false);
  const [catalogError, setCatalogError] = useState<string | null>(null);

  // Create form state
  const [name, setName] = useState("");
  const [serverType, setServerType] = useState<ServerCreateType>("minecraft_java");
  const [categoryId, setCategoryId] = useState("mc_java_servers");
  const [jarType, setJarType] = useState("");
  const [version, setVersion] = useState("");
  const [memMin, setMemMin] = useState("1");
  const [memMax, setMemMax] = useState("2");
  const [port, setPort] = useState("25565");
  const [agreeEula, setAgreeEula] = useState(true);
  const [submitBusy, setSubmitBusy] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);

  // Import 3-step state
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [uploadBusy, setUploadBusy] = useState(false);
  const [archiveName, setArchiveName] = useState<string | null>(null);
  const [archiveSize, setArchiveSize] = useState<number | null>(null);
  const [internalPath, setInternalPath] = useState("");
  const [entries, setEntries] = useState<ImportArchiveEntry[]>([]);
  const [inspectBusy, setInspectBusy] = useState(false);
  const [selectedJar, setSelectedJar] = useState("");
  const [importName, setImportName] = useState("");
  const [importMemMin, setImportMemMin] = useState("1");
  const [importMemMax, setImportMemMax] = useState("2");
  const [importPort, setImportPort] = useState("25565");
  const [importEula, setImportEula] = useState(true);
  const [importBusy, setImportBusy] = useState(false);
  const [importError, setImportError] = useState<string | null>(null);

  const anyBusy = submitBusy || uploadBusy || inspectBusy || importBusy;

  const loadCatalog = useCallback(
    async (signal?: AbortSignal) => {
      setCatalogLoading(true);
      setCatalogError(null);
      setCatalogForbidden(false);
      try {
        const categories = await getServerCatalog(signal);
        if (signal?.aborted) return;
        setCatalog(categories);
        const preferred =
          categories.find((c) => c.id === "mc_java_servers") ?? categories[0];
        if (preferred) {
          setCategoryId(preferred.id);
          const firstType = preferred.types[0];
          setJarType(firstType?.id ?? "");
          setVersion(firstType?.versions[0] ?? "");
        }
      } catch (err) {
        if (signal?.aborted) return;
        if (err instanceof ApiError && err.status === 401) {
          onUnauthorized();
          return;
        }
        if (err instanceof ApiError && err.status === 403) {
          setCatalogForbidden(true);
          return;
        }
        setCatalogError(
          lifecycleErrorMessage(
            err,
            "Não foi possível carregar o catálogo de softwares e versões.",
          ),
        );
      } finally {
        if (!signal?.aborted) setCatalogLoading(false);
      }
    },
    [onUnauthorized],
  );

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open) {
      previousFocusRef.current = document.activeElement as HTMLElement | null;
      setMode("create");
      setName("");
      setServerType("minecraft_java");
      setMemMin("1");
      setMemMax("2");
      setPort("25565");
      setAgreeEula(true);
      setSubmitError(null);
      setSelectedFile(null);
      setArchiveName(null);
      setArchiveSize(null);
      setInternalPath("");
      setEntries([]);
      setSelectedJar("");
      setImportName("");
      setImportMemMin("1");
      setImportMemMax("2");
      setImportPort("25565");
      setImportEula(true);
      setImportError(null);

      if (typeof dialog.showModal === "function") {
        if (!dialog.open) dialog.showModal();
      } else {
        dialog.setAttribute("open", "");
      }
      nameInputRef.current?.focus();

      const controller = new AbortController();
      void loadCatalog(controller.signal);
      return () => controller.abort();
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
  }, [open, loadCatalog]);

  const activeCategory = useMemo(
    () => catalog.find((c) => c.id === categoryId) ?? catalog[0] ?? null,
    [catalog, categoryId],
  );

  const activeJarType = useMemo(
    () =>
      activeCategory?.types.find((t) => t.id === jarType) ??
      activeCategory?.types[0] ??
      null,
    [activeCategory, jarType],
  );

  function handleCategoryChange(nextCatId: string) {
    setCategoryId(nextCatId);
    const cat = catalog.find((c) => c.id === nextCatId);
    const firstType = cat?.types[0];
    setJarType(firstType?.id ?? "");
    setVersion(firstType?.versions[0] ?? "");
  }

  function handleJarTypeChange(nextTypeId: string) {
    setJarType(nextTypeId);
    const t = activeCategory?.types.find((x) => x.id === nextTypeId);
    setVersion(t?.versions[0] ?? "");
  }

  async function handleCreateSubmit(e: React.FormEvent) {
    e.preventDefault();
    setSubmitError(null);

    const nameErr = validateServerName(name);
    if (nameErr) {
      setSubmitError(nameErr);
      return;
    }

    const parsedPort = Number(port.trim());
    if (!Number.isInteger(parsedPort) || parsedPort < 1 || parsedPort > 65535) {
      setSubmitError("Informe uma porta válida entre 1 e 65535.");
      return;
    }

    const parsedMin = Number(memMin.trim());
    const parsedMax = Number(memMax.trim());
    if (
      !Number.isFinite(parsedMin) ||
      !Number.isFinite(parsedMax) ||
      parsedMin <= 0 ||
      parsedMax > 64 ||
      parsedMin > parsedMax
    ) {
      setSubmitError(
        "Informe memória válida em GB (maior que 0, até 64 GB, com mínima menor ou igual à máxima).",
      );
      return;
    }

    if (serverType === "minecraft_java") {
      if (!jarType || !version) {
        setSubmitError(
          "Selecione o software e a versão do Minecraft Java no catálogo.",
        );
        return;
      }
    } else if (!agreeEula) {
      setSubmitError(
        "É obrigatório concordar com o EULA da Mojang para criar um servidor Bedrock.",
      );
      return;
    }

    setSubmitBusy(true);
    try {
      const res = await createServer({
        name: name.trim(),
        server_type: serverType,
        ...(serverType === "minecraft_java"
          ? {
              category: activeCategory?.id ?? categoryId,
              jar_type: jarType,
              version,
              mem_min_gb: parsedMin,
              mem_max_gb: parsedMax,
            }
          : {}),
        port: parsedPort,
        agree_to_eula: agreeEula,
      });
      onCreated({ serverId: res.server_id, name: res.name });
      onClose();
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        onUnauthorized();
        onClose();
        return;
      }
      setSubmitError(
        lifecycleErrorMessage(err, "Não foi possível criar o servidor."),
      );
    } finally {
      setSubmitBusy(false);
    }
  }

  async function loadArchiveEntries(arch: string, pathInZip: string) {
    setInspectBusy(true);
    setImportError(null);
    try {
      const res = await inspectImportArchive(arch, pathInZip);
      setInternalPath(res.internal_path);
      setEntries(res.entries);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        onUnauthorized();
        onClose();
        return;
      }
      setImportError(
        lifecycleErrorMessage(
          err,
          "Não foi possível inspecionar o conteúdo do arquivo .zip.",
        ),
      );
    } finally {
      setInspectBusy(false);
    }
  }

  async function handleUploadZip() {
    if (!selectedFile || uploadBusy) return;
    setImportError(null);
    if (!selectedFile.name.toLowerCase().endsWith(".zip")) {
      setImportError("Selecione um arquivo com extensão .zip.");
      return;
    }
    if (selectedFile.size > MAX_IMPORT_BYTES) {
      setImportError(
        "O arquivo .zip excede o limite máximo permitido para importação (100 MB).",
      );
      return;
    }
    setUploadBusy(true);
    try {
      const uploaded = await uploadImportArchive(selectedFile);
      setArchiveName(uploaded.archive_name);
      setArchiveSize(uploaded.size);
      setSelectedJar("");
      if (!importName.trim()) {
        const baseName = selectedFile.name.replace(/\.zip$/i, "").slice(0, 64);
        if (baseName.length >= 2) setImportName(baseName);
      }
      await loadArchiveEntries(uploaded.archive_name, "");
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        onUnauthorized();
        onClose();
        return;
      }
      setImportError(
        lifecycleErrorMessage(err, "Não foi possível enviar o arquivo .zip."),
      );
    } finally {
      setUploadBusy(false);
    }
  }

  async function handleImportSubmit(e: React.FormEvent) {
    e.preventDefault();
    setImportError(null);

    if (!archiveName) {
      setImportError("Envie um arquivo .zip antes de importar o servidor.");
      return;
    }
    const nameErr = validateServerName(importName);
    if (nameErr) {
      setImportError(nameErr);
      return;
    }
    if (!selectedJar.trim() || !selectedJar.toLowerCase().endsWith(".jar")) {
      setImportError("Selecione um arquivo executável (.jar) dentro do .zip.");
      return;
    }

    const parsedPort = Number(importPort.trim());
    if (!Number.isInteger(parsedPort) || parsedPort < 1 || parsedPort > 65535) {
      setImportError("Informe uma porta válida entre 1 e 65535.");
      return;
    }

    const parsedMin = Number(importMemMin.trim());
    const parsedMax = Number(importMemMax.trim());
    if (
      !Number.isFinite(parsedMin) ||
      !Number.isFinite(parsedMax) ||
      parsedMin <= 0 ||
      parsedMax > 64 ||
      parsedMin > parsedMax
    ) {
      setImportError(
        "Informe memória válida em GB (maior que 0, até 64 GB, com mínima menor ou igual à máxima).",
      );
      return;
    }

    setImportBusy(true);
    try {
      const res = await importServer({
        name: importName.trim(),
        archive_name: archiveName,
        archive_internal_path: internalPath,
        jarfile: selectedJar.trim(),
        mem_min_gb: parsedMin,
        mem_max_gb: parsedMax,
        port: parsedPort,
        agree_to_eula: importEula,
      });
      onCreated({ serverId: res.server_id, name: res.name });
      onClose();
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        onUnauthorized();
        onClose();
        return;
      }
      setImportError(
        lifecycleErrorMessage(err, "Não foi possível importar o servidor."),
      );
    } finally {
      setImportBusy(false);
    }
  }

  if (!open) return null;

  return (
    <dialog
      ref={dialogRef}
      aria-modal="true"
      aria-labelledby="create-server-title"
      onCancel={(e) => {
        e.preventDefault();
        if (!anyBusy) onClose();
      }}
      onClick={(e) => {
        if (e.target === dialogRef.current && !anyBusy) onClose();
      }}
      className="hub-dialog"
    >
      <div className="modal-enter flex max-h-[90dvh] w-[calc(100vw-2rem)] max-w-xl flex-col overflow-hidden rounded-2xl border border-white/10 bg-[#141822] shadow-2xl shadow-black/60">
        {/* Cabeçalho fixo */}
        <div className="flex items-center justify-between gap-3 border-b border-white/[0.07] px-5 py-4">
          <h2
            id="create-server-title"
            className="text-base font-semibold text-zinc-100"
          >
            Novo servidor
          </h2>
          <button
            type="button"
            disabled={anyBusy}
            onClick={onClose}
            aria-label="Fechar"
            className={`btn-press inline-flex min-h-11 min-w-11 items-center justify-center rounded-xl border border-white/10 bg-white/[0.04] text-zinc-300 hover:bg-white/[0.08] disabled:opacity-50 sm:min-h-9 sm:min-w-9 ${FOCUS_RING}`}
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        {/* Seletor de modo */}
        <div className="border-b border-white/[0.07] px-5 py-3">
          <div
            role="tablist"
            aria-label="Modo de criação de servidor"
            className="grid grid-cols-2 gap-1.5 rounded-xl border border-white/[0.07] bg-[#090b0f] p-1"
            onKeyDown={(e) => {
              if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
                e.preventDefault();
                const next: ModalMode = mode === "create" ? "import" : "create";
                setMode(next);
                (next === "create" ? createTabRef : importTabRef).current?.focus();
              }
            }}
          >
            <button
              ref={createTabRef}
              type="button"
              role="tab"
              id="tab-create-mode"
              aria-selected={mode === "create"}
              aria-controls="panel-create-mode"
              tabIndex={mode === "create" ? 0 : -1}
              disabled={anyBusy}
              onClick={() => setMode("create")}
              className={`btn-press inline-flex min-h-11 items-center justify-center gap-2 rounded-lg text-xs font-semibold sm:min-h-9 ${
                mode === "create"
                  ? "bg-emerald-500/15 text-emerald-200 ring-1 ring-emerald-500/35"
                  : "text-zinc-400 hover:text-zinc-200"
              } ${FOCUS_RING}`}
            >
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Criar novo</span>
            </button>
            <button
              ref={importTabRef}
              type="button"
              role="tab"
              id="tab-import-mode"
              aria-selected={mode === "import"}
              aria-controls="panel-import-mode"
              tabIndex={mode === "import" ? 0 : -1}
              disabled={anyBusy}
              onClick={() => setMode("import")}
              className={`btn-press inline-flex min-h-11 items-center justify-center gap-2 rounded-lg text-xs font-semibold sm:min-h-9 ${
                mode === "import"
                  ? "bg-emerald-500/15 text-emerald-200 ring-1 ring-emerald-500/35"
                  : "text-zinc-400 hover:text-zinc-200"
              } ${FOCUS_RING}`}
            >
              <Upload className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Importar</span>
            </button>
          </div>
        </div>

        {/* Corpo rolável */}
        {mode === "create" ? (
          <form
            id="panel-create-mode"
            role="tabpanel"
            aria-labelledby="tab-create-mode"
            onSubmit={(e) => void handleCreateSubmit(e)}
            className="flex min-h-0 flex-1 flex-col"
          >
            <div className="space-y-4 overflow-y-auto px-5 py-4">
              {catalogForbidden && (
                <div
                  role="alert"
                  className="flex items-start gap-2 rounded-xl border border-amber-500/30 bg-amber-500/10 px-3.5 py-2.5 text-xs text-amber-200"
                >
                  <AlertCircle
                    className="mt-0.5 h-4 w-4 shrink-0 text-amber-400"
                    aria-hidden="true"
                  />
                  <span>
                    Sua conta não tem permissão para consultar o catálogo de
                    versões do Crafty Controller. Peça a um superusuário ou use
                    a aba Importar.
                  </span>
                </div>
              )}

              {catalogError && (
                <div
                  role="alert"
                  className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-200"
                >
                  <span>{catalogError}</span>
                  <button
                    type="button"
                    onClick={() => void loadCatalog()}
                    className={`btn-press inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-rose-400/30 bg-rose-500/15 px-2.5 text-xs font-medium text-rose-100 hover:bg-rose-500/25 ${FOCUS_RING}`}
                  >
                    <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Tentar novamente</span>
                  </button>
                </div>
              )}

              {submitError && (
                <div
                  role="alert"
                  className="flex items-start gap-2 rounded-xl border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-200"
                >
                  <AlertCircle
                    className="mt-0.5 h-4 w-4 shrink-0 text-rose-400"
                    aria-hidden="true"
                  />
                  <span>{submitError}</span>
                </div>
              )}

              <div>
                <label htmlFor="create-server-name" className={LABEL_CLS}>
                  Nome do servidor
                </label>
                <input
                  ref={nameInputRef}
                  id="create-server-name"
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  disabled={submitBusy}
                  minLength={2}
                  maxLength={64}
                  autoComplete="off"
                  placeholder="Ex.: Survival Amigos"
                  className={INPUT_CLS}
                />
              </div>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div>
                  <label htmlFor="create-server-type" className={LABEL_CLS}>
                    Edição
                  </label>
                  <select
                    id="create-server-type"
                    value={serverType}
                    onChange={(e) =>
                      setServerType(e.target.value as ServerCreateType)
                    }
                    disabled={submitBusy}
                    className={INPUT_CLS}
                  >
                    <option value="minecraft_java">Minecraft Java</option>
                    <option value="minecraft_bedrock">Minecraft Bedrock</option>
                  </select>
                </div>

                <div>
                  <label htmlFor="create-server-port" className={LABEL_CLS}>
                    Porta do servidor
                  </label>
                  <input
                    id="create-server-port"
                    type="text"
                    inputMode="numeric"
                    value={port}
                    onChange={(e) => setPort(e.target.value)}
                    disabled={submitBusy}
                    placeholder="25565"
                    className={`tabular-nums ${INPUT_CLS}`}
                  />
                </div>
              </div>

              {serverType === "minecraft_java" && (
                <>
                  {catalogLoading ? (
                    <div
                      aria-label="Carregando catálogo de versões"
                      className="grid grid-cols-1 gap-3 sm:grid-cols-2"
                    >
                      <div className="h-10 animate-pulse rounded-xl bg-white/[0.06]" />
                      <div className="h-10 animate-pulse rounded-xl bg-white/[0.06]" />
                    </div>
                  ) : (
                    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                      {catalog.length > 1 && (
                        <div className="sm:col-span-2">
                          <label
                            htmlFor="create-server-category"
                            className={LABEL_CLS}
                          >
                            Categoria
                          </label>
                          <select
                            id="create-server-category"
                            value={activeCategory?.id ?? ""}
                            onChange={(e) => handleCategoryChange(e.target.value)}
                            disabled={submitBusy || catalog.length === 0}
                            className={INPUT_CLS}
                          >
                            {catalog.map((cat) => (
                              <option key={cat.id} value={cat.id}>
                                {cat.name}
                              </option>
                            ))}
                          </select>
                        </div>
                      )}

                      <div>
                        <label
                          htmlFor="create-server-software"
                          className={LABEL_CLS}
                        >
                          Software / Tipo
                        </label>
                        <select
                          id="create-server-software"
                          value={jarType}
                          onChange={(e) => handleJarTypeChange(e.target.value)}
                          disabled={
                            submitBusy ||
                            !activeCategory ||
                            activeCategory.types.length === 0
                          }
                          className={INPUT_CLS}
                        >
                          {(activeCategory?.types ?? []).map((t) => (
                            <option key={t.id} value={t.id}>
                              {t.id}
                            </option>
                          ))}
                        </select>
                      </div>

                      <div>
                        <label
                          htmlFor="create-server-version"
                          className={LABEL_CLS}
                        >
                          Versão do Minecraft
                        </label>
                        <select
                          id="create-server-version"
                          value={version}
                          onChange={(e) => setVersion(e.target.value)}
                          disabled={
                            submitBusy ||
                            !activeJarType ||
                            activeJarType.versions.length === 0
                          }
                          className={`tabular-nums ${INPUT_CLS}`}
                        >
                          {(activeJarType?.versions ?? []).map((v) => (
                            <option key={v} value={v}>
                              {v}
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>
                  )}

                  <div className="grid grid-cols-2 gap-4">
                    <div>
                      <label
                        htmlFor="create-server-mem-min"
                        className={LABEL_CLS}
                      >
                        Memória mínima (GB)
                      </label>
                      <input
                        id="create-server-mem-min"
                        type="text"
                        inputMode="decimal"
                        value={memMin}
                        onChange={(e) => setMemMin(e.target.value)}
                        disabled={submitBusy}
                        className={`tabular-nums ${INPUT_CLS}`}
                      />
                    </div>
                    <div>
                      <label
                        htmlFor="create-server-mem-max"
                        className={LABEL_CLS}
                      >
                        Memória máxima (GB)
                      </label>
                      <input
                        id="create-server-mem-max"
                        type="text"
                        inputMode="decimal"
                        value={memMax}
                        onChange={(e) => setMemMax(e.target.value)}
                        disabled={submitBusy}
                        className={`tabular-nums ${INPUT_CLS}`}
                      />
                    </div>
                  </div>
                </>
              )}

              <label className="inline-flex min-h-11 cursor-pointer items-start gap-2.5 text-xs text-zinc-300">
                <input
                  type="checkbox"
                  checked={agreeEula}
                  onChange={(e) => setAgreeEula(e.target.checked)}
                  disabled={submitBusy}
                  className="mt-0.5 h-4 w-4 rounded border-white/20 bg-[#090b0f] accent-emerald-500"
                />
                <span>
                  Concordo com o EULA da Mojang para iniciar este servidor
                </span>
              </label>
            </div>

            <div className="flex flex-col-reverse gap-2.5 border-t border-white/[0.07] px-5 py-4 sm:flex-row sm:justify-end">
              <button
                type="button"
                disabled={submitBusy}
                onClick={onClose}
                className={`btn-press inline-flex min-h-11 items-center justify-center rounded-xl border border-white/10 bg-white/[0.04] px-4 text-sm font-medium text-zinc-200 hover:bg-white/[0.08] disabled:opacity-50 ${FOCUS_RING}`}
              >
                Cancelar
              </button>
              <button
                type="submit"
                disabled={
                  submitBusy ||
                  (serverType === "minecraft_java" &&
                    (catalogForbidden || catalogLoading))
                }
                className={`btn-press inline-flex min-h-11 items-center justify-center gap-2 rounded-xl bg-emerald-500 px-4 text-sm font-semibold text-zinc-950 hover:bg-emerald-400 disabled:cursor-not-allowed disabled:opacity-45 ${FOCUS_RING}`}
              >
                {submitBusy ? (
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                ) : (
                  <Plus className="h-4 w-4" aria-hidden="true" />
                )}
                <span>{submitBusy ? "Criando servidor…" : "Criar servidor"}</span>
              </button>
            </div>
          </form>
        ) : (
          <form
            id="panel-import-mode"
            role="tabpanel"
            aria-labelledby="tab-import-mode"
            onSubmit={(e) => void handleImportSubmit(e)}
            className="flex min-h-0 flex-1 flex-col"
          >
            <div className="space-y-4 overflow-y-auto px-5 py-4">
              {importError && (
                <div
                  role="alert"
                  className="flex items-start gap-2 rounded-xl border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-200"
                >
                  <AlertCircle
                    className="mt-0.5 h-4 w-4 shrink-0 text-rose-400"
                    aria-hidden="true"
                  />
                  <span>{importError}</span>
                </div>
              )}

              {/* Passo 1: Upload .zip */}
              <div className="rounded-xl border border-white/[0.07] bg-[#090b0f] p-3.5">
                <p className="text-xs font-medium text-zinc-200">
                  1. Arquivo do servidor (.zip, até 100 MB)
                </p>
                <div className="mt-2.5 flex flex-col gap-2 sm:flex-row sm:items-center">
                  <input
                    id="import-zip-file"
                    aria-label="Arquivo .zip do servidor"
                    type="file"
                    accept=".zip,application/zip"
                    disabled={uploadBusy || importBusy}
                    onChange={(e) => setSelectedFile(e.target.files?.[0] ?? null)}
                    className="block w-full text-xs text-zinc-300 file:mr-3 file:rounded-lg file:border file:border-white/10 file:bg-white/[0.06] file:px-3 file:py-2 file:text-xs file:font-medium file:text-zinc-100 hover:file:bg-white/[0.1]"
                  />
                  <button
                    type="button"
                    disabled={!selectedFile || uploadBusy || importBusy}
                    onClick={() => void handleUploadZip()}
                    className={`btn-press inline-flex min-h-11 shrink-0 items-center justify-center gap-1.5 rounded-xl border border-white/10 bg-white/[0.06] px-3.5 text-xs font-medium text-zinc-100 hover:bg-white/[0.1] disabled:opacity-45 sm:min-h-10 ${FOCUS_RING}`}
                  >
                    {uploadBusy ? (
                      <Loader2
                        className="h-3.5 w-3.5 animate-spin"
                        aria-hidden="true"
                      />
                    ) : (
                      <Upload className="h-3.5 w-3.5" aria-hidden="true" />
                    )}
                    <span>{uploadBusy ? "Enviando…" : "Enviar .zip"}</span>
                  </button>
                </div>
                {archiveName && (
                  <p className="mt-2 flex items-center gap-1.5 text-xs text-emerald-300">
                    <FileArchive className="h-3.5 w-3.5" aria-hidden="true" />
                    <span className="font-mono">{archiveName}</span>
                    {archiveSize !== null && (
                      <span className="text-zinc-400 tabular-nums">
                        ({(archiveSize / (1024 * 1024)).toFixed(1)} MB)
                      </span>
                    )}
                  </p>
                )}
              </div>

              {/* Passo 2: Inspecionar e escolher .jar */}
              {archiveName && (
                <div className="rounded-xl border border-white/[0.07] bg-[#090b0f] p-3.5">
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-xs font-medium text-zinc-200">
                      2. Selecione o executável (.jar) dentro do arquivo
                    </p>
                    {internalPath && (
                      <button
                        type="button"
                        disabled={inspectBusy || importBusy}
                        onClick={() =>
                          void loadArchiveEntries(
                            archiveName,
                            parentArchivePath(internalPath),
                          )
                        }
                        className={`btn-press inline-flex min-h-9 items-center gap-1 rounded-lg border border-white/10 px-2.5 text-xs text-zinc-300 hover:bg-white/[0.06] ${FOCUS_RING}`}
                      >
                        <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>Voltar</span>
                      </button>
                    )}
                  </div>
                  <p className="mt-1 font-mono text-[11px] text-zinc-400">
                    Pasta atual: /{internalPath}
                  </p>

                  {inspectBusy ? (
                    <div className="mt-2.5 space-y-2">
                      <div className="h-9 animate-pulse rounded-lg bg-white/[0.05]" />
                      <div className="h-9 animate-pulse rounded-lg bg-white/[0.05]" />
                    </div>
                  ) : entries.length === 0 ? (
                    <p className="mt-2.5 text-xs text-zinc-400">
                      Nenhuma pasta ou arquivo encontrado neste diretório.
                    </p>
                  ) : (
                    <ul className="mt-2.5 max-h-40 divide-y divide-white/[0.06] overflow-y-auto rounded-lg border border-white/[0.07]">
                      {entries.map((entry) => {
                        const isJar =
                          !entry.is_dir &&
                          entry.name.toLowerCase().endsWith(".jar");
                        const chosen = selectedJar === entry.path;
                        return (
                          <li key={entry.path}>
                            <button
                              type="button"
                              disabled={importBusy || (!entry.is_dir && !isJar)}
                              onClick={() => {
                                if (entry.is_dir) {
                                  void loadArchiveEntries(archiveName, entry.path);
                                } else if (isJar) {
                                  setSelectedJar(entry.path);
                                }
                              }}
                              className={`flex min-h-10 w-full items-center gap-2 px-3 py-2 text-left text-xs ${
                                chosen
                                  ? "bg-emerald-500/15 font-medium text-emerald-200"
                                  : entry.is_dir || isJar
                                    ? "text-zinc-200 hover:bg-white/[0.04]"
                                    : "cursor-not-allowed text-zinc-500"
                              } ${FOCUS_RING}`}
                            >
                              {entry.is_dir ? (
                                <Folder
                                  className="h-3.5 w-3.5 shrink-0 text-zinc-400"
                                  aria-hidden="true"
                                />
                              ) : (
                                <FileCode2
                                  className="h-3.5 w-3.5 shrink-0 text-zinc-400"
                                  aria-hidden="true"
                                />
                              )}
                              <span className="truncate font-mono">
                                {entry.name}
                              </span>
                            </button>
                          </li>
                        );
                      })}
                    </ul>
                  )}

                  {selectedJar && (
                    <p className="mt-2 text-xs text-emerald-300">
                      Executável selecionado:{" "}
                      <code className="font-mono">{selectedJar}</code>
                    </p>
                  )}
                </div>
              )}

              {/* Passo 3: Dados do servidor importado */}
              <div>
                <label htmlFor="import-server-name" className={LABEL_CLS}>
                  3. Nome do servidor
                </label>
                <input
                  id="import-server-name"
                  type="text"
                  value={importName}
                  onChange={(e) => setImportName(e.target.value)}
                  disabled={importBusy}
                  minLength={2}
                  maxLength={64}
                  autoComplete="off"
                  placeholder="Ex.: Mundo Importado"
                  className={INPUT_CLS}
                />
              </div>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
                <div>
                  <label htmlFor="import-server-port" className={LABEL_CLS}>
                    Porta
                  </label>
                  <input
                    id="import-server-port"
                    type="text"
                    inputMode="numeric"
                    value={importPort}
                    onChange={(e) => setImportPort(e.target.value)}
                    disabled={importBusy}
                    className={`tabular-nums ${INPUT_CLS}`}
                  />
                </div>
                <div>
                  <label htmlFor="import-server-mem-min" className={LABEL_CLS}>
                    RAM mín. (GB)
                  </label>
                  <input
                    id="import-server-mem-min"
                    type="text"
                    inputMode="decimal"
                    value={importMemMin}
                    onChange={(e) => setImportMemMin(e.target.value)}
                    disabled={importBusy}
                    className={`tabular-nums ${INPUT_CLS}`}
                  />
                </div>
                <div>
                  <label htmlFor="import-server-mem-max" className={LABEL_CLS}>
                    RAM máx. (GB)
                  </label>
                  <input
                    id="import-server-mem-max"
                    type="text"
                    inputMode="decimal"
                    value={importMemMax}
                    onChange={(e) => setImportMemMax(e.target.value)}
                    disabled={importBusy}
                    className={`tabular-nums ${INPUT_CLS}`}
                  />
                </div>
              </div>

              <label className="inline-flex min-h-11 cursor-pointer items-start gap-2.5 text-xs text-zinc-300">
                <input
                  type="checkbox"
                  checked={importEula}
                  onChange={(e) => setImportEula(e.target.checked)}
                  disabled={importBusy}
                  className="mt-0.5 h-4 w-4 rounded border-white/20 bg-[#090b0f] accent-emerald-500"
                />
                <span>
                  Concordo com o EULA da Mojang para iniciar este servidor
                </span>
              </label>
            </div>

            <div className="flex flex-col-reverse gap-2.5 border-t border-white/[0.07] px-5 py-4 sm:flex-row sm:justify-end">
              <button
                type="button"
                disabled={anyBusy}
                onClick={onClose}
                className={`btn-press inline-flex min-h-11 items-center justify-center rounded-xl border border-white/10 bg-white/[0.04] px-4 text-sm font-medium text-zinc-200 hover:bg-white/[0.08] disabled:opacity-50 ${FOCUS_RING}`}
              >
                Cancelar
              </button>
              <button
                type="submit"
                disabled={importBusy || !archiveName || !selectedJar}
                className={`btn-press inline-flex min-h-11 items-center justify-center gap-2 rounded-xl bg-emerald-500 px-4 text-sm font-semibold text-zinc-950 hover:bg-emerald-400 disabled:cursor-not-allowed disabled:opacity-45 ${FOCUS_RING}`}
              >
                {importBusy ? (
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                ) : (
                  <Upload className="h-4 w-4" aria-hidden="true" />
                )}
                <span>
                  {importBusy ? "Importando…" : "Importar servidor"}
                </span>
              </button>
            </div>
          </form>
        )}
      </div>
    </dialog>
  );
}
