import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { getHealth, resolveApiUrl } from "../api/client";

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

afterEach(() => {
  vi.unstubAllEnvs();
  vi.restoreAllMocks();
});

describe("Minecraft Hub — Fase 1 (testes simulados com contrato real do BFF)", () => {
  it("faz POST /api/auth/login com X-Requested-With, chama GET /api/auth/me (user_id numérico) e carrega servidores", async () => {
    const user = userEvent.setup();
    let authenticated = false;

    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const method = (init?.method ?? "GET").toUpperCase();

      if (url === "/api/health") {
        return jsonResponse({ status: "ok", crafty: { reachable: true } });
      }
      if (url === "/api/auth/me") {
        if (!authenticated) {
          return jsonResponse({ detail: "Não autenticado" }, 401);
        }
        return jsonResponse({
          status: "ok",
          user: {
            user_id: 1,
            username: "lucca",
            superuser: true,
            roles: ["admin"],
            permissions: ["server:control"],
          },
        });
      }
      if (url === "/api/auth/login" && method === "POST") {
        authenticated = true;
        return jsonResponse({ status: "ok" });
      }
      if (url === "/api/servers") {
        return jsonResponse({
          status: "ok",
          servers: [
            {
              server_id: "srv-survival-1",
              server_name: "Survival Amigos",
              type: "fabric",
              server_port: 25565,
              runtime: { running: true },
            },
          ],
        });
      }
      if (url === "/api/servers/srv-survival-1") {
        return jsonResponse({
          status: "ok",
          server: {
            server_id: "srv-survival-1",
            server_name: "Survival Amigos",
            type: "fabric",
            server_port: 25565,
          },
          stats: {
            running: true,
            cpu: 24.5,
            mem_percent: 48.2,
            mem: "3.8 GB / 8 GB",
            online: 3,
            max: 20,
            players: ["Steve", "Alex", "Lucca"],
            version: "1.21.4",
            world_name: "world_principal",
            started: "2026-11-23 10:00",
          },
        });
      }
      return jsonResponse({ detail: `Rota não mockada: ${url}` }, 404);
    });

    render(<App />);

    expect(
      await screen.findByRole("heading", { name: "Minecraft Hub" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Crafty conectado")).toBeInTheDocument();

    await user.type(screen.getByLabelText("Usuário"), "lucca");
    await user.type(screen.getByLabelText("Senha"), "segredo-teste");
    await user.click(screen.getByRole("button", { name: "Entrar no painel" }));

    expect(
      await screen.findByRole("heading", { name: "Survival Amigos" }),
    ).toBeInTheDocument();
    expect(await screen.findByText("24.5%")).toBeInTheDocument();
    expect(screen.getByText("3.8 GB / 8 GB")).toBeInTheDocument();
    expect(screen.getByText("3 / 20")).toBeInTheDocument();
    expect(screen.getByText("Administrador")).toBeInTheDocument();

    const loginCall = fetchMock.mock.calls.find(
      ([url, init]) => url === "/api/auth/login" && init?.method === "POST",
    );
    expect(loginCall).toBeDefined();
    expect(loginCall?.[1]?.credentials).toBe("include");
    expect(getHeader(loginCall?.[1], "X-Requested-With")).toBe("MinecraftHub");

    const meCalls = fetchMock.mock.calls.filter(([url]) => url === "/api/auth/me");
    expect(meCalls.length).toBeGreaterThanOrEqual(2);
  });

  it("mostra erro claro quando o login falha com 401", async () => {
    const user = userEvent.setup();
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === "/api/health") {
        return jsonResponse({ status: "ok", crafty: { reachable: true } });
      }
      if (url === "/api/auth/me") {
        return jsonResponse({ detail: "Unauthorized" }, 401);
      }
      if (url === "/api/auth/login" && init?.method === "POST") {
        return jsonResponse({ detail: "Usuário ou senha inválidos." }, 401);
      }
      return jsonResponse({}, 404);
    });

    render(<App />);
    await user.type(await screen.findByLabelText("Usuário"), "errado");
    await user.type(screen.getByLabelText("Senha"), "123");
    await user.click(screen.getByRole("button", { name: "Entrar no painel" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Usuário ou senha inválidos.",
    );
  });

  it("lê runtime.running na sidebar, alterna seleção e envia X-Requested-With no logout", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === "/api/health") {
        return jsonResponse({ status: "ok", crafty: { reachable: true } });
      }
      if (url === "/api/auth/me") {
        return jsonResponse({
          status: "ok",
          user: { user_id: 2, username: "operador" },
        });
      }
      if (url === "/api/auth/logout" && init?.method === "POST") {
        return jsonResponse({ status: "ok" });
      }
      if (url === "/api/servers") {
        return jsonResponse({
          status: "ok",
          servers: [
            {
              server_id: "srv-1",
              server_name: "Vanilla Principal",
              type: "vanilla",
              runtime: { running: true },
            },
            {
              server_id: "srv-2",
              server_name: "Modded Create",
              type: "neoforge",
              runtime: { running: false },
            },
          ],
        });
      }
      if (url === "/api/servers/srv-1") {
        return jsonResponse({
          status: "ok",
          server: { server_id: "srv-1", server_name: "Vanilla Principal", type: "vanilla" },
          stats: { running: true, cpu: 12, mem_percent: 30, online: 1, max: 10 },
        });
      }
      if (url === "/api/servers/srv-2") {
        return jsonResponse({
          status: "ok",
          server: { server_id: "srv-2", server_name: "Modded Create", type: "neoforge" },
          stats: { running: false, cpu: 0, mem_percent: 0, online: 0, max: 15 },
        });
      }
      return jsonResponse({}, 404);
    });

    render(<App />);

    expect(
      await screen.findByRole("heading", { name: "Vanilla Principal" }),
    ).toBeInTheDocument();

    const nav = screen.getByRole("navigation", {
      name: "Lista de servidores Minecraft",
    });
    expect(
      within(nav).getByRole("button", { name: /Vanilla Principal/i }),
    ).toHaveTextContent("Online");
    expect(
      within(nav).getByRole("button", { name: /Modded Create/i }),
    ).toHaveTextContent("Parado");

    await user.click(within(nav).getByRole("button", { name: /Modded Create/i }));

    expect(
      await screen.findByRole("heading", { name: "Modded Create" }),
    ).toBeInTheDocument();
    expect(screen.getByText("ID: srv-2")).toBeInTheDocument();
    expect(
      within(nav).getByRole("button", { name: /Modded Create/i }),
    ).toHaveAttribute("aria-current", "page");

    await user.click(screen.getByRole("button", { name: "Sair da sessão" }));
    expect(
      await screen.findByRole("button", { name: "Entrar no painel" }),
    ).toBeInTheDocument();

    const logoutCall = fetchMock.mock.calls.find(
      ([url, init]) => url === "/api/auth/logout" && init?.method === "POST",
    );
    expect(logoutCall).toBeDefined();
    expect(getHeader(logoutCall?.[1], "X-Requested-With")).toBe("MinecraftHub");
  });

  it("troca rápida A→B descarta resposta atrasada de A e mantém os dados de B", async () => {
    const user = userEvent.setup();
    let resolveA!: (res: Response) => void;
    let resolveB!: (res: Response) => void;
    let signalA: AbortSignal | undefined;

    vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = String(input);
      if (url === "/api/health") {
        return Promise.resolve(jsonResponse({ status: "ok", crafty: { reachable: true } }));
      }
      if (url === "/api/auth/me") {
        return Promise.resolve(
          jsonResponse({ status: "ok", user: { user_id: 1, username: "operador" } }),
        );
      }
      if (url === "/api/servers") {
        return Promise.resolve(
          jsonResponse({
            status: "ok",
            servers: [
              { server_id: "srv-a", server_name: "Servidor A", runtime: { running: true } },
              { server_id: "srv-b", server_name: "Servidor B", runtime: { running: true } },
            ],
          }),
        );
      }
      if (url === "/api/servers/srv-a") {
        signalA = init?.signal ?? undefined;
        return new Promise<Response>((resolve) => {
          resolveA = resolve;
        });
      }
      if (url === "/api/servers/srv-b") {
        return new Promise<Response>((resolve) => {
          resolveB = resolve;
        });
      }
      return Promise.resolve(jsonResponse({}, 404));
    });

    render(<App />);

    const nav = await screen.findByRole("navigation", {
      name: "Lista de servidores Minecraft",
    });
    await waitFor(() => {
      expect(resolveA).toBeDefined();
    });

    // Troca rápida para B antes de A responder.
    await user.click(within(nav).getByRole("button", { name: /Servidor B/i }));
    await waitFor(() => {
      expect(resolveB).toBeDefined();
    });
    expect(signalA?.aborted).toBe(true);

    // B responde primeiro.
    resolveB(
      jsonResponse({
        status: "ok",
        server: { server_id: "srv-b", server_name: "Servidor B" },
        stats: { running: true, cpu: 77.7, world_name: "mundo_B" },
      }),
    );

    expect(await screen.findByText("77.7%")).toBeInTheDocument();
    expect(screen.getByText("mundo_B")).toBeInTheDocument();

    // A responde atrasado depois de B.
    resolveA(
      jsonResponse({
        status: "ok",
        server: { server_id: "srv-a", server_name: "Servidor A" },
        stats: { running: true, cpu: 11.1, world_name: "mundo_A_atrasado" },
      }),
    );

    await waitFor(() => {
      expect(screen.getByText("77.7%")).toBeInTheDocument();
      expect(screen.getByText("mundo_B")).toBeInTheDocument();
      expect(screen.queryByText("11.1%")).not.toBeInTheDocument();
      expect(screen.queryByText("mundo_A_atrasado")).not.toBeInTheDocument();
    });
  });

  it("exibe estado vazio claro quando /api/servers retorna lista vazia, sem inventar servidores", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url === "/api/health") {
        return jsonResponse({ status: "ok", crafty: { reachable: true } });
      }
      if (url === "/api/auth/me") {
        return jsonResponse({ status: "ok", user: { user_id: 1, username: "operador" } });
      }
      if (url === "/api/servers") {
        return jsonResponse({ status: "ok", servers: [] });
      }
      return jsonResponse({}, 404);
    });

    render(<App />);

    expect(
      await screen.findByRole("heading", {
        name: "Nenhum servidor registrado no Crafty",
      }),
    ).toBeInTheDocument();
    expect(screen.getByText("Servidores (0)")).toBeInTheDocument();
  });

  it("exibe alerta de Crafty desconectado e erro ao falhar listagem de servidores", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url === "/api/health") {
        return jsonResponse({
          status: "degraded",
          crafty: {
            reachable: false,
            detail: "Connection refused em 127.0.0.1:8443",
          },
        });
      }
      if (url === "/api/auth/me") {
        return jsonResponse({ status: "ok", user: { user_id: 1, username: "operador" } });
      }
      if (url === "/api/servers") {
        return jsonResponse(
          { detail: "Crafty Controller indisponível (503)." },
          503,
        );
      }
      return jsonResponse({}, 404);
    });

    render(<App />);

    expect(
      await screen.findByText("Crafty Controller desconectado"),
    ).toBeInTheDocument();
    expect(
      await screen.findByRole("heading", {
        name: "Não foi possível carregar os servidores",
      }),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Connection refused em 127.0.0.1:8443"),
    ).toBeInTheDocument();
  });

  it("exige confirmação explícita antes de parar servidor e envia X-Requested-With no POST", async () => {
    const user = userEvent.setup();
    let stopped = false;

    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const method = (init?.method ?? "GET").toUpperCase();

      if (url === "/api/health") {
        return jsonResponse({ status: "ok", crafty: { reachable: true } });
      }
      if (url === "/api/auth/me") {
        return jsonResponse({ status: "ok", user: { user_id: 1, username: "operador" } });
      }
      if (url === "/api/servers") {
        return jsonResponse({
          status: "ok",
          servers: [
            {
              server_id: "srv-stop-1",
              server_name: "Servidor Teste",
              runtime: { running: !stopped },
            },
          ],
        });
      }
      if (url === "/api/servers/srv-stop-1") {
        return jsonResponse({
          status: "ok",
          server: { server_id: "srv-stop-1", server_name: "Servidor Teste" },
          stats: {
            running: !stopped,
            online: stopped ? 0 : 2,
            max: 10,
            cpu: stopped ? 0 : 18.4,
            mem_percent: stopped ? 0 : 40,
          },
        });
      }
      if (url === "/api/servers/srv-stop-1/action/stop_server" && method === "POST") {
        stopped = true;
        return jsonResponse({
          status: "ok",
          server_id: "srv-stop-1",
          action: "stop_server",
        });
      }
      return jsonResponse({}, 404);
    });

    render(<App />);

    expect(
      await screen.findByRole("heading", { name: "Servidor Teste" }),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Parar" }));

    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent("Confirmar parada do servidor");
    expect(dialog).toHaveTextContent("Jogadores online agora");

    await user.click(within(dialog).getByRole("button", { name: "Cancelar" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(
      fetchMock.mock.calls.some(([url]) =>
        String(url).includes("/action/stop_server"),
      ),
    ).toBe(false);

    await user.click(screen.getByRole("button", { name: "Parar" }));
    const dialog2 = await screen.findByRole("dialog");
    await user.click(
      within(dialog2).getByRole("button", { name: "Parar servidor" }),
    );

    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    expect(
      await screen.findByText("Comando de parada enviado."),
    ).toBeInTheDocument();

    const stopCall = fetchMock.mock.calls.find(
      ([url, init]) =>
        url === "/api/servers/srv-stop-1/action/stop_server" &&
        init?.method === "POST",
    );
    expect(stopCall).toBeDefined();
    expect(getHeader(stopCall?.[1], "X-Requested-With")).toBe("MinecraftHub");
  });

  it("resposta 403 em ação mantém sessão ativa e exibe erro de permissão", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === "/api/health") {
        return jsonResponse({ status: "ok", crafty: { reachable: true } });
      }
      if (url === "/api/auth/me") {
        return jsonResponse({ status: "ok", user: { user_id: 7, username: "visitante" } });
      }
      if (url === "/api/servers") {
        return jsonResponse({
          status: "ok",
          servers: [
            {
              server_id: "srv-off",
              server_name: "Offline Lab",
              runtime: { running: false },
            },
          ],
        });
      }
      if (url === "/api/servers/srv-off") {
        return jsonResponse({
          status: "ok",
          server: { server_id: "srv-off", server_name: "Offline Lab" },
          stats: { running: false, online: 0, max: 10 },
        });
      }
      if (
        url === "/api/servers/srv-off/action/start_server" &&
        init?.method === "POST"
      ) {
        return jsonResponse(
          { detail: "Sem permissão para iniciar este servidor." },
          403,
        );
      }
      return jsonResponse({}, 404);
    });

    render(<App />);
    expect(
      await screen.findByRole("heading", { name: "Offline Lab" }),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Iniciar" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Sem permissão para iniciar este servidor.",
    );
    // Garante que 403 NÃO deslogou o usuário.
    expect(
      screen.getByRole("heading", { name: "Offline Lab" }),
    ).toBeInTheDocument();
    expect(screen.getByText("visitante")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Entrar no painel" }),
    ).not.toBeInTheDocument();

    const startCall = fetchMock.mock.calls.find(
      ([url, init]) =>
        url === "/api/servers/srv-off/action/start_server" &&
        init?.method === "POST",
    );
    expect(getHeader(startCall?.[1], "X-Requested-With")).toBe("MinecraftHub");
  });

  it("trata valores 'False'/'false' vindos do Crafty em versão, iniciado, mundo e memória como '—'", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url === "/api/health") {
        return jsonResponse({ status: "ok", crafty: { reachable: true } });
      }
      if (url === "/api/auth/me") {
        return jsonResponse({ status: "ok", user: { user_id: 1, username: "admin" } });
      }
      if (url === "/api/servers") {
        return jsonResponse({
          status: "ok",
          servers: [
            {
              server_id: "srv-crafty-false",
              server_name: "Servidor Novo",
              type: "minecraft-java",
              version: "False",
              runtime: { running: false, version: "False" },
            },
          ],
        });
      }
      if (url === "/api/servers/srv-crafty-false") {
        return jsonResponse({
          status: "ok",
          server: {
            server_id: "srv-crafty-false",
            server_name: "Servidor Novo",
            type: "minecraft-java",
          },
          stats: {
            running: false,
            cpu: 0,
            mem_percent: 0,
            mem: "False",
            online: 0,
            max: 20,
            players: [],
            version: "False",
            world_name: "false",
            started: "False",
          },
        });
      }
      return jsonResponse({}, 404);
    });

    render(<App />);
    expect(
      await screen.findByRole("heading", { name: "Servidor Novo" }),
    ).toBeInTheDocument();

    expect(screen.queryByText(/^False$/i)).not.toBeInTheDocument();
    const ambiente = screen.getByText("Ambiente").closest("article");
    expect(ambiente).not.toBeNull();
    const dds = within(ambiente as HTMLElement).getAllByRole("definition");
    expect(dds.map((el) => el.textContent)).toEqual(["—", "—", "—"]);
  });

  it("respeita VITE_API_BASE_URL quando configurado e mantém caminho relativo quando ausente", async () => {
    expect(resolveApiUrl("/api/health", undefined)).toBe("/api/health");
    expect(resolveApiUrl("/api/health", "")).toBe("/api/health");
    expect(resolveApiUrl("/api/health", "http://127.0.0.1:18080")).toBe(
      "http://127.0.0.1:18080/api/health",
    );
    expect(resolveApiUrl("/api/health", "http://127.0.0.1:18080/")).toBe(
      "http://127.0.0.1:18080/api/health",
    );

    vi.stubEnv("VITE_API_BASE_URL", "http://127.0.0.1:18080/");
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(
        jsonResponse({ status: "ok", crafty: { reachable: true } }),
      );

    const health = await getHealth();
    expect(health.craftyConnected).toBe(true);
    expect(fetchMock).toHaveBeenCalledWith(
      "http://127.0.0.1:18080/api/health",
      expect.objectContaining({ credentials: "include" }),
    );
  });
});