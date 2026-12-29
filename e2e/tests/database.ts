import { createHmac } from "node:crypto";
import pg from "pg";

const DEADLOCK = "40P01";

async function run(sql: string, tries = 5): Promise<void> {
  const client = new pg.Client({ connectionString: process.env.DATABASE_URL });
  await client.connect();
  try {
    await client.query(sql);
  } catch (error) {
    // Emptying tables can collide with a request of the page before. Then nothing was done.
    if ((error as { code?: string }).code !== DEADLOCK || tries === 1) throw error;
    return await run(sql, tries - 1);
  } finally {
    await client.end();
  }
}

/** Back to a new installation. sign_in comes before account, as in the app's own requests, or the two can block each other. */
export const reset = () =>
  run(
    "TRUNCATE sign_in, account, throttle, job, watch, change, picture, preview, push_keys, push_device, telegram_bot, channel_problem, login, clearance, ai_model CASCADE",
  );

/** What happens after 90 days, or when the password is changed on another device. */
export const endSignIns = () => run("TRUNCATE sign_in");

/** The code `make up` prints. See setup_code in backend/app/account/service.py. */
export function setupCode(): string {
  const bytes = createHmac("sha256", process.env.SECRET_KEY!).update("setup-code").digest().subarray(0, 5);
  const bits = [...bytes].map((byte) => byte.toString(2).padStart(8, "0")).join("");
  const letters = bits.match(/.{5}/g)!.map((five) => "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"[parseInt(five, 2)]);
  return `${letters.slice(0, 4).join("")}-${letters.slice(4).join("")}`;
}

/** Many changes of a watch, one per hour, the newest an hour ago. */
export const addChanges = (watch: string, count: number) =>
  run(`WITH new AS (
    INSERT INTO change (id, watch_id, found_at, description)
    SELECT gen_random_uuid(), '${watch}', now() - n * interval '1 hour', 'Number: 0 → ' || n FROM generate_series(1, ${count}) n
    RETURNING id, found_at
  )
  INSERT INTO changed_text (id, change_id, position, name, before, after)
  SELECT gen_random_uuid(), id, 0, 'Number', '0', row_number() OVER (ORDER BY found_at DESC)::text FROM new`);

export const setFoundAt = (watch: string, foundAt: string) => run(`UPDATE change SET found_at = '${foundAt}' WHERE watch_id = '${watch}'`);

/** As if the alerts about this watch's changes had never arrived. */
export const undeliver = (watch: string) =>
  run(`INSERT INTO delivery (id, alert_id, channel, state, tries)
    SELECT gen_random_uuid(), id, 'push', 'failed', 1 FROM alert WHERE watch_id = '${watch}' AND change_id IS NOT NULL`);

/** As if their time was over. */
export const forgetPictures = () => run("UPDATE changed_text SET before_picture_id = NULL, after_picture_id = NULL");

/** What the checker writes down once a minute about FlareSolverr. */
export const setCloudflare = (state: "off" | "ready" | "not_answering") =>
  run(`INSERT INTO helper (id, state) VALUES (1, '${state}') ON CONFLICT (id) DO UPDATE SET state = excluded.state`);
