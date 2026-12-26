import { createHmac } from "node:crypto";
import pg from "pg";

async function run(sql: string) {
  const client = new pg.Client({ connectionString: process.env.DATABASE_URL });
  await client.connect();
  await client.query(sql);
  await client.end();
}

/** Back to a new installation. */
export const reset = () => run("TRUNCATE account, sign_in, throttle, job, watch, change, picture, preview CASCADE");

/** What happens after 90 days, or when the password is changed on another device. */
export const endSignIns = () => run("TRUNCATE sign_in");

/** The code `make up` prints. See setup_code in backend/app/account/service.py. */
export function setupCode(): string {
  const bytes = createHmac("sha256", process.env.SECRET_KEY!).update("setup-code").digest().subarray(0, 5);
  const bits = [...bytes].map((byte) => byte.toString(2).padStart(8, "0")).join("");
  const letters = bits.match(/.{5}/g)!.map((five) => "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"[parseInt(five, 2)]);
  return `${letters.slice(0, 4).join("")}-${letters.slice(4).join("")}`;
}
