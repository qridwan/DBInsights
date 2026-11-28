import { pool } from "../db";

// Fires: deletes every row, no WHERE clause.
export async function clearAllOrders() {
  await pool.query("DELETE FROM orders");
}
