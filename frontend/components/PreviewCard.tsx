import { clock, rupees } from "@/lib/format";
import type { Preview } from "@/lib/types";
import { Bill } from "./Bill";

/** What each question's yes button says. Only "place" and "high_value" place the order. */
function yesLabel(preview: Preview): string {
  const total = rupees(preview.total);
  switch (preview.ask) {
    case "place":
      return `Confirm and place order, ${total}`;
    case "over_budget":
      return "Yes, go over my limit";
    case "first_yes":
      return `Yes, I want this for ${total}`;
    case "high_value":
      return `Yes, I am sure. Place order, ${total}`;
  }
}

export function PreviewCard(props: {
  preview: Preview;
  open: boolean; // false once it is answered, or a newer message closed it
  onConfirm: (pendingId: string) => void;
}) {
  const { preview, open } = props;
  return (
    <section className={open ? "slip" : "slip closed"} aria-label="Order preview">
      <h3>{preview.restaurant?.name}</h3>
      <Bill items={preview.items} total={preview.total} />
      <p>
        Arrives in about <strong>{preview.eta_minutes} minutes</strong> at {preview.address}
      </p>
      {preview.warnings.map((warning) => (
        <p className="warning" key={warning}>
          {warning}
        </p>
      ))}
      {open ? (
        <>
          <button className="button" onClick={() => props.onConfirm(preview.pending_id)}>
            {yesLabel(preview)}
          </button>
          <p className="hint">
            Or type yes. Any other message leaves it unordered.
            {preview.expires_at && ` Valid until ${clock(preview.expires_at)}.`}
          </p>
        </>
      ) : (
        <p className="hint">This question is closed.</p>
      )}
    </section>
  );
}
