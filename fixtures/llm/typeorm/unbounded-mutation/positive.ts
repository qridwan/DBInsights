import { orderRepo } from "../db";

// Fires: deletes by an empty criteria object, matching every row.
export async function clearAllOrders() {
  await orderRepo.delete({});
}
