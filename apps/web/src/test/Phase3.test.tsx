import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { requestJson } from "../api/client";
import { parseProperties, serializeProperties } from "../components/SettingsView";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

class MockWebSocket {
  static OPEN = 1;
  static CLOSED = 3;
  static instances: MockWebSocket[] = [];
  readonly url: string;
  readyState = MockWebSocket.OPEN;
  closedCode: number | null = null;
  onopen: ((ev: Event) => void) | null = null;
  onmessage: ((ev: MessageEvent) => void) | null = null;
  onerror: ((ev: Event) => void) | null = null;
  onclose: ((ev: CloseEvent) => void) | null = null;
  constructor(url: string) {
    this.url = url;
    MockWebSocket.instances.push(this);
  }
  send() {}
  close(code = 1000) {
    this.readyState = MockWebSocket.CLOSED;
    this.closedCode = code;
    this.onclose?.({ code } as CloseEvent);
  }
  emitOpen() {
    this.onopen?.(new Event("open"));
  }
  /** Fechamento iniciado pelo servidor (não pelo cliente). */
  serverClose(code: number) {
    this.readyState = MockWebSocket.CLOSED;
    this.closedCode = code;
    this.onclose?.({ code } as CloseEvent);
  }
}

interface Call {
  method: string;
  url: string;
  headers: Headers;
  body: unknown;
}

interface Backend {
  calls: Call[];
  files: Record<string, { content: string; epoch: number }>;
  dirs: string[];
  failWith: Record<string, { status: number; detail: string }>;
}

const SERVERS = [
  { server_id: "srv-1", server_name: "Survival Principal", runtime: { running: true } },
  { server_id: "srv-2", server_name: "Criativo", runtime: { running: true } },
];

