import { pool } from "../db";

// Fires: two independent reads awaited one after another, not run concurrently.
export async function userAndOrderCounts(userId: number) {
  const user = await pool.query("SELECT * FROM users WHERE id = $1 LIMIT 1", [userId]);
  const orderCount = await pool.query("SELECT * FROM orders WHERE user_id = $1 LIMIT 1", [userId]);
  return { user, orderCount };
}
