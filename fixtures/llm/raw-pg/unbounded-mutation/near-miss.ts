import { pool } from "../db";

// Restricted by WHERE: does not fire.
export async function clearCancelledOrders() {
  await pool.query("DELETE FROM orders WHERE status = 'cancelled'");
}
