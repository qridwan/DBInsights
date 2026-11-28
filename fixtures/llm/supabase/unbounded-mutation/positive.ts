import { supabase } from "../db";

// Fires: no .eq()/.match() filter restricting which rows are updated.
export async function markAllShipped() {
  await supabase.from("orders").update({ status: "shipped" });
}
