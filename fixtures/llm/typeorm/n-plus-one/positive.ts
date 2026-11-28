import { orderRepo } from "../db";

// Fires: one query per user instead of one batched query.
export async function ordersPerUser(users: { id: number }[]) {
  const result = [];
  for (const user of users) {
    result.push(await orderRepo.findBy({ userId: user.id }));
  }
  return result;
}
