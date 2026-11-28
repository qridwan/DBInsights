import { supabase } from "../db";

// Run concurrently: does not fire.
export async function userAndOrderCountsFast(userId: number) {
  const [user, orderCount] = await Promise.all([
    supabase.from("users").select("*").eq("id", userId).limit(1),
    supabase.from("orders").select("*").eq("user_id", userId).limit(1),
  ]);
  return { user, orderCount };
}
