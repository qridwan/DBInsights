import { orderRepo } from "../db";

// Bounded with take/skip: does not fire.
export async function openOrdersPage(pageSize: number, page: number) {
  return orderRepo.find({ where: { status: "open" }, take: pageSize, skip: page * pageSize });
}