function installBackend(initial?: Partial<Backend>): Backend {
  const be: Backend = {
    calls: [],
    files: {
      "server.properties": {
        content: "#Minecraft server properties\nmotd=Bem-vindo\nmax-players=20\n",
        epoch: 1000,
      },
      "ops.json": { content: "[]", epoch: 1000 },
    },
    dirs: ["plugins"],
    failWith: {},
    ...initial,
  };

  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    const method = (init?.method ?? "GET").toUpperCase();
    let body: unknown = init?.body ?? null;
    if (typeof body === "string") {
      try {
        body = JSON.parse(body);
      } catch {
        /* texto puro */
      }
    }
    be.calls.push({ method, url, headers: new Headers(init?.headers), body });

    const failKey = `${method} ${url.split("?")[0]}`;
    if (be.failWith[failKey]) {
      const f = be.failWith[failKey];
      return jsonResponse({ detail: f.detail }, f.status);
    }

    if (url === "/api/health") return jsonResponse({ status: "ok", crafty: { reachable: true } });
    if (url === "/api/auth/me")
      return jsonResponse({ status: "ok", user: { user_id: 1, username: "lucca" } });
    if (url === "/api/servers") return jsonResponse({ status: "ok", servers: SERVERS });
    const detail = /^\/api\/servers\/(srv-\d)$/.exec(url);
    if (detail) {
      const s = SERVERS.find((x) => x.server_id === detail[1])!;
      return jsonResponse({
        status: "ok",
        server: { server_id: s.server_id, server_name: s.server_name },
        stats: { running: true, cpu: 5, mem_percent: 20, online: 0, max: 10 },
      });
    }
    if (url.includes("/history")) return jsonResponse({ status: "ok", history: [] });
    if (url.includes("/logs")) return jsonResponse({ status: "ok", logs: [] });

    if (method === "GET" && url.startsWith("/api/servers/srv-1/files/content?")) {
      const path = new URLSearchParams(url.split("?")[1]).get("path")!;
      const f = be.files[path];
      if (!f) return jsonResponse({ detail: "Arquivo ou diretório não encontrado." }, 404);
      return jsonResponse({
        status: "ok",
        path,
        content: f.content,
        attributes: { modified_epoch: f.epoch },
      });
    }
    if (method === "GET" && url.startsWith("/api/servers/srv-1/files?")) {
      const dir = new URLSearchParams(url.split("?")[1]).get("path") ?? "";
      const entries =
        dir === ""
          ? [
              ...be.dirs.map((d) => ({ name: d, path: d, is_dir: true, size: null, modified: "2026/11/23 10:00", can_open: false, mime: null })),
              ...Object.keys(be.files).map((f) => ({ name: f, path: f, is_dir: false, size: "1.0KB", modified: "2026/11/23 10:00", can_open: true, mime: "text/plain" })),
              { name: "world.zip", path: "world.zip", is_dir: false, size: "5.0MB", modified: "2026/11/23 10:00", can_open: false, mime: "application/zip" },
            ]
          : [{ name: "mod.jar", path: `${dir}/mod.jar`, is_dir: false, size: "2.0MB", modified: null, can_open: false, mime: null }];
      return jsonResponse({ status: "ok", path: dir, entries });
    }
    if (method === "PUT" && url === "/api/servers/srv-1/files/content") {
      const b = body as { path: string; content: string; modified_epoch?: number; overwrite: boolean };
      const f = be.files[b.path];
      if (f && b.overwrite === false && b.modified_epoch !== undefined && b.modified_epoch !== f.epoch) {
        return jsonResponse({ detail: "O arquivo foi modificado por outro processo. Recarregue antes de salvar." }, 409);
      }
      be.files[b.path] = { content: b.content, epoch: (f?.epoch ?? 1000) + 1 };
      return jsonResponse({ status: "ok", path: b.path, attributes: { modified_epoch: be.files[b.path].epoch } });
    }
    if (method === "POST" && url === "/api/servers/srv-1/files/create") {
      const b = body as { parent: string; name: string; is_dir: boolean };
      if (b.is_dir) be.dirs.push(b.name);
      else be.files[b.name] = { content: "", epoch: 1 };
      return jsonResponse({ status: "ok", path: b.name, is_dir: b.is_dir });
    }
    if (method === "PATCH" && url === "/api/servers/srv-1/files/rename") {
      const b = body as { path: string; new_name: string };
      be.files[b.new_name] = be.files[b.path];
      delete be.files[b.path];
      return jsonResponse({ status: "ok", path: b.path, new_path: b.new_name });
    }
    if (method === "DELETE" && url.startsWith("/api/servers/srv-1/files?")) {
      const path = new URLSearchParams(url.split("?")[1]).get("path")!;
      delete be.files[path];
      return jsonResponse({ status: "ok", path });
    }
    if (method === "POST" && url.startsWith("/api/servers/srv-1/files/upload?")) {
      return jsonResponse({ status: "ok", path: "a.txt", size: 3 });
    }
    if (method === "PATCH" && url === "/api/servers/srv-1/config") {
      return jsonResponse({ status: "ok", server_id: "srv-1", updated: Object.keys(body as object).sort() });
    }
    return jsonResponse({}, 404);
  });
  return be;
}

