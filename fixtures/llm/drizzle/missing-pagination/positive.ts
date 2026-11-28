import { eq } from "drizzle-orm";
import { db } from "../db";
import { orders } from "../schema";

// Fires: no limit/offset/cursor bound on a query that can return any number of rows.
export async function openOrders() {
  return db.select().from(orders).where(eq(orders.status, "open"));
}
