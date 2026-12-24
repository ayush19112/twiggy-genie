"use client";

import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { CartPanel } from "@/components/CartPanel";
import { Header } from "@/components/Header";
import { MessageView } from "@/components/MessageView";
import { OrderCard } from "@/components/OrderCard";
import type { Message, TurnEvent } from "@/lib/types";
import { useChat } from "./useChat";

const EXAMPLES = ["Jain food, gluten free", "Order a masala dosa", "Something spicy under 300"];

export default function ChatPage() {
  const chat = useChat();
  const log = useRef<HTMLDivElement>(null);
  const atBottom = useRef(true); // someone who has scrolled up to read is left there
  const last = chat.messages.at(-1);
  const ordersInChat = latestOrderEvents(chat.messages);
  const shownIds = [...ordersInChat].map((e) => e.type === "order_status" && e.data.order_id);
  const otherOrders = chat.activeOrders.filter((order) => !shownIds.includes(order.order_id));

  useEffect(() => {
    if (atBottom.current) log.current?.scrollTo({ top: log.current.scrollHeight });
  }, [chat.messages]);

  function onScroll() {
    const { scrollHeight, scrollTop, clientHeight } = log.current!;
    atBottom.current = scrollHeight - scrollTop - clientHeight < 80;
  }

  function send(text: string) {
    atBottom.current = true;
    chat.send(text);
  }

  function confirm(pendingId: string) {
    atBottom.current = true;
    log.current?.focus(); // the button disappears, and would take the keyboard focus with it
    chat.confirm(pendingId);
  }

  if (!chat.cart || !chat.profile) {
    return (
      <>
        <Header />
        <main className="page">
          <p role="status">{chat.loadError || "Loading your chat"}</p>
          {chat.loadError && (
            <button className="button" onClick={chat.load}>
              Try again
            </button>
          )}
        </main>
      </>
    );
  }

  return (
    <div className="chat-page">
      <Header />
      <main className="chat">
        <aside>
          <CartPanel
            cart={chat.cart}
            profile={chat.profile}
            busy={chat.busy}
            onClear={chat.clearRestrictions}
          />
          {otherOrders.map((order) => (
            <OrderCard key={order.order_id} first={order} onChange={chat.addStatus} />
          ))}
        </aside>
        <section className="talk" aria-label="Chat">
          <div
            className="log"
            role="log"
            aria-label="Messages"
            aria-busy={chat.busy}
            tabIndex={0}
            ref={log}
            onScroll={onScroll}
          >
            {chat.messages.length === 0 && (
              <div className="empty">
                <h1>What would you like to eat?</h1>
                <p>
                  Name a dish, a cuisine, a price or a time. Delivering to {chat.profile.address},{" "}
                  {chat.profile.city}.
                </p>
                {EXAMPLES.map((text) => (
                  <button className="button quiet" key={text} onClick={() => send(text)}>
                    {text}
                  </button>
                ))}
              </div>
            )}
            {chat.messages.map((message) => (
              <MessageView
                key={message.id}
                message={message}
                running={chat.busy && message === chat.messages.findLast((m) => m.role === "assistant")}
                pendingId={chat.pendingId}
                latestOrderEvents={ordersInChat}
                onConfirm={confirm}
                onOrderChange={chat.addStatus}
              />
            ))}
            {last?.role === "user" && (
              <p className="warning">
                Genie had not finished this answer when the page loaded.{" "}
                <button className="link" onClick={chat.load}>
                  Check again
                </button>
              </p>
            )}
            {chat.loadError && <p className="error">{chat.loadError}</p>}
          </div>
          <Composer busy={chat.busy} onSend={send} onNewChat={chat.newChat} />
        </section>
      </main>
    </div>
  );
}

function Composer(props: { busy: boolean; onSend: (text: string) => void; onNewChat: () => void }) {
  const [text, setText] = useState("");

  function send(event?: FormEvent) {
    event?.preventDefault();
    if (props.busy || !text.trim()) return; // while Genie works you can type, but not send
    props.onSend(text.trim());
    setText("");
  }

  function onKeyDown(event: KeyboardEvent) {
    // isComposing: Enter that only picks a word in a Hindi or other input method.
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      send();
    }
  }

  return (
    <form className="composer" onSubmit={send}>
      <label className="sr-only" htmlFor="message">
        Message to Genie
      </label>
      <textarea
        id="message"
        rows={2}
        maxLength={1000}
        placeholder="Dosa for two, no peanuts"
        value={text}
        onChange={(event) => setText(event.target.value)}
        onKeyDown={onKeyDown}
      />
      <button className="button" disabled={props.busy || !text.trim()}>
        Send
      </button>
      <button type="button" className="link" onClick={props.onNewChat} disabled={props.busy}>
        New chat
      </button>
    </form>
  );
}

/** For each order, its newest event in the chat. */
function latestOrderEvents(messages: Message[]): Set<TurnEvent> {
  const latest = new Map<number, TurnEvent>();
  for (const message of messages) {
    for (const event of message.events) {
      if (event.type === "order_status") latest.set(event.data.order_id, event);
    }
  }
  return new Set(latest.values());
}
