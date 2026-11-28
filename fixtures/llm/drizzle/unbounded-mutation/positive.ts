import { db } from "../db";
import { orders } from "../schema";

// Fires: deletes every row, no criteria.
export async function clearAllOrders() {
  await db.delete(orders);
}
