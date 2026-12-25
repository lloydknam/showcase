// 쇼케이스 조회수: 오늘(한국시간)과 전체. 방문자 정보(IP·기기)는 저장하지 않고 숫자만 센다.
import { DurableObject } from "cloudflare:workers";
const ORIGIN = "https://lloydknam.github.io";
const KEEP_DAYS = 400;

export class Hits extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    ctx.storage.sql.exec("CREATE TABLE IF NOT EXISTS d (day TEXT PRIMARY KEY, n INTEGER NOT NULL)");
  }
  count(day, add) {
    const q = this.ctx.storage.sql;
    if (add) {
      q.exec("INSERT INTO d VALUES (?, 1) ON CONFLICT(day) DO UPDATE SET n = n + 1", day);
      q.exec("INSERT INTO d VALUES ('total', 1) ON CONFLICT(day) DO UPDATE SET n = n + 1");
      const old = new Date(Date.now() - KEEP_DAYS * 864e5).toISOString().slice(0, 10);
      q.exec("DELETE FROM d WHERE day < ? AND day != 'total'", old);
    }
    const r = Object.fromEntries(q.exec("SELECT day, n FROM d WHERE day IN (?, 'total')", day).toArray().map(x => [x.day, x.n]));
    return { today: r[day] || 0, total: r.total || 0 };
  }
}

export default {
  async fetch(req, env) {
    const h = { "Access-Control-Allow-Origin": ORIGIN, "Vary": "Origin", "Cache-Control": "no-store", "Content-Type": "application/json" };
    if (new URL(req.url).pathname !== "/hits" || !["GET", "POST"].includes(req.method)) return new Response("{}", { status: 404, headers: h });
    const add = req.method === "POST";
    if (add && req.headers.get("Origin") !== ORIGIN) return new Response("{}", { status: 403, headers: h });
    const day = new Date(Date.now() + 9 * 36e5).toISOString().slice(0, 10);
    return new Response(JSON.stringify(await env.HITS.get(env.HITS.idFromName("showcase")).count(day, add)), { headers: h });
  },
};
