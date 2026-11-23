import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("Minecraft Hub — Fase 1 (testes simulados com fetch mockado)", () => {
  it("exibe tela de login quando não autenticado, faz POST /api/auth/login e carrega servidores", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";

      if (url === "/api/health") {
        return jsonResponse({ status: "ok", crafty_connected: true });
      }
      if (url === "/api/auth/me") {
        return jsonResponse({ detail: "Não autenticado" }, 401);
      }
      if (url === "/api/auth/login" && method === "POST") {
        return jsonResponse({ username: "lucca", superuser: true });
      }
      if (url === "/api/servers") {
        return jsonResponse([
          {
            server_id: "srv-survival-1",
            server_name: "Survival Amigos",
            type: "fabric",
            running: true,
            version: "1.21.4",
            server_port: 25565,
          },
        ]);
      }
      if (url === "/api/servers/srv-survival-1") {
        return jsonResponse({
          server_id: "srv-survival-1",
          server_name: "Survival Amigos",
          type: "fabric",
          server_port: 25565,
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

    const loginCall = fetchMock.mock.calls.find(
      ([url, init]) => url === "/api/auth/login" && init?.method === "POST",
    );
    expect(loginCall).toBeDefined();
    expect(loginCall?.[1]?.credentials).toBe("include");
  });

  it("mostra erro claro quando o login falha com 401", async () => {
    const user = userEvent.setup();
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === "/api/health") {
        return jsonResponse({ status: "ok", crafty_connected: true });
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

  it("lista servidores, alterna seleção mantendo contexto visível e permite logout", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === "/api/health") {
        return jsonResponse({ status: "ok", crafty_connected: true });
      }
      if (url === "/api/auth/me") {
        return jsonResponse({ username: "operador" });
      }
      if (url === "/api/auth/logout" && init?.method === "POST") {
        return jsonResponse({ ok: true });
      }
      if (url === "/api/servers") {
        return jsonResponse({
          servers: [
            {
              server_id: "srv-1",
              server_name: "Vanilla Principal",
              type: "vanilla",
              running: true,
              version: "1.21.4",
            },
            {
              server_id: "srv-2",
              server_name: "Modded Create",
              type: "neoforge",
              running: false,
              version: "1.21.1",
            },
          ],
        });
      }
      if (url === "/api/servers/srv-1") {
        return jsonResponse({
          server_id: "srv-1",
          server_name: "Vanilla Principal",
          type: "vanilla",
          stats: { running: true, cpu: 12, mem_percent: 30, online: 1, max: 10 },
        });
      }
      if (url === "/api/servers/srv-2") {
        return jsonResponse({
          server_id: "srv-2",
          server_name: "Modded Create",
          type: "neoforge",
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
    expect(
      fetchMock.mock.calls.some(
        ([url, init]) => url === "/api/auth/logout" && init?.method === "POST",
      ),
    ).toBe(true);
  });

  it("exibe estado vazio claro quando /api/servers retorna lista vazia, sem inventar servidores", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url === "/api/health") {
        return jsonResponse({ status: "ok", crafty_connected: true });
      }
      if (url === "/api/auth/me") {
        return jsonResponse({ username: "operador" });
      }
      if (url === "/api/servers") {
        return jsonResponse([]);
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
          crafty_connected: false,
          detail: "Connection refused em 127.0.0.1:8443",
        });
      }
      if (url === "/api/auth/me") {
        return jsonResponse({ username: "operador" });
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

  it("exige confirmação explícita antes de parar servidor e só chama POST após confirmar", async () => {
    const user = userEvent.setup();
    let stopped = false;

    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";

      if (url === "/api/health") {
        return jsonResponse({ status: "ok", crafty_connected: true });
      }
      if (url === "/api/auth/me") {
        return jsonResponse({ username: "operador" });
      }
      if (url === "/api/servers") {
        return jsonResponse([
          {
            server_id: "srv-stop-1",
            server_name: "Servidor Teste",
            running: !stopped,
          },
        ]);
      }
      if (url === "/api/servers/srv-stop-1") {
        return jsonResponse({
          server_id: "srv-stop-1",
          server_name: "Servidor Teste",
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
        return jsonResponse({ ok: true, message: "Servidor parado com sucesso." });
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
      await screen.findByText("Servidor parado com sucesso."),
    ).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.some(
        ([url, init]) =>
          url === "/api/servers/srv-stop-1/action/stop_server" &&
          init?.method === "POST",
      ),
    ).toBe(true);
  });

  it("inicia servidor parado sem modal destrutivo e mostra erro se a ação falhar", async () => {
    const user = userEvent.setup();
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === "/api/health") {
        return jsonResponse({ status: "ok", crafty_connected: true });
      }
      if (url === "/api/auth/me") {
        return jsonResponse({ username: "operador" });
      }
      if (url === "/api/servers") {
        return jsonResponse([
          { server_id: "srv-off", server_name: "Offline Lab", running: false },
        ]);
      }
      if (url === "/api/servers/srv-off") {
        return jsonResponse({
          server_id: "srv-off",
          server_name: "Offline Lab",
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
  });
});