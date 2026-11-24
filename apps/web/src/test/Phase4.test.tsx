import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import {
  buildBackupFileItem,
  parseBackupFilenameDate,
  sortBackupFilesDesc,
} from "../api/backups";
import type { BackupConfig } from "../api/types";

class StubWebSocket {
  static CONNECTING = 0;
  static OPEN = 1;
  static CLOSING = 2;
  static CLOSED = 3;
  readyState = StubWebSocket.OPEN;
  onopen: (() => void) | null = null;
  onmessage: ((ev: { data: string }) => void) | null = null;
  onerror: (() => void) | null = null;
  onclose: ((ev: { code: number; reason: string }) => void) | null = null;
  constructor(_url: string) {
    queueMicrotask(() => this.onopen?.());
  }
  send() {}
  close() {
    this.readyState = StubWebSocket.CLOSED;
  }
}

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const DEFAULT_CFG: BackupConfig = {
  backup_id: "11111111-1111-1111-1111-111111111111",
  backup_name: "Backup Diário",
  backup_type: "zip_vault",
  max_backups: 5,
  compress: true,
  shutdown: false,
  before: "",
  after: "",
  excluded_dirs: ["logs"],
  default: true,
  enabled: true,
};

const SNAPSHOT_CFG: BackupConfig = {
  backup_id: "22222222-2222-2222-2222-222222222222",
  backup_name: "Snapshot Horário",
  backup_type: "snapshot",
  max_backups: 10,
  compress: false,
  shutdown: false,
  before: "",
  after: "",
  excluded_dirs: [],
  default: false,
  enabled: true,
};

interface MockOptions {
  configsByServer?: Record<string, BackupConfig[]>;
  filesByBackup?: Record<string, { backup_type: "zip_vault" | "snapshot"; files: { name: string; size: string | null }[] }>;
  backupsListStatus?: number;
  runStatus?: number;
  restoreStatus?: number;
  restoreDetail?: string;
  createStatus?: number;
  createDetail?: string;
  deleteFileStatus?: number;
}

