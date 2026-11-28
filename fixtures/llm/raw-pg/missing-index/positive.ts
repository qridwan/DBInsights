import { pool } from "../db";

// Filters on `status`, which schema.sql does not index.
export async function ordersByStatus(status: string) {
  return pool.query("SELECT * FROM orders WHERE status = $1", [status]);
}
