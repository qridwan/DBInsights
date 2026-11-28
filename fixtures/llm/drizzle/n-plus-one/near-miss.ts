import { inArray } from "drizzle-orm";
import { db } from "../db";
import { orders } from "../schema";

// One batched query instead of one per id: no loop around the call.
export async function ordersForUsersBatched(ids: number[]) {
  return db.select().from(orders).where(inArray(orders.userId, ids)).limit(ids.length);
}
