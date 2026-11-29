import { PrismaClient } from "@prisma/client";

const prisma = new PrismaClient();

export async function main() {
  return prisma.user.findMany();
}