function installFetchMock(opts: MockOptions = {}) {
  const calls: { url: string; method: string; headers: Headers; body: string | null }[] = [];
  const configsByServer: Record<string, BackupConfig[]> = opts.configsByServer ?? {
    "srv-1": [DEFAULT_CFG, SNAPSHOT_CFG],
    "srv-2": [DEFAULT_CFG],
  };
  const filesByBackup = opts.filesByBackup ?? {
    [DEFAULT_CFG.backup_id]: {
      backup_type: "zip_vault" as const,
      files: [
        { name: "2026-11-20_14-15-00.zip", size: "395.4 MB" },
        { name: "2026-11-23_22-00-00.zip", size: "412.8 MB" },
      ],
    },
    [SNAPSHOT_CFG.backup_id]: {
      backup_type: "snapshot" as const,
      files: [{ name: "2026-11-22-10-30-00.manifest", size: "12.0 MB" }],
    },
  };

  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input.toString();
    const method = (init?.method ?? "GET").toUpperCase();
    const headers = new Headers(init?.headers);
    const body = typeof init?.body === "string" ? init.body : null;
    calls.push({ url, method, headers, body });

    if (url.endsWith("/api/health")) {
      return jsonResponse({ status: "ok", crafty_connected: true });
    }
    if (url.endsWith("/api/auth/me")) {
      return jsonResponse({
        authenticated: true,
        user: { username: "admin", user_id: 1, roles: ["admin"], permissions: [], superuser: true },
      });
    }
    if (url.endsWith("/api/servers")) {
      return jsonResponse({
        servers: [
          { server_id: "srv-1", server_name: "Survival Principal", type: "Paper", running: true, version: "1.21.4", server_port: 25565 },
          { server_id: "srv-2", server_name: "Criativo Lab", type: "Paper", running: false, version: "1.21.4", server_port: 25566 },
        ],
      });
    }
    if (/\/api\/servers\/srv-[12]$/.test(url)) {
      const id = url.endsWith("srv-2") ? "srv-2" : "srv-1";
      return jsonResponse({
        server: {
          server_id: id,
          server_name: id === "srv-1" ? "Survival Principal" : "Criativo Lab",
          running: id === "srv-1",
          cpu: 12.5,
          mem: "2.1 GB / 8 GB",
          mem_percent: 26.2,
          online: id === "srv-1" ? 2 : 0,
          max: 20,
          players: id === "srv-1" ? ["Alex", "Steve"] : [],
        },
      });
    }
    if (/\/api\/servers\/srv-[12]\/history/.test(url)) {
      return jsonResponse({ history: [] });
    }
    if (/\/api\/servers\/srv-[12]\/logs/.test(url)) {
      return jsonResponse({ logs: [] });
    }
    if (/\/api\/servers\/srv-1\/files\?/.test(url) && method === "GET") {
      return jsonResponse({
        path: "",
        entries: [
          { name: "ops.json", path: "ops.json", is_dir: false, size: "120 B", modified: "2026-11-23", can_open: true, mime: "application/json" },
        ],
      });
    }
    if (/\/api\/servers\/srv-1\/files\/content/.test(url) && method === "GET") {
      return jsonResponse({ path: "ops.json", content: "[]", attributes: { modified_epoch: 100 } });
    }

    // Backups endpoints
    const listMatch = url.match(/\/api\/servers\/(srv-[12])\/backups$/);
    if (listMatch && method === "GET") {
      if (opts.backupsListStatus && opts.backupsListStatus !== 200) {
        return jsonResponse({ detail: "Sem permissão para backups" }, opts.backupsListStatus);
      }
      return jsonResponse({ server_id: listMatch[1], backups: configsByServer[listMatch[1]] ?? [] });
    }
    if (listMatch && method === "POST") {
      if (opts.createStatus && opts.createStatus !== 201) {
        return jsonResponse({ detail: opts.createDetail ?? "NO_BACKUP_LOCATION" }, opts.createStatus);
      }
      const parsed = JSON.parse(body ?? "{}");
      const created: BackupConfig = {
        ...SNAPSHOT_CFG,
        backup_id: "33333333-3333-3333-3333-333333333333",
        backup_name: parsed.backup_name,
        backup_type: parsed.backup_type ?? "zip_vault",
        max_backups: parsed.max_backups ?? 5,
        default: false,
      };
      configsByServer[listMatch[1]] = [...(configsByServer[listMatch[1]] ?? []), created];
      return jsonResponse({ status: "ok", server_id: listMatch[1], backup: created }, 201);
    }

    const filesMatch = url.match(/\/api\/servers\/(srv-[12])\/backups\/([^/]+)\/files(?:\?file=(.+))?$/);
    if (filesMatch && method === "GET") {
      const bid = decodeURIComponent(filesMatch[2]);
      const data = filesByBackup[bid] ?? { backup_type: "zip_vault", files: [] };
      return jsonResponse({ server_id: filesMatch[1], backup_id: bid, ...data });
    }
    if (filesMatch && method === "DELETE") {
      if (opts.deleteFileStatus && opts.deleteFileStatus !== 200) {
        return jsonResponse({ detail: "Sem permissão para excluir" }, opts.deleteFileStatus);
      }
      const bid = decodeURIComponent(filesMatch[2]);
      const fname = decodeURIComponent(filesMatch[3] ?? "");
      if (filesByBackup[bid]) {
        filesByBackup[bid].files = filesByBackup[bid].files.filter((f) => f.name !== fname);
      }
      return jsonResponse({ status: "ok", server_id: filesMatch[1], backup_id: bid, file: fname });
    }

    const runMatch = url.match(/\/api\/servers\/(srv-[12])\/backups\/([^/]+)\/run$/);
    if (runMatch && method === "POST") {
      if (opts.runStatus && opts.runStatus !== 202) {
        return jsonResponse({ detail: "Erro ao iniciar backup" }, opts.runStatus);
      }
      return jsonResponse(
        {
          status: "accepted",
          server_id: runMatch[1],
          backup_id: decodeURIComponent(runMatch[2]),
          message: "Backup solicitado ao Crafty Controller.",
        },
        202,
      );
    }

    const restoreMatch = url.match(/\/api\/servers\/(srv-[12])\/backups\/([^/]+)\/restore$/);
    if (restoreMatch && method === "POST") {
      if (opts.restoreStatus && opts.restoreStatus !== 202) {
        return jsonResponse(
          { detail: opts.restoreDetail ?? "Falha ao restaurar no Crafty" },
          opts.restoreStatus,
        );
      }
      return jsonResponse(
        {
          status: "accepted",
          server_id: restoreMatch[1],
          backup_id: decodeURIComponent(restoreMatch[2]),
          message:
            "Solicitação de restauração aceita pelo Crafty. Acompanhe o status e os logs do servidor.",
        },
        202,
      );
    }

    return jsonResponse({ detail: `Unhandled ${method} ${url}` }, 404);
  });

  vi.stubGlobal("fetch", fetchMock);
  return { fetchMock, calls };
}

