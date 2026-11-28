import { pool } from "../db";

// Fires: no LIMIT/OFFSET on a query that can return any number of rows.
export async function openOrders() {
  return pool.query("SELECT * FROM orders WHERE status = 'open'");
}
