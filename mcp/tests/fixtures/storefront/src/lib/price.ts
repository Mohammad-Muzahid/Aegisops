export function vat(amount: number) {
  return amount * 0.05;
}
export const total = (amount: number) => amount + vat(amount);
