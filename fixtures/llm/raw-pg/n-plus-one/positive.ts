import { pool } from "../db";

// Fires: one query per user instead of one batched query.
export async function ordersPerUser(users: { id: number }[]) {
  const result = [];
  for (const user of users) {
    result.push(await pool.query("SELECT * FROM orders WHERE user_id = $1", [user.id]));
  }
  return result;
}
