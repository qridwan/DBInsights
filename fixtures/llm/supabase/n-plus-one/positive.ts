import { supabase } from "../db";

// Fires: one query per user instead of one batched query.
export async function ordersPerUser(users: { id: number }[]) {
  const result = [];
  for (const user of users) {
    result.push(await supabase.from("orders").select("*").eq("user_id", user.id));
  }
  return result;
}
