import { PrismaClient } from "@prisma/client";

const prisma = new PrismaClient();

export async function fixture() {
  return prisma.user.findMany();
}
