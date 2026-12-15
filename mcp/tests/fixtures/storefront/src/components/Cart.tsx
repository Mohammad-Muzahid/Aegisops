import { memo } from "react";
import { grandTotal } from "@/lib";

const Cart = memo(({ amount }: { amount: number }) => {
  const save = () => fetch("/api/orders");
  return <button onClick={save}>{grandTotal(amount)}</button>;
});
export default Cart;
