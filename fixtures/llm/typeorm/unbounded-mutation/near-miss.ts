import { orderRepo } from "../db";

// Restricted by criteria: does not fire.
export async function clearCancelledOrders() {
  await orderRepo.delete({ where: { status: "cancelled" } });
}
