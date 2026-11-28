import { DataSource } from "typeorm";

export const dataSource = new DataSource({ type: "postgres" });
export const orderRepo = dataSource.getRepository("Order");
export const userRepo = dataSource.getRepository("User");
