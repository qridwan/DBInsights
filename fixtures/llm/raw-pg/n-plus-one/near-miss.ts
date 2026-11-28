import { pool } from "../db";

// One batched query instead of one per id: no loop around the call.
export async function ordersForUsersBatched(ids: number[]) {
  return pool.query("SELECT * FROM orders WHERE user_id = ANY($1) LIMIT $2", [ids, ids.length]);
}
