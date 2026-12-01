import { api } from "./client";

export function loadOrders(): Promise<unknown> {
  return api.get("/orders");
}

export const formatPrice = (value: number) => `AED ${value.toFixed(2)}`;

class Cart {
  total(): number {
    return 0;
  }
}
