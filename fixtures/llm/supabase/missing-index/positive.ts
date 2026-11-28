import { supabase } from "../db";

// Filters on `status`, which schema.sql does not index.
export async function ordersByStatus(status: string) {
  return supabase.from("orders").select("*").eq("status", status);
}
