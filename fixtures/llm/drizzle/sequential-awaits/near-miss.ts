import { eq } from "drizzle-orm";
import { db } from "../db";
import { users, orders } from "../schema";

// Run concurrently: does not fire.
export async function userAndOrderCountsFast(userId: number) {
  const [user, orderCount] = await Promise.all([
    db.select().from(users).where(eq(users.id, userId)).limit(1),
    db.select().from(orders).where(eq(orders.userId, userId)).limit(1),
  ]);
  return { user, orderCount };
}
