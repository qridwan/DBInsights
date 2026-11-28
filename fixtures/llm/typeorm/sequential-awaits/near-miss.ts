import { userRepo, orderRepo } from "../db";

// Run concurrently: does not fire.
export async function userAndOrderCountsFast(userId: number) {
  const [user, orderCount] = await Promise.all([
    userRepo.findOneBy({ id: userId }),
    orderRepo.findBy({ userId }),
  ]);
  return { user, orderCount };
}
