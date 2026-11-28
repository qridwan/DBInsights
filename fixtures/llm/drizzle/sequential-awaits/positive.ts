import { eq } from "drizzle-orm";
import { db } from "../db";
import { users, orders } from "../schema";

// Fires: two independent reads awaited one after another, not run concurrently.
export async function userAndOrderCounts(userId: number) {
  const user = await db.select().from(users).where(eq(users.id, userId)).limit(1);
  const orderCount = await db.select().from(orders).where(eq(orders.userId, userId)).limit(1);
  return { user, orderCount };
}
