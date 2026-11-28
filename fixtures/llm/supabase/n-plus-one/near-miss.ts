import { supabase } from "../db";

// One batched query instead of one per id: no loop around the call.
export async function ordersForUsersBatched(ids: number[]) {
  return supabase.from("orders").select("*").in("user_id", ids).limit(ids.length);
}