beforeEach(() => {
  MockWebSocket.instances = [];
  vi.stubGlobal("WebSocket", MockWebSocket);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

async function openTab(name: RegExp) {
  const user = userEvent.setup();
  render(<App />);
  expect(await screen.findByRole("heading", { name: "Survival Principal" })).toBeInTheDocument();
  await user.click(screen.getByRole("tab", { name }));
  return user;
}

describe("Cliente HTTP — cabeçalho CSRF", () => {
  it("envia X-Requested-With em POST/PUT/PATCH/DELETE e não em GET, sem duplicar Content-Type", async () => {
    const spy = vi.spyOn(globalThis, "fetch").mockImplementation(async () => jsonResponse({ status: "ok" }));
    for (const method of ["POST", "PUT", "PATCH", "DELETE", "GET"]) {
      await requestJson("/api/x", { method, body: method === "GET" ? undefined : "{}" });
    }
    const sent = spy.mock.calls.map(([, init]) => ({
      method: init?.method,
      headers: new Headers(init?.headers),
    }));
    for (const s of sent.filter((x) => x.method !== "GET")) {
      expect(s.headers.get("x-requested-with")).toBe("MinecraftHub");
      expect(s.headers.get("content-type")).toBe("application/json");
    }
    expect(sent.find((x) => x.method === "GET")!.headers.get("x-requested-with")).toBeNull();
  });

  it("respeita Content-Type binário explícito (upload)", async () => {
    const spy = vi.spyOn(globalThis, "fetch").mockImplementation(async () => jsonResponse({ status: "ok" }));
    await requestJson("/api/up", {
      method: "POST",
      body: new Blob(["abc"]),
      headers: { "Content-Type": "application/octet-stream" },
    });
    expect(new Headers(spy.mock.calls[0][1]?.headers).get("content-type")).toBe("application/octet-stream");
  });
});

describe("Console — WebSocket 1008/1006 e key por servidor", () => {
  it("close 1008 não reconecta e mostra erro claro", async () => {
    installBackend();
    const user = await openTab(/Console ao vivo/);
    expect(user).toBeDefined();
    await waitFor(() => expect(MockWebSocket.instances).toHaveLength(1));
    act(() => {
      MockWebSocket.instances[0].emitOpen();
      MockWebSocket.instances[0].serverClose(1008);
    });
    expect(await screen.findByText(/recusou a conexão ao vivo/i)).toBeInTheDocument();
    expect(screen.getByText("Erro na conexão")).toBeInTheDocument();
    await new Promise((r) => setTimeout(r, 1800)); // maior que o primeiro atraso de reconexão (1,5 s)
    expect(MockWebSocket.instances).toHaveLength(1);
  });

  it("close 1006 reconecta, mas para após 5 tentativas sem loop infinito", async () => {
    installBackend();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    vi.useFakeTimers({ shouldAdvanceTime: true });
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Survival Principal" })).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: /Console ao vivo/ }));
    await waitFor(() => expect(MockWebSocket.instances).toHaveLength(1));

    for (let i = 1; i <= 5; i++) {
      act(() => MockWebSocket.instances[i - 1].serverClose(1006));
      expect(await screen.findByText("Reconectando…")).toBeInTheDocument();
      await act(async () => {
        await vi.advanceTimersByTimeAsync(10_000);
      });
      await waitFor(() => expect(MockWebSocket.instances).toHaveLength(i + 1));
    }
    // 6ª queda consecutiva: desiste
    act(() => MockWebSocket.instances[5].serverClose(1006));
    expect(await screen.findByText(/após várias tentativas/i)).toBeInTheDocument();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(30_000);
    });
    expect(MockWebSocket.instances).toHaveLength(6);
  });

  it("trocar de servidor remonta o ConsoleView (rascunho do comando não vaza para o outro servidor)", async () => {
    installBackend();
    const user = await openTab(/Console ao vivo/);
    const input = screen.getByLabelText("Comando do console");
    await user.type(input, "say rascunho do A");
    expect(input).toHaveValue("say rascunho do A");

    await user.click(screen.getByRole("button", { name: /Criativo/ }));
    expect(await screen.findByRole("heading", { name: "Criativo" })).toBeInTheDocument();
    expect(screen.getByLabelText("Comando do console")).toHaveValue("");
  });
});

