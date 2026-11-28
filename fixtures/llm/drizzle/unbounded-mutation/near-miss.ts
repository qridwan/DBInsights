import { eq } from "drizzle-orm";
import { db } from "../db";
import { orders } from "../schema";

// Restricted by .where(): does not fire.
export async function clearCancelledOrders() {
  await db.delete(orders).where(eq(orders.status, "cancelled"));
}