beforeEach(() => {
  vi.stubGlobal("WebSocket", StubWebSocket);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("Utilitários de Backups (F2-04)", () => {
  it("deriva data/hora de nomes zip_vault e snapshot e ordena mais recente primeiro", () => {
    const z = parseBackupFilenameDate("2026-11-23_22-00-00.zip");
    const s = parseBackupFilenameDate("2026-11-22-10-30-00.manifest");
    const invalid = parseBackupFilenameDate("backup_custom.zip");

    expect(z?.formattedDate).toBe("23/11/2026 22:00");
    expect(s?.formattedDate).toBe("22/11/2026 10:30");
    expect(invalid).toBeNull();

    const ordered = sortBackupFilesDesc([
      buildBackupFileItem({ name: "2026-11-20_14-15-00.zip", size: "100 MB" }, DEFAULT_CFG),
      buildBackupFileItem({ name: "2026-11-23_22-00-00.zip", size: "200 MB" }, DEFAULT_CFG),
      buildBackupFileItem({ name: "backup_custom.zip", size: "50 MB" }, DEFAULT_CFG),
    ]);
    expect(ordered.map((x) => x.name)).toEqual([
      "2026-11-23_22-00-00.zip",
      "2026-11-20_14-15-00.zip",
      "backup_custom.zip",
    ]);
  });
});

describe("Aba Backups (F2-04) e acessibilidade/UX (A-01..A-05)", () => {
  it("lista backups ordenados, habilita download só para zip_vault e desabilita para snapshot", async () => {
    installFetchMock();
    const user = userEvent.setup();
    render(<App />);

    const backupsTab = await screen.findByRole("tab", { name: /Backups/ });
    expect(backupsTab).toHaveAttribute("aria-controls", "panel-backups");
    await user.click(backupsTab);

    const panel = screen.getByRole("tabpanel");
    expect(panel).toHaveAttribute("id", "panel-backups");

    await waitFor(() => {
      expect(screen.getAllByText("2026-11-23_22-00-00.zip").length).toBeGreaterThan(0);
    });

    // Download permitido em zip_vault
    const zipLinks = screen.getAllByRole("link", {
      name: "Baixar backup 2026-11-23_22-00-00.zip",
    });
    expect(zipLinks[0]).toHaveAttribute(
      "href",
      expect.stringContaining("/api/servers/srv-1/backups/11111111-1111-1111-1111-111111111111/download?file=2026-11-23_22-00-00.zip"),
    );

    // Download desabilitado em snapshot
    const snapButtons = screen.getAllByRole("button", {
      name: "Download indisponível para snapshot 2026-11-22-10-30-00.manifest",
    });
    expect(snapButtons[0]).toBeDisabled();
  });

  it("POST /run retorna 202 com trava isolada por server_id (servidor B continua livre)", async () => {
    const { calls } = installFetchMock();
    const user = userEvent.setup();
    render(<App />);

    await user.click(await screen.findByRole("tab", { name: /Backups/ }));
    await waitFor(() => {
      expect(screen.getAllByText("2026-11-23_22-00-00.zip").length).toBeGreaterThan(0);
    });

    await user.click(screen.getByRole("button", { name: "Criar backup" }));

    await waitFor(() => {
      expect(screen.getByText(/Backup em andamento no Crafty/)).toBeInTheDocument();
    });

    const runCall = calls.find((c) => c.url.endsWith("/run") && c.method === "POST");
    expect(runCall?.headers.get("X-Requested-With")).toBe("MinecraftHub");
    expect(screen.getByRole("button", { name: "Criando backup…" })).toBeDisabled();

    // Alternar para servidor B: deve estar 100% livre (sem trava)
    await user.click(screen.getByRole("button", { name: /Criativo Lab/i }));

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Criar backup" })).toBeEnabled();
    });
  });

  it("Restauração Nível 3 exige nome exato, envia in_place:true + confirm:true e nunca anuncia sucesso só pelo 202", async () => {
    const { calls } = installFetchMock();
    const user = userEvent.setup();
    render(<App />);

    await user.click(await screen.findByRole("tab", { name: /Backups/ }));
    await waitFor(() => {
      expect(screen.getAllByText("2026-11-23_22-00-00.zip").length).toBeGreaterThan(0);
    });

    const restoreBtns = screen.getAllByRole("button", { name: "Restaurar" });
    await user.click(restoreBtns[0]);

    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText(/Restaurar backup em Survival Principal/)).toBeInTheDocument();
    const confirmBtn = within(dialog).getByRole("button", { name: "Restaurar backup" });
    expect(confirmBtn).toBeDisabled();

    const input = within(dialog).getByLabelText("Digite o nome exato do servidor para confirmar");
    await user.type(input, "Nome Errado");
    expect(confirmBtn).toBeDisabled();

    await user.clear(input);
    await user.type(input, "Survival Principal");
    expect(confirmBtn).toBeEnabled();

    await user.click(confirmBtn);

    await waitFor(() => {
      expect(screen.getByText(/Restauração solicitada/)).toBeInTheDocument();
    });
    expect(screen.queryByText(/restaurado com sucesso/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/restauração concluída/i)).not.toBeInTheDocument();

    const restoreCall = calls.find((c) => c.url.endsWith("/restore") && c.method === "POST");
    expect(restoreCall?.headers.get("X-Requested-With")).toBe("MinecraftHub");
    expect(JSON.parse(restoreCall?.body ?? "{}")).toEqual({
      filename: "2026-11-23_22-00-00.zip",
      in_place: true,
      confirm: true,
    });
  });

  it("erro 403/502 na restauração exibe alerta honesto sem deslogar", async () => {
    installFetchMock({ restoreStatus: 403, restoreDetail: "Permissão negada no Crafty" });
    const user = userEvent.setup();
    render(<App />);

    await user.click(await screen.findByRole("tab", { name: /Backups/ }));
    await waitFor(() => {
      expect(screen.getAllByText("2026-11-23_22-00-00.zip").length).toBeGreaterThan(0);
    });

    await user.click(screen.getAllByRole("button", { name: "Restaurar" })[0]);
    const dialog = screen.getByRole("dialog");
    await user.type(
      within(dialog).getByLabelText("Digite o nome exato do servidor para confirmar"),
      "Survival Principal",
    );
    await user.click(within(dialog).getByRole("button", { name: "Restaurar backup" }));

    await waitFor(() => {
      expect(within(dialog).getByRole("alert")).toHaveTextContent(
        "A restauração falhou e o servidor não foi marcado como recuperado",
      );
    });
    // Continua logado
    expect(screen.getByRole("heading", { name: "Survival Principal" })).toBeInTheDocument();
  });

  it("403 na listagem de backups exibe estado restrito sem deslogar", async () => {
    installFetchMock({ backupsListStatus: 403 });
    const user = userEvent.setup();
    render(<App />);

    await user.click(await screen.findByRole("tab", { name: /Backups/ }));
    await waitFor(() => {
      expect(
        screen.getByText("Você não tem permissão para acessar os backups deste servidor."),
      ).toBeInTheDocument();
    });
    expect(screen.getByRole("heading", { name: "Survival Principal" })).toBeInTheDocument();
  });

  it("config default:true bloqueia exclusão e 409 NO_BACKUP_LOCATION exibe mensagem amigável", async () => {
    installFetchMock({ createStatus: 409, createDetail: "NO_BACKUP_LOCATION" });
    const user = userEvent.setup();
    render(<App />);

    await user.click(await screen.findByRole("tab", { name: /Backups/ }));
    await waitFor(() => {
      expect(screen.getAllByText("2026-11-23_22-00-00.zip").length).toBeGreaterThan(0);
    });

    await user.click(screen.getByRole("button", { name: "Configurar" }));
    expect(
      screen.getByRole("button", { name: "Configuração padrão (não excluível)" }),
    ).toBeDisabled();

    await user.click(screen.getByRole("button", { name: "Nova configuração" }));
    await user.type(screen.getByLabelText("Nome da configuração"), "Backup Extra");
    await user.click(screen.getByRole("button", { name: "Criar configuração" }));

    await waitFor(() => {
      expect(
        screen.getByText(/O Crafty ainda não definiu um diretório de backup/),
      ).toBeInTheDocument();
    });
  });

  it("A-05: setas do teclado navegam pelas abas do ServerPanel incluindo Backups", async () => {
    installFetchMock();
    render(<App />);

    const dashTab = await screen.findByRole("tab", { name: /Dashboard/ });
    dashTab.focus();
    fireEvent.keyDown(dashTab, { key: "ArrowRight" });
    expect(screen.getByRole("tab", { name: /Console ao vivo/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    fireEvent.keyDown(screen.getByRole("tab", { name: /Console ao vivo/ }), {
      key: "ArrowRight",
    });
    expect(screen.getByRole("tab", { name: /Arquivos/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    fireEvent.keyDown(screen.getByRole("tab", { name: /Arquivos/ }), {
      key: "ArrowRight",
    });
    expect(screen.getByRole("tab", { name: /Backups/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });

  it("A-03: FilesView usa <dialog> acessível ao descartar alterações sem chamar window.confirm", async () => {
    installFetchMock();
    const confirmSpy = vi.spyOn(window, "confirm");
    const user = userEvent.setup();
    render(<App />);

    await user.click(await screen.findByRole("tab", { name: /Arquivos/ }));
    await user.click(await screen.findByRole("button", { name: "Editar ops.json" }));
    const textarea = await screen.findByLabelText("Conteúdo de ops.json");
    await user.type(textarea, " alterado");

    await user.click(screen.getByRole("button", { name: "Fechar editor" }));
    expect(confirmSpy).not.toHaveBeenCalled();
    expect(screen.getByText("Descartar alterações não salvas")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Continuar editando" }));
    expect(screen.getByLabelText("Conteúdo de ops.json")).toBeInTheDocument();
  });

  it("excluir arquivo de backup abre <dialog> com foco em Cancelar e envia DELETE com CSRF", async () => {
    const { calls } = installFetchMock();
    const user = userEvent.setup();
    render(<App />);

    await user.click(await screen.findByRole("tab", { name: /Backups/ }));
    await waitFor(() => {
      expect(screen.getAllByText("2026-11-23_22-00-00.zip").length).toBeGreaterThan(0);
    });

    await user.click(
      screen.getAllByRole("button", {
        name: "Excluir backup 2026-11-23_22-00-00.zip",
      })[0],
    );
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByRole("button", { name: "Cancelar" })).toHaveFocus();
    await user.click(within(dialog).getByRole("button", { name: "Excluir backup" }));

    await waitFor(() => {
      expect(
        screen.getByText("Backup 2026-11-23_22-00-00.zip excluído com sucesso."),
      ).toBeInTheDocument();
    });
    const delCall = calls.find(
      (c) => c.method === "DELETE" && c.url.includes("/files?file=2026-11-23_22-00-00.zip"),
    );
    expect(delCall?.headers.get("X-Requested-With")).toBe("MinecraftHub");
  });

  it("401 na listagem de backups encerra a sessão e volta para tela de login", async () => {
    installFetchMock({ backupsListStatus: 401 });
    const user = userEvent.setup();
    render(<App />);

    await user.click(await screen.findByRole("tab", { name: /Backups/ }));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Entrar no painel" })).toBeInTheDocument();
    });
  });
});
