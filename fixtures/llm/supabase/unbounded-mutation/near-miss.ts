import { supabase } from "../db";

// Restricted by .eq(): does not fire.
export async function markOrderShipped(orderId: number) {
  await supabase.from("orders").update({ status: "shipped" }).eq("id", orderId);
}
