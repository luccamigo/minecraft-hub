import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function getHeader(init: RequestInit | undefined, name: string): string | null {
  if (!init?.headers) return null;
  return new Headers(init.headers).get(name);
}

class MockWebSocket {
  static OPEN = 1;
  static CLOSED = 3;
  static instances: MockWebSocket[] = [];

  readonly url: string;
  readyState = MockWebSocket.OPEN;
  closedCode: number | null = null;
  sent: string[] = [];

  onopen: ((ev: Event) => void) | null = null;
  onmessage: ((ev: MessageEvent) => void) | null = null;
  onerror: ((ev: Event) => void) | null = null;
  onclose: ((ev: CloseEvent) => void) | null = null;

  constructor(url: string) {
    this.url = url;
    MockWebSocket.instances.push(this);
  }

  send(data: string) {
    this.sent.push(data);
  }

  close(code = 1000) {
    this.readyState = MockWebSocket.CLOSED;
    this.closedCode = code;
    this.onclose?.({ code } as CloseEvent);
  }

  emitOpen() {
    this.onopen?.(new Event("open"));
  }

  emitMessage(payload: unknown) {
    this.onmessage?.({ data: JSON.stringify(payload) } as MessageEvent);
  }
}

beforeEach(() => {
  MockWebSocket.instances = [];
  vi.stubGlobal("WebSocket", MockWebSocket);
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("Minecraft Hub — Fase 2 (F2-01 Dashboard + F2-02 Console ao vivo, simulado)", () => {
  it("renderiza dashboard com histórico de CPU/RAM/jogadores e atualiza métricas em tempo real via WS", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url === "/api/health") {
        return jsonResponse({ status: "ok", crafty: { reachable: true } });
      }
      if (url === "/api/auth/me") {
        return jsonResponse({ status: "ok", user: { user_id: 1, username: "lucca" } });
      }
      if (url === "/api/servers") {
        return jsonResponse({
          status: "ok",
          servers: [
            {
              server_id: "srv-1",
              server_name: "Survival Principal",
              type: "paper",
              server_port: 25565,
              runtime: { running: true },
            },
          ],
        });
      }
      if (url === "/api/servers/srv-1") {
        return jsonResponse({
          status: "ok",
          server: { server_id: "srv-1", server_name: "Survival Principal", type: "paper" },
          stats: {
            running: true,
            cpu: 14.5,
            mem_percent: 32.0,
            mem_mb: 1024,
            mem: "1.0 GB",
            online: 2,
            max: 20,
            players: ["Lucca", "Alex"],
            version: "1.21.4",
            world_name: "world",
            started: "2026-11-23 12:00",
          },
        });
      }
      if (url.startsWith("/api/servers/srv-1/history")) {
        return jsonResponse({
          status: "ok",
          server_id: "srv-1",
          history: [
            {
              timestamp: "2026-11-23T12:00:00Z",
              running: true,
              cpu: 10.0,
              mem: "900 MB",
              mem_mb: 900,
              mem_percent: 28.0,
              online: 1,
              max: 20,
              players: ["Lucca"],
            },
            {
              timestamp: "2026-11-23T12:01:00Z",
              running: true,
              cpu: 14.5,
              mem: "1.0 GB",
              mem_mb: 1024,
              mem_percent: 32.0,
              online: 2,
              max: 20,
              players: ["Lucca", "Alex"],
            },
          ],
        });
      }
      if (url.startsWith("/api/servers/srv-1/logs")) {
        return jsonResponse({
          status: "ok",
          server_id: "srv-1",
          logs: ["[12:00:00 INFO]: Done!"],
        });
      }
      return jsonResponse({}, 404);
    });

    render(<App />);

    expect(await screen.findByText("Histórico recente")).toBeInTheDocument();
    expect(await screen.findByText("2 pontos")).toBeInTheDocument();
    expect(screen.getByText("Lucca, Alex")).toBeInTheDocument();

    // Evento WS de stats atualiza CPU/jogadores em tempo real
    await waitFor(() => expect(MockWebSocket.instances).toHaveLength(1));
    act(() => {
      MockWebSocket.instances[0].emitOpen();
      MockWebSocket.instances[0].emitMessage({
        type: "stats",
        server_id: "srv-1",
        stats: {
          running: true,
          cpu: 61.3,
          mem_percent: 55.0,
          mem_mb: 2048,
          mem: "2.0 GB",
          online: 4,
          max: 20,
          players: ["Lucca", "Alex", "Steve", "Maria"],
        },
      });
    });

    expect((await screen.findAllByText("61.3%")).length).toBeGreaterThanOrEqual(2);
    expect(screen.getAllByText("4 / 20").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("Lucca, Alex, Steve, Maria")).toBeInTheDocument();
  });

  it("console ao vivo carrega logs iniciais, recebe linhas WS, envia POST /stdin com X-Requested-With e trata 403 sem deslogar", async () => {
    const user = userEvent.setup();
    let denyNext = false;

    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === "/api/health") {
        return jsonResponse({ status: "ok", crafty: { reachable: true } });
      }
      if (url === "/api/auth/me") {
        return jsonResponse({ status: "ok", user: { user_id: 2, username: "operador" } });
      }
      if (url === "/api/servers") {
        return jsonResponse({
          status: "ok",
          servers: [
            {
              server_id: "srv-c",
              server_name: "Console Lab",
              runtime: { running: true },
            },
          ],
        });
      }
      if (url === "/api/servers/srv-c") {
        return jsonResponse({
          status: "ok",
          server: { server_id: "srv-c", server_name: "Console Lab" },
          stats: { running: true, cpu: 5, mem_percent: 20, online: 0, max: 10 },
        });
      }
      if (url.startsWith("/api/servers/srv-c/history")) {
        return jsonResponse({ status: "ok", server_id: "srv-c", history: [] });
      }
      if (url.startsWith("/api/servers/srv-c/logs")) {
        return jsonResponse({
          status: "ok",
          server_id: "srv-c",
          logs: ["[INFO] Linha inicial do Crafty"],
        });
      }
      if (url === "/api/servers/srv-c/stdin" && init?.method === "POST") {
        if (denyNext) {
          return jsonResponse(
            { detail: "Sem permissão para enviar comandos." },
            403,
          );
        }
        return jsonResponse({
          status: "ok",
          server_id: "srv-c",
          command: "list",
        });
      }
      return jsonResponse({}, 404);
    });

    render(<App />);
    expect(await screen.findByRole("heading", { name: "Console Lab" })).toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: /Console ao vivo/ }));
    expect(await screen.findByText("[INFO] Linha inicial do Crafty")).toBeInTheDocument();

    await waitFor(() => expect(MockWebSocket.instances).toHaveLength(1));
    act(() => {
      MockWebSocket.instances[0].emitOpen();
      MockWebSocket.instances[0].emitMessage({
        type: "log",
        server_id: "srv-c",
        line: "[INFO] Nova linha ao vivo via WS",
      });
    });

    expect(await screen.findByText("Conectado ao vivo")).toBeInTheDocument();
    expect(screen.getByText("[INFO] Nova linha ao vivo via WS")).toBeInTheDocument();

    // Enviar comando com sucesso
    const input = screen.getByLabelText("Comando do console");
    await user.type(input, "list");
    await user.click(screen.getByRole("button", { name: "Enviar" }));

    expect(await screen.findByText("Comando enviado: list")).toBeInTheDocument();
    const stdinCall = fetchMock.mock.calls.find(
      ([u, i]) => u === "/api/servers/srv-c/stdin" && i?.method === "POST",
    );
    expect(stdinCall).toBeDefined();
    expect(getHeader(stdinCall?.[1], "X-Requested-With")).toBe("MinecraftHub");

    // 403 em /stdin exibe erro SEM deslogar
    denyNext = true;
    await user.type(input, "op alguem");
    await user.click(screen.getByRole("button", { name: "Enviar" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Sem permissão para enviar comandos.",
    );
    expect(screen.getByRole("heading", { name: "Console Lab" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Entrar no painel" })).not.toBeInTheDocument();
  });

  it("servidor parado exibe estado offline no dashboard, desabilita envio de comando e trata 409", async () => {
    const user = userEvent.setup();
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url === "/api/health") {
        return jsonResponse({ status: "ok", crafty: { reachable: true } });
      }
      if (url === "/api/auth/me") {
        return jsonResponse({ status: "ok", user: { user_id: 1, username: "lucca" } });
      }
      if (url === "/api/servers") {
        return jsonResponse({
          status: "ok",
          servers: [
            { server_id: "srv-off", server_name: "Offline Box", runtime: { running: false } },
          ],
        });
      }
      if (url === "/api/servers/srv-off") {
        return jsonResponse({
          status: "ok",
          server: { server_id: "srv-off", server_name: "Offline Box" },
          stats: { running: false, cpu: 0, mem_percent: 0, online: 0, max: 10 },
        });
      }
      if (url.startsWith("/api/servers/srv-off/history")) {
        return jsonResponse({ status: "ok", server_id: "srv-off", history: [] });
      }
      if (url.startsWith("/api/servers/srv-off/logs")) {
        return jsonResponse({ status: "ok", server_id: "srv-off", logs: [] });
      }
      return jsonResponse({}, 404);
    });

    render(<App />);
    expect(await screen.findByText(/Servidor offline no momento/i)).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: /Console ao vivo/ }));
    expect(
      await screen.findByText(/Servidor parado — inicie o servidor para enviar comandos/i),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Comando do console")).toBeDisabled();
  });

  it("resposta 409 em POST /stdin exibe erro de servidor parado sem deslogar", async () => {
    const user = userEvent.setup();
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === "/api/health") {
        return jsonResponse({ status: "ok", crafty: { reachable: true } });
      }
      if (url === "/api/auth/me") {
        return jsonResponse({ status: "ok", user: { user_id: 1, username: "lucca" } });
      }
      if (url === "/api/servers") {
        return jsonResponse({
          status: "ok",
          servers: [
            { server_id: "srv-409", server_name: "Race Stop", runtime: { running: true } },
          ],
        });
      }
      if (url === "/api/servers/srv-409") {
        return jsonResponse({
          status: "ok",
          server: { server_id: "srv-409", server_name: "Race Stop" },
          stats: { running: true, cpu: 5, mem_percent: 20, online: 0, max: 10 },
        });
      }
      if (url.includes("/history")) {
        return jsonResponse({ status: "ok", history: [] });
      }
      if (url.includes("/logs")) {
        return jsonResponse({ status: "ok", logs: [] });
      }
      if (url === "/api/servers/srv-409/stdin" && init?.method === "POST") {
        return jsonResponse(
          { detail: "O servidor está parado e não aceita comandos." },
          409,
        );
      }
      return jsonResponse({}, 404);
    });

    render(<App />);
    expect(await screen.findByRole("heading", { name: "Race Stop" })).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: /Console ao vivo/ }));
    await user.type(screen.getByLabelText("Comando do console"), "list");
    await user.click(screen.getByRole("button", { name: "Enviar" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "O servidor está parado e não aceita comandos.",
    );
    expect(screen.getByRole("heading", { name: "Race Stop" })).toBeInTheDocument();
  });

  it("trocar de servidor A para B fecha o WebSocket anterior e não mistura logs de A em B", async () => {
    const user = userEvent.setup();
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url === "/api/health") {
        return jsonResponse({ status: "ok", crafty: { reachable: true } });
      }
      if (url === "/api/auth/me") {
        return jsonResponse({ status: "ok", user: { user_id: 1, username: "lucca" } });
      }
      if (url === "/api/servers") {
        return jsonResponse({
          status: "ok",
          servers: [
            { server_id: "srv-a", server_name: "Servidor A", runtime: { running: true } },
            { server_id: "srv-b", server_name: "Servidor B", runtime: { running: true } },
          ],
        });
      }
      if (url === "/api/servers/srv-a") {
        return jsonResponse({
          status: "ok",
          server: { server_id: "srv-a", server_name: "Servidor A" },
          stats: { running: true, cpu: 10, mem_percent: 20, online: 1, max: 10 },
        });
      }
      if (url === "/api/servers/srv-b") {
        return jsonResponse({
          status: "ok",
          server: { server_id: "srv-b", server_name: "Servidor B" },
          stats: { running: true, cpu: 20, mem_percent: 30, online: 2, max: 10 },
        });
      }
      if (url.includes("/history")) {
        return jsonResponse({ status: "ok", history: [] });
      }
      if (url.includes("/srv-a/logs")) {
        return jsonResponse({ status: "ok", server_id: "srv-a", logs: ["[A] Log exclusivo de A"] });
      }
      if (url.includes("/srv-b/logs")) {
        return jsonResponse({ status: "ok", server_id: "srv-b", logs: ["[B] Log exclusivo de B"] });
      }
      return jsonResponse({}, 404);
    });

    render(<App />);
    expect(await screen.findByRole("heading", { name: "Servidor A" })).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: /Console ao vivo/ }));
    expect(await screen.findByText("[A] Log exclusivo de A")).toBeInTheDocument();

    await waitFor(() => expect(MockWebSocket.instances).toHaveLength(1));
    const wsA = MockWebSocket.instances[0];
    expect(wsA.url).toContain("/api/ws/servers/srv-a/console");

    // Troca para Servidor B
    await user.click(screen.getByRole("button", { name: /Servidor B/ }));
    expect(await screen.findByRole("heading", { name: "Servidor B" })).toBeInTheDocument();
    expect(await screen.findByText("[B] Log exclusivo de B")).toBeInTheDocument();

    // WS de A foi fechado e WS de B foi aberto
    expect(wsA.closedCode).toBe(1000);
    await waitFor(() => expect(MockWebSocket.instances).toHaveLength(2));
    const wsB = MockWebSocket.instances[1];
    expect(wsB.url).toContain("/api/ws/servers/srv-b/console");

    // Mensagem atrasada do WS de A NÃO aparece em B
    act(() => {
      wsA.emitMessage({ type: "log", server_id: "srv-a", line: "[A] Vazamento atrasado" });
    });
    expect(screen.queryByText("[A] Log exclusivo de A")).not.toBeInTheDocument();
    expect(screen.queryByText("[A] Vazamento atrasado")).not.toBeInTheDocument();
  });
});
