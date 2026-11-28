import { orderRepo } from "../db";

// Fires: no take/skip bound on a query that can return any number of rows.
export async function openOrders() {
  return orderRepo.findBy({ status: "open" });
}
