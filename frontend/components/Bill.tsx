import { rupees } from "@/lib/format";
import type { Item } from "@/lib/types";

/** The lines of a cart, a preview or an order, with the total at the end. */
export function Bill({ items, total }: { items: Item[]; total: number }) {
  return (
    <table className="bill">
      <thead className="sr-only">
        <tr>
          <th>Quantity</th>
          <th>Dish</th>
          <th>Price</th>
        </tr>
      </thead>
      <tbody>
        {items.map((item) => (
          <tr key={item.dish_id}>
            <td>{item.quantity} ×</td>
            <td>{item.name}</td>
            <td>{rupees(item.price * item.quantity)}</td>
          </tr>
        ))}
      </tbody>
      <tfoot>
        <tr>
          <th colSpan={2}>Total</th>
          <td>{rupees(total)}</td>
        </tr>
      </tfoot>
    </table>
  );
}
