import { pool } from "../db";

// Bounded with LIMIT: does not fire.
export async function openOrdersPage(pageSize: number) {
  return pool.query("SELECT * FROM orders WHERE status = 'open' LIMIT $1", [pageSize]);
}