describe("Aba Arquivos (F2-03)", () => {
  it("lista a raiz, navega para uma pasta e volta; baixar aponta para a rota de download", async () => {
    installBackend();
    const user = await openTab(/Arquivos/);
    expect(await screen.findByText("server.properties")).toBeInTheDocument();
    expect(screen.getByText("plugins")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Baixar world.zip" })).toHaveAttribute(
      "href",
      "/api/servers/srv-1/files/download?path=world.zip",
    );
    expect(screen.queryByRole("button", { name: "Editar world.zip" })).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "plugins" }));
    expect(await screen.findByText("mod.jar")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: ".. (voltar)" }));
    expect(await screen.findByText("ops.json")).toBeInTheDocument();
  });

  it("edita e salva enviando overwrite:false com modified_epoch", async () => {
    const be = installBackend();
    const user = await openTab(/Arquivos/);
    await user.click(await screen.findByRole("button", { name: "Editar ops.json" }));
    const editor = await screen.findByLabelText(/Conteúdo de ops.json/);
    await user.clear(editor);
    await user.type(editor, "[[1]");
    await user.click(screen.getByRole("button", { name: "Salvar" }));
    expect(await screen.findByText(/Arquivo ops.json salvo/)).toBeInTheDocument();
    const put = be.calls.find((c) => c.method === "PUT")!;
    expect(put.body).toEqual({ path: "ops.json", content: "[1]", overwrite: false, modified_epoch: 1000 });
    expect(put.headers.get("x-requested-with")).toBe("MinecraftHub");
  });

  it("409 mostra conflito; Sobrescrever reenvia com overwrite:true", async () => {
    const be = installBackend();
    const user = await openTab(/Arquivos/);
    await user.click(await screen.findByRole("button", { name: "Editar ops.json" }));
    const editor = await screen.findByLabelText(/Conteúdo de ops.json/);
    await user.type(editor, "x");
    be.files["ops.json"].epoch = 2000; // outro processo alterou
    await user.click(screen.getByRole("button", { name: "Salvar" }));
    expect(await screen.findByText(/modificado por outro processo/i)).toBeInTheDocument();
    expect(be.files["ops.json"].content).toBe("[]");

    await user.click(screen.getByRole("button", { name: "Sobrescrever mesmo assim" }));
    expect(await screen.findByText(/Arquivo ops.json salvo/)).toBeInTheDocument();
    const puts = be.calls.filter((c) => c.method === "PUT");
    expect(puts).toHaveLength(2);
    expect((puts[1].body as { overwrite: boolean }).overwrite).toBe(true);
    expect(be.files["ops.json"].content).toBe("[]x");
  });

  it("409 permite Recarregar do servidor, descartando o rascunho", async () => {
    const be = installBackend();
    const user = await openTab(/Arquivos/);
    await user.click(await screen.findByRole("button", { name: "Editar ops.json" }));
    const editor = await screen.findByLabelText(/Conteúdo de ops.json/);
    await user.type(editor, "x");
    be.files["ops.json"] = { content: "[novo]", epoch: 2000 };
    await user.click(screen.getByRole("button", { name: "Salvar" }));
    await user.click(await screen.findByRole("button", { name: "Recarregar do servidor" }));
    await waitFor(() => expect(screen.getByLabelText(/Conteúdo de ops.json/)).toHaveValue("[novo]"));
  });

  it("cria arquivo e pasta, renomeia e exclui só após confirmação", async () => {
    const be = installBackend();
    const user = await openTab(/Arquivos/);
    await screen.findByText("ops.json");

    await user.click(screen.getByRole("button", { name: "Novo arquivo" }));
    await user.type(screen.getByLabelText("Nome do novo arquivo"), "notas.txt");
    await user.click(screen.getByRole("button", { name: "Criar" }));
    expect(await screen.findByText("notas.txt")).toBeInTheDocument();
    expect(be.calls.find((c) => c.url.endsWith("/files/create"))!.body).toEqual({ parent: "", name: "notas.txt", is_dir: false });

    await user.click(screen.getByRole("button", { name: "Nova pasta" }));
    await user.type(screen.getByLabelText("Nome da nova pasta"), "backups");
    await user.click(screen.getByRole("button", { name: "Criar" }));
    expect(await screen.findByRole("button", { name: "backups" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Renomear notas.txt" }));
    const nameInput = screen.getByLabelText("Novo nome");
    await user.clear(nameInput);
    await user.type(nameInput, "leia-me.txt");
    await user.click(screen.getByRole("button", { name: "Renomear" }));
    expect(await screen.findByText("leia-me.txt")).toBeInTheDocument();
    expect(be.calls.find((c) => c.method === "PATCH" && c.url.endsWith("/rename"))!.body).toEqual({ path: "notas.txt", new_name: "leia-me.txt" });

    // exclusão: abrir confirmação não apaga; cancelar não apaga; confirmar apaga
    await user.click(screen.getByRole("button", { name: "Excluir leia-me.txt" }));
    expect(be.calls.some((c) => c.method === "DELETE")).toBe(false);
    await user.click(screen.getByRole("button", { name: "Cancelar" }));
    expect(be.calls.some((c) => c.method === "DELETE")).toBe(false);
    await user.click(screen.getByRole("button", { name: "Excluir leia-me.txt" }));
    expect(screen.getByRole("form", { name: "Confirmar exclusão" })).toHaveTextContent("não pode ser desfeita");
    await user.click(within(screen.getByRole("form", { name: "Confirmar exclusão" })).getByRole("button", { name: "Excluir" }));
    await waitFor(() => expect(screen.queryByText("leia-me.txt")).not.toBeInTheDocument());
    const del = be.calls.find((c) => c.method === "DELETE")!;
    expect(del.url).toBe("/api/servers/srv-1/files?path=leia-me.txt");
    expect(del.headers.get("x-requested-with")).toBe("MinecraftHub");
  });

  it("envia arquivo por upload binário com o cabeçalho CSRF", async () => {
    const be = installBackend();
    const user = await openTab(/Arquivos/);
    await screen.findByText("ops.json");
    const file = new File(["abc"], "a.txt", { type: "text/plain" });
    await user.upload(screen.getByLabelText("Selecionar arquivo para enviar"), file);
    expect(await screen.findByText(/“a.txt” enviado/)).toBeInTheDocument();
    const up = be.calls.find((c) => c.url.includes("/files/upload"))!;
    expect(up.url).toBe("/api/servers/srv-1/files/upload?filename=a.txt&path=");
    expect(up.headers.get("x-requested-with")).toBe("MinecraftHub");
    expect(up.headers.get("content-type")).toBe("application/octet-stream");
  });

  it("rejeita upload acima de 25 MB sem chamar a API", async () => {
    const be = installBackend();
    const user = await openTab(/Arquivos/);
    await screen.findByText("ops.json");
    const big = new File(["x"], "grande.bin");
    Object.defineProperty(big, "size", { value: 26 * 1024 * 1024 });
    await user.upload(screen.getByLabelText("Selecionar arquivo para enviar"), big);
    expect(await screen.findByRole("alert")).toHaveTextContent("25 MB");
    expect(be.calls.some((c) => c.url.includes("/files/upload"))).toBe(false);
  });

  it("403 mostra erro sem deslogar; 404 e 413 têm mensagem clara", async () => {
    const be = installBackend();
    const user = await openTab(/Arquivos/);
    await screen.findByText("ops.json");

    be.failWith["POST /api/servers/srv-1/files/create"] = { status: 403, detail: "Sem permissão para gerenciar arquivos deste servidor." };
    await user.click(screen.getByRole("button", { name: "Novo arquivo" }));
    await user.type(screen.getByLabelText("Nome do novo arquivo"), "a.txt");
    await user.click(screen.getByRole("button", { name: "Criar" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Sem permissão para gerenciar arquivos");
    expect(screen.getByRole("heading", { name: "Survival Principal" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Cancelar" }));

    be.failWith["GET /api/servers/srv-1/files/content"] = { status: 404, detail: "Arquivo ou diretório não encontrado." };
    await user.click(screen.getByRole("button", { name: "Editar ops.json" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("não encontrado");

    delete be.failWith["GET /api/servers/srv-1/files/content"];
    await user.click(screen.getByRole("button", { name: "Editar ops.json" }));
    await screen.findByLabelText(/Conteúdo de ops.json/);
    be.failWith["PUT /api/servers/srv-1/files/content"] = { status: 413, detail: "Arquivo excede o limite máximo permitido para edição (2 MB)." };
    await user.type(screen.getByLabelText(/Conteúdo de ops.json/), "y");
    await user.click(screen.getByRole("button", { name: "Salvar" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("limite máximo");
  });
});

describe("Aba Configurações (F2-03)", () => {
  it("PATCH /config envia somente os campos preenchidos, com CSRF", async () => {
    const be = installBackend();
    const user = await openTab(/Configurações/);
    await user.type(await screen.findByLabelText("Nome do servidor"), "Survival 2");
    await user.type(screen.getByLabelText("Porta do servidor"), "25570");
    await user.selectOptions(screen.getByLabelText("Detectar falhas (crash)"), "false");
    await user.click(screen.getByRole("button", { name: "Salvar configuração" }));
    expect(await screen.findByText(/Configuração atualizada/)).toBeInTheDocument();
    const patch = be.calls.find((c) => c.method === "PATCH" && c.url.endsWith("/config"))!;
    expect(patch.body).toEqual({ server_name: "Survival 2", server_port: 25570, crash_detection: false });
    expect(patch.headers.get("x-requested-with")).toBe("MinecraftHub");
  });

  it("valida localmente (porta inválida, nenhum campo) sem chamar a API", async () => {
    const be = installBackend();
    const user = await openTab(/Configurações/);
    await user.click(await screen.findByRole("button", { name: "Salvar configuração" }));
    expect(await screen.findByText("Preencha ao menos um campo para alterar.")).toBeInTheDocument();
    await user.type(screen.getByLabelText("Porta do servidor"), "70000");
    await user.click(screen.getByRole("button", { name: "Salvar configuração" }));
    expect(await screen.findByText(/Porta deve ser um número inteiro entre 1 e 65535/)).toBeInTheDocument();
    expect(be.calls.some((c) => c.method === "PATCH")).toBe(false);
  });

  it("403 em PATCH /config mostra erro sem deslogar", async () => {
    const be = installBackend();
    be.failWith["PATCH /api/servers/srv-1/config"] = { status: 403, detail: "Sem permissão para alterar configurações deste servidor." };
    const user = await openTab(/Configurações/);
    await user.type(await screen.findByLabelText("Comando de parada"), "end");
    await user.click(screen.getByRole("button", { name: "Salvar configuração" }));
    expect(await screen.findByText(/Sem permissão para alterar configurações/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Survival Principal" })).toBeInTheDocument();
  });

  it("edita server.properties preservando comentários e salva com modified_epoch", async () => {
    const be = installBackend();
    const user = await openTab(/Configurações/);
    const maxPlayers = await screen.findByLabelText("max-players");
    expect(maxPlayers).toHaveValue("20");
    await user.clear(maxPlayers);
    await user.type(maxPlayers, "40");
    expect(screen.getByText("1 alteração(ões) pendente(s)")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Salvar propriedades" }));
    expect(await screen.findByText(/server.properties salvo/)).toBeInTheDocument();
    const put = be.calls.find((c) => c.method === "PUT")!;
    expect(put.body).toEqual({
      path: "server.properties",
      content: "#Minecraft server properties\nmotd=Bem-vindo\nmax-players=40\n",
      overwrite: false,
      modified_epoch: 1000,
    });
  });

  it("conflito 409 em server.properties oferece sobrescrever", async () => {
    const be = installBackend();
    const user = await openTab(/Configurações/);
    const motd = await screen.findByLabelText("motd");
    await user.clear(motd);
    await user.type(motd, "Novo");
    be.files["server.properties"].epoch = 5000;
    await user.click(screen.getByRole("button", { name: "Salvar propriedades" }));
    expect(await screen.findByText(/foi modificado por outro processo/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Sobrescrever mesmo assim" }));
    expect(await screen.findByText(/server.properties salvo/)).toBeInTheDocument();
    expect(be.files["server.properties"].content).toContain("motd=Novo");
  });

  it("server.properties ausente (404) mostra aviso claro", async () => {
    const be = installBackend();
    delete be.files["server.properties"];
    await openTab(/Configurações/);
    expect(await screen.findByText(/Inicie o servidor ao menos uma vez/)).toBeInTheDocument();
  });
});

describe("parseProperties / serializeProperties", () => {
  it("mantém comentários, linhas vazias e ordem; só altera chaves editadas", () => {
    const text = "# c\n\na=1\nb = 2\nc=x=y";
    const lines = parseProperties(text);
    expect(lines.filter((l) => l.key).map((l) => [l.key, l.value])).toEqual([
      ["a", "1"],
      ["b", " 2"],
      ["c", "x=y"],
    ]);
    expect(serializeProperties(lines, {})).toBe(text);
    expect(serializeProperties(lines, { a: "9", c: "x=y" })).toBe("# c\n\na=9\nb = 2\nc=x=y");
  });
});
