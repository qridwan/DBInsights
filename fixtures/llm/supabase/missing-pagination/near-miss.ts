import { supabase } from "../db";

// Bounded with .limit(): does not fire.
export async function openOrdersPage(pageSize: number) {
  return supabase.from("orders").select("*").eq("status", "open").limit(pageSize);
}
