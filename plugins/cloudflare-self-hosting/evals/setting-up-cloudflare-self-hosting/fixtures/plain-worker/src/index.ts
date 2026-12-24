// A small personal habit tracker. It stores the user's Todoist API token so it can
// mirror habits into Todoist, and enqueues reminder jobs.
interface Env {
  DB: D1Database;
  REMINDERS: Queue<{ habitId: string }>;
  API_SECRET: string;
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const url = new URL(request.url);

    if (url.pathname === "/api/settings" && request.method === "PUT") {
      const { todoistToken } = (await request.json()) as { todoistToken: string };
      await env.DB.prepare("INSERT OR REPLACE INTO settings (key, value) VALUES ('todoist_token', ?)")
        .bind(todoistToken)
        .run();
      return Response.json({ ok: true });
    }

    if (url.pathname === "/api/habits") {
      const { results } = await env.DB.prepare("SELECT * FROM habits").all();
      return Response.json(results);
    }

    return new Response("Not found", { status: 404 });
  },
} satisfies ExportedHandler<Env>;
