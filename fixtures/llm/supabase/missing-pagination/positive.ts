import { supabase } from "../db";

// Fires: no .limit()/.range() bound on a query that can return any number of rows.
export async function openOrders() {
  return supabase.from("orders").select("*").eq("status", "open");
}
