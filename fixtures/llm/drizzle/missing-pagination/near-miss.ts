import { eq } from "drizzle-orm";
import { db } from "../db";
import { orders } from "../schema";

// Bounded with .limit(): does not fire.
export async function openOrdersPage(pageSize: number) {
  return db.select().from(orders).where(eq(orders.status, "open")).limit(pageSize);
}
