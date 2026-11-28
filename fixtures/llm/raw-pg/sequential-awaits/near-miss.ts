import { pool } from "../db";

// Run concurrently: does not fire.
export async function userAndOrderCountsFast(userId: number) {
  const [user, orderCount] = await Promise.all([
    pool.query("SELECT * FROM users WHERE id = $1 LIMIT 1", [userId]),
    pool.query("SELECT * FROM orders WHERE user_id = $1 LIMIT 1", [userId]),
  ]);
  return { user, orderCount };
}
