import { In } from "typeorm";
import { orderRepo } from "../db";

// One batched query instead of one per id: no loop around the call.
export async function ordersForUsersBatched(ids: number[]) {
  return orderRepo.findBy({ userId: In(ids) });
}
