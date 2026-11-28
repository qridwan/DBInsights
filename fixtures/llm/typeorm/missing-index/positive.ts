import { orderRepo } from "../db";

// Filters on `status`, which schema.sql does not index.
export async function ordersByStatus(status: string) {
  return orderRepo.findBy({ status });
}
