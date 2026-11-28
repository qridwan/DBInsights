import { eq } from "drizzle-orm";
import { db } from "../db";
import { orders } from "../schema";

// Fires: one query per user instead of one batched query.
export async function ordersPerUser(users: { id: number }[]) {
  const result = [];
  for (const user of users) {
    result.push(await db.select().from(orders).where(eq(orders.userId, user.id)));
  }
  return result;
}
