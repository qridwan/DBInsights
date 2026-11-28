import { supabase } from "../db";

// Fires: two independent reads awaited one after another, not run concurrently.
export async function userAndOrderCounts(userId: number) {
  const user = await supabase.from("users").select("*").eq("id", userId).limit(1);
  const orderCount = await supabase.from("orders").select("*").eq("user_id", userId).limit(1);
  return { user, orderCount };
}
