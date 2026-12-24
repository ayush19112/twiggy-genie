import type { Message, TurnEvent } from "@/lib/types";
import { OrderCard } from "./OrderCard";
import { PreviewCard } from "./PreviewCard";
import { ToolTrace } from "./ToolTrace";

export function MessageView(props: {
  message: Message;
  running: boolean;
  pendingId: string | null;
  latestOrderEvents: Set<TurnEvent>; // an order has one card, at its newest event in the chat
  onConfirm: (pendingId: string) => void;
  onOrderChange: (text: string) => void;
}) {
  const { message, running } = props;
  if (message.role === "user") {
    return (
      <p className="bubble">
        <span className="sr-only">You: </span>
        {message.text}
      </p>
    );
  }
  if (message.role === "status") return <p className="status-line">{message.text}</p>;

  return (
    <article className="answer" aria-label="Genie">
      <ToolTrace events={message.events} running={running} />
      {/* The text is plain, so the ** that some models write is dropped. */}
      {message.text && <p className="words">{message.text.replaceAll("**", "")}</p>}
      {running && <p className="working">Genie is working</p>}
      {message.events.map((event, index) => {
        if (event.type === "preview") {
          return (
            <PreviewCard
              key={index}
              preview={event.data}
              open={event.data.pending_id === props.pendingId && !running}
              onConfirm={props.onConfirm}
            />
          );
        }
        if (event.type === "order_status" && props.latestOrderEvents.has(event)) {
          return <OrderCard key={index} first={event.data} onChange={props.onOrderChange} />;
        }
        if (event.type === "error") {
          const wait = event.data.retry_after;
          return (
            <p className="error" role="alert" key={index}>
              {event.data.message}
              {wait !== null && ` The model asks us to wait ${wait} seconds.`}
            </p>
          );
        }
        return null;
      })}
    </article>
  );
}
