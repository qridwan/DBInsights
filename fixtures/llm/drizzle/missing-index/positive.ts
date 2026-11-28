import { eq } from "drizzle-orm";
import { db } from "../db";
import { orders } from "../schema";

// Filters on `status`, which schema.sql does not index.
export async function ordersByStatus(status: string) {
  return db.select().from(orders).where(eq(orders.status, status));
}
