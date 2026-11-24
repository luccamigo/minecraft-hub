import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "../App";
import { validateServerName } from "../api/servers";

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

interface MockOpts {
  initialServers?: {
    server_id: string;
    server_name: string;
    type: string;
    running: boolean;
    version: string;
    server_port: number;
  }[];
  catalogStatus?: number;
  uploadStatus?: number;
  uploadDetail?: string;
  cloneStatus?: number;
  cloneDetail?: string;
  deleteStatus?: number;
  deleteDetail?: string;
}

function installFetchMock(opts: MockOpts = {}) {
  const calls: { url: string; method: string; headers: Headers; body: unknown }[] = [];
  let servers = opts.initialServers
    ? [...opts.initialServers]
    : [
        {
          server_id: "srv-1",
          server_name: "Survival Principal",
          type: "Paper",
          running: true,
          version: "1.21.4",
          server_port: 25565,
        },
        {
          server_id: "srv-2",
          server_name: "Criativo Lab",
          type: "Paper",
          running: false,
          version: "1.21.4",
          server_port: 25566,
        },
      ];

  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input.toString();
    const method = (init?.method ?? "GET").toUpperCase();
    const headers = new Headers(init?.headers);
    calls.push({ url, method, headers, body: init?.body ?? null });

    if (url.endsWith("/api/health")) {
      return jsonResponse({ status: "ok", crafty_connected: true });
    }
    if (url.endsWith("/api/auth/me")) {
      return jsonResponse({
        authenticated: true,
        user: { username: "admin", user_id: 1, roles: ["admin"], permissions: [], superuser: true },
      });
    }
    if (url.endsWith("/api/servers") && method === "GET") {
      return jsonResponse({ servers });
    }
    if (url.endsWith("/api/servers/catalog") && method === "GET") {
      if (opts.catalogStatus && opts.catalogStatus !== 200) {
        return jsonResponse({ detail: "Somente superusuários acessam o catálogo" }, opts.catalogStatus);
      }
      return jsonResponse({
        categories: [
          {
            id: "mc_java_servers",
            name: "Minecraft Java",
            types: [
              { id: "paper", versions: ["1.21.4", "1.21.1"] },
              { id: "vanilla", versions: ["1.21.4"] },
            ],
          },
        ],
      });
    }
    if (url.endsWith("/api/servers") && method === "POST") {
      const parsed = JSON.parse(String(init?.body ?? "{}"));
      const created = {
        server_id: "srv-new",
        server_name: parsed.name,
        type: parsed.jar_type ?? "Bedrock",
        running: false,
        version: parsed.version ?? "latest",
        server_port: parsed.port ?? 25565,
      };
      servers = [...servers, created];
      return jsonResponse(
        { status: "ok", server_id: created.server_id, name: created.server_name, server_type: parsed.server_type },
        201,
      );
    }
    if (url.includes("/api/servers/import/upload") && method === "POST") {
      if (opts.uploadStatus && opts.uploadStatus !== 200) {
        return jsonResponse({ detail: opts.uploadDetail ?? "INVALID_ZIP" }, opts.uploadStatus);
      }
      return jsonResponse({ status: "ok", archive_name: "pack.zip", size: 2048 }, 200);
    }
    if (url.endsWith("/api/servers/import/inspect") && method === "POST") {
      const parsed = JSON.parse(String(init?.body ?? "{}"));
      if (parsed.internal_path === "subdir") {
        return jsonResponse({
          archive_name: parsed.archive_name,
          internal_path: "subdir",
          entries: [
            { name: "paper.jar", path: "subdir/paper.jar", is_dir: false },
            { name: "readme.txt", path: "subdir/readme.txt", is_dir: false },
          ],
        });
      }
      return jsonResponse({
        archive_name: parsed.archive_name,
        internal_path: "",
        entries: [{ name: "subdir", path: "subdir", is_dir: true }],
      });
    }
    if (url.endsWith("/api/servers/import") && method === "POST") {
      const parsed = JSON.parse(String(init?.body ?? "{}"));
      const created = {
        server_id: "srv-zip",
        server_name: parsed.name,
        type: "Importado",
        running: false,
        version: "custom",
        server_port: parsed.port ?? 25565,
      };
      servers = [...servers, created];
      return jsonResponse(
        { status: "ok", server_id: created.server_id, name: created.server_name, archive_name: parsed.archive_name },
        201,
      );
    }

    const cloneMatch = url.match(/\/api\/servers\/([^/]+)\/clone$/);
    if (cloneMatch && method === "POST") {
      if (opts.cloneStatus && opts.cloneStatus !== 201) {
        return jsonResponse({ detail: opts.cloneDetail ?? "Pare o servidor antes de clonar." }, opts.cloneStatus);
      }
      const src = servers.find((s) => s.server_id === cloneMatch[1]);
      const cloned = {
        server_id: "srv-clone",
        server_name: `${src?.server_name ?? "Servidor"} (Copy)`,
        type: src?.type ?? "Paper",
        running: false,
        version: src?.version ?? "1.21.4",
        server_port: src?.server_port ?? 25566,
      };
      servers = [...servers, cloned];
      return jsonResponse({ status: "ok", source_server_id: cloneMatch[1], new_server_id: cloned.server_id }, 201);
    }

    const delMatch = url.match(/\/api\/servers\/([^/]+)$/);
    if (delMatch && method === "DELETE") {
      if (opts.deleteStatus && opts.deleteStatus !== 200) {
        return jsonResponse({ detail: opts.deleteDetail ?? "SERVER_NOT_DELETED" }, opts.deleteStatus);
      }
      const parsed = JSON.parse(String(init?.body ?? "{}"));
      servers = servers.filter((s) => s.server_id !== delMatch[1]);
      return jsonResponse({ status: "ok", server_id: delMatch[1], removed_files: Boolean(parsed.remove_files) }, 200);
    }

    const detailMatch = url.match(/\/api\/servers\/([^/]+)$/);
    if (detailMatch && method === "GET") {
      const srv = servers.find((s) => s.server_id === detailMatch[1]) ?? servers[0];
      return jsonResponse({
        server: {
          server_id: srv.server_id,
          server_name: srv.server_name,
          running: srv.running,
          cpu: srv.running ? 10.2 : 0,
          mem: "1.5 GB / 8 GB",
          mem_percent: 18.7,
          online: srv.running ? 2 : 0,
          max: 20,
          players: srv.running ? ["Alex", "Steve"] : [],
          server_port: srv.server_port,
        },
      });
    }
    if (/\/api\/servers\/[^/]+\/history/.test(url)) return jsonResponse({ history: [] });
    if (/\/api\/servers\/[^/]+\/logs/.test(url)) return jsonResponse({ logs: [] });
    if (/\/api\/servers\/[^/]+\/files\/content/.test(url)) {
      return jsonResponse({ path: "server.properties", content: "max-players=20\n", attributes: { modified_epoch: 1 } });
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

describe("F2-05 — Criação, Importação .zip, Clonagem e Remoção de Servidores", () => {
  it("valida nome do servidor (2..64 chars, sem /, \\ ou #)", () => {
    expect(validateServerName("A")).toMatch(/entre 2 e 64/);
    expect(validateServerName("foo/bar")).toMatch(/não pode conter/);
    expect(validateServerName("foo#bar")).toMatch(/não pode conter/);
    expect(validateServerName("Survival Amigos")).toBeNull();
  });

  it("cria novo servidor Java pelo modal, envia CSRF e oferece Abrir servidor sem roubar foco", async () => {
    const { calls } = installFetchMock();
    const user = userEvent.setup();
    render(<App />);

    await screen.findByRole("heading", { name: "Survival Principal" });
    await user.click(screen.getByRole("button", { name: "Novo servidor" }));

    const dialog = screen.getByRole("dialog");
    await waitFor(() => {
      expect(within(dialog).getByLabelText("Software / Tipo")).toHaveValue("paper");
    });

    await user.type(within(dialog).getByLabelText("Nome do servidor"), "Survival Novo");
    await user.click(within(dialog).getByRole("button", { name: "Criar servidor" }));

    await waitFor(() => {
      expect(screen.getByText("Servidor Survival Novo criado.")).toBeInTheDocument();
    });

    const createCall = calls.find((c) => c.url.endsWith("/api/servers") && c.method === "POST");
    expect(createCall?.headers.get("X-Requested-With")).toBe("MinecraftHub");
    expect(JSON.parse(String(createCall?.body))).toMatchObject({
      name: "Survival Novo",
      server_type: "minecraft_java",
      category: "mc_java_servers",
      jar_type: "paper",
      version: "1.21.4",
      port: 25565,
      agree_to_eula: true,
    });

    // Não roubou o foco automaticamente
    expect(screen.getByRole("heading", { name: "Survival Principal" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Abrir servidor" }));
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Survival Novo" })).toBeInTheDocument();
    });
  });

  it("trata 403 no catálogo sem deslogar e exibe orientação amigável", async () => {
    installFetchMock({ catalogStatus: 403 });
    const user = userEvent.setup();
    render(<App />);

    await screen.findByRole("heading", { name: "Survival Principal" });
    await user.click(screen.getByRole("button", { name: "Novo servidor" }));

    const dialog = screen.getByRole("dialog");
    await waitFor(() => {
      expect(
        within(dialog).getByText(/não tem permissão para consultar o catálogo/i),
      ).toBeInTheDocument();
    });
    expect(within(dialog).getByRole("button", { name: "Criar servidor" })).toBeDisabled();
    // Continua logado
    expect(screen.getByRole("heading", { name: "Survival Principal" })).toBeInTheDocument();
  });

  it("importa servidor .zip em 3 passos (upload -> inspect -> import) com CSRF", async () => {
    const { calls } = installFetchMock();
    const user = userEvent.setup();
    render(<App />);

    await screen.findByRole("heading", { name: "Survival Principal" });
    await user.click(screen.getByRole("button", { name: "Novo servidor" }));

    const dialog = screen.getByRole("dialog");
    await user.click(within(dialog).getByRole("tab", { name: "Importar" }));

    const fileInput = within(dialog).getByLabelText("Arquivo .zip do servidor");
    const zipFile = new File(["PK\x03\x04dummy"], "pack.zip", { type: "application/zip" });
    await user.upload(fileInput, zipFile);
    await user.click(within(dialog).getByRole("button", { name: "Enviar .zip" }));

    await waitFor(() => {
      expect(within(dialog).getByRole("button", { name: "subdir" })).toBeInTheDocument();
    });
    await user.click(within(dialog).getByRole("button", { name: "subdir" }));

    await waitFor(() => {
      expect(within(dialog).getByRole("button", { name: "paper.jar" })).toBeInTheDocument();
    });
    await user.click(within(dialog).getByRole("button", { name: "paper.jar" }));

    const nameInput = within(dialog).getByLabelText("3. Nome do servidor");
    await user.clear(nameInput);
    await user.type(nameInput, "Mundo Zip");
    await user.click(within(dialog).getByRole("button", { name: "Importar servidor" }));

    await waitFor(() => {
      expect(screen.getByText("Servidor Mundo Zip criado.")).toBeInTheDocument();
    });

    const importCall = calls.find((c) => c.url.endsWith("/api/servers/import") && c.method === "POST");
    expect(importCall?.headers.get("X-Requested-With")).toBe("MinecraftHub");
    expect(JSON.parse(String(importCall?.body))).toMatchObject({
      name: "Mundo Zip",
      archive_name: "pack.zip",
      archive_internal_path: "subdir",
      jarfile: "subdir/paper.jar",
      port: 25565,
    });
  });

  it("exibe erro claro em 400 INVALID_ZIP e bloqueia arquivo > 100 MB localmente", async () => {
    installFetchMock({ uploadStatus: 400, uploadDetail: "INVALID_ZIP" });
    const user = userEvent.setup();
    render(<App />);

    await screen.findByRole("heading", { name: "Survival Principal" });
    await user.click(screen.getByRole("button", { name: "Novo servidor" }));
    const dialog = screen.getByRole("dialog");
    await user.click(within(dialog).getByRole("tab", { name: "Importar" }));

    const fileInput = within(dialog).getByLabelText("Arquivo .zip do servidor");
    const badZip = new File(["not-a-zip"], "quebrado.zip", { type: "application/zip" });
    await user.upload(fileInput, badZip);
    await user.click(within(dialog).getByRole("button", { name: "Enviar .zip" }));

    await waitFor(() => {
      expect(within(dialog).getByRole("alert")).toHaveTextContent(/inválido ou corrompido/i);
    });

    const hugeFile = new File(["x"], "gigante.zip", { type: "application/zip" });
    Object.defineProperty(hugeFile, "size", { value: 101 * 1024 * 1024 });
    await user.upload(fileInput, hugeFile);
    await user.click(within(dialog).getByRole("button", { name: "Enviar .zip" }));

    await waitFor(() => {
      expect(within(dialog).getByRole("alert")).toHaveTextContent(/100 MB/);
    });
  });

  it("clonar bloqueia quando servidor está online e permite quando parado com botão Abrir clone", async () => {
    const { calls } = installFetchMock();
    const user = userEvent.setup();
    render(<App />);

    // srv-1 está Online
    await screen.findByRole("heading", { name: "Survival Principal" });
    await user.click(screen.getByRole("tab", { name: /Configurações/ }));
    await user.click(screen.getByRole("button", { name: "Clonar servidor" }));

    const dialogOnline = screen.getByRole("dialog");
    expect(
      within(dialogOnline).getByText(/Pare o servidor antes de clonar/i),
    ).toBeInTheDocument();
    expect(within(dialogOnline).getByRole("button", { name: "Clonar servidor" })).toBeDisabled();
    await user.click(within(dialogOnline).getByRole("button", { name: "Cancelar" }));

    // Alterna para srv-2 (Parado)
    await user.click(screen.getByRole("button", { name: /Criativo Lab/i }));
    await screen.findByRole("heading", { name: "Criativo Lab" });
    await user.click(screen.getByRole("button", { name: "Clonar servidor" }));

    const dialogStopped = screen.getByRole("dialog");
    // Sem input falso de nome
    expect(within(dialogStopped).queryByRole("textbox")).not.toBeInTheDocument();
    await user.click(within(dialogStopped).getByRole("button", { name: "Clonar servidor" }));

    await waitFor(() => {
      expect(screen.getByText("Clone de Criativo Lab criado.")).toBeInTheDocument();
    });
    const cloneCall = calls.find((c) => c.url.endsWith("/api/servers/srv-2/clone") && c.method === "POST");
    expect(cloneCall?.headers.get("X-Requested-With")).toBe("MinecraftHub");

    await user.click(screen.getByRole("button", { name: "Abrir clone" }));
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Criativo Lab (Copy)" })).toBeInTheDocument();
    });
  });

  it("remover servidor exige nome exato, respeita remove_files (false por padrão) e trata 502 sem falso sucesso", async () => {
    // 1) Erro 502 sem falso sucesso
    installFetchMock({ deleteStatus: 502, deleteDetail: "SERVER_NOT_DELETED" });
    const user = userEvent.setup();
    const { unmount } = render(<App />);

    await screen.findByRole("heading", { name: "Survival Principal" });
    await user.click(screen.getByRole("tab", { name: /Configurações/ }));
    await user.click(screen.getByRole("button", { name: "Remover servidor" }));

    const dialogErr = screen.getByRole("dialog");
    const chk = within(dialogErr).getByRole("checkbox", {
      name: "Excluir também os arquivos do servidor no disco",
    });
    expect(chk).not.toBeChecked();
    const removeBtn = within(dialogErr).getByRole("button", { name: "Remover servidor" });
    expect(removeBtn).toBeDisabled();

    await user.type(
      within(dialogErr).getByLabelText("Digite o nome exato do servidor para confirmar"),
      "Survival Principal",
    );
    expect(removeBtn).toBeEnabled();
    await user.click(removeBtn);

    await waitFor(() => {
      expect(within(dialogErr).getByRole("alert")).toHaveTextContent(
        "Não foi possível confirmar a remoção do servidor",
      );
    });
    expect(screen.getByRole("heading", { name: "Survival Principal" })).toBeInTheDocument();
    unmount();

    // 2) Remoção bem-sucedida com remove_files: true
    const { calls } = installFetchMock();
    render(<App />);
    await screen.findByRole("heading", { name: "Survival Principal" });
    await user.click(screen.getByRole("tab", { name: /Configurações/ }));
    await user.click(screen.getByRole("button", { name: "Remover servidor" }));

    const dialogOk = screen.getByRole("dialog");
    await user.click(
      within(dialogOk).getByRole("checkbox", {
        name: "Excluir também os arquivos do servidor no disco",
      }),
    );
    await user.type(
      within(dialogOk).getByLabelText("Digite o nome exato do servidor para confirmar"),
      "Survival Principal",
    );
    await user.click(within(dialogOk).getByRole("button", { name: "Remover servidor" }));

    await waitFor(() => {
      expect(screen.getByText("Servidor Survival Principal removido.")).toBeInTheDocument();
    });
    const delCall = calls.find((c) => c.url.endsWith("/api/servers/srv-1") && c.method === "DELETE");
    expect(delCall?.headers.get("X-Requested-With")).toBe("MinecraftHub");
    expect(JSON.parse(String(delCall?.body))).toEqual({
      confirm: true,
      confirm_server_name: "Survival Principal",
      remove_files: true,
    });
    // Transicionou para o servidor restante
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Criativo Lab" })).toBeInTheDocument();
    });
  });
});
