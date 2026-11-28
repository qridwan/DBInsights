import { userRepo, orderRepo } from "../db";

// Fires: two independent reads awaited one after another, not run concurrently.
export async function userAndOrderCounts(userId: number) {
  const user = await userRepo.findOneBy({ id: userId });
  const orderCount = await orderRepo.findBy({ userId });
  return { user, orderCount };
}
