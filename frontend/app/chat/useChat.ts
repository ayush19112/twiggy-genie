"use client";

import { useEffect, useRef, useState } from "react";
import { isFinished } from "@/components/OrderCard";
import { api, ApiError, stream } from "@/lib/api";
import type { Cart, Message, Order, Profile, SavedChat, TurnEvent } from "@/lib/types";

/** Everything the chat page knows, and the actions that change it. */
export function useChat() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [cart, setCart] = useState<Cart>();
  const [profile, setProfile] = useState<Profile>();
  const [activeOrders, setActiveOrders] = useState<Order[]>([]);
  const [pendingId, setPendingId] = useState<string | null>(null); // the open question, if any
  const [busy, setBusy] = useState(false);
  const [loadError, setLoadError] = useState("");
  const chatId = useRef<number | null>(null); // null: made when the first message is sent
  const running = useRef(false); // like busy, but true at once, so a double click sends one turn
  const nextId = useRef(0);
  const cartVersion = useRef(0);

  useEffect(() => {
    load();
  }, []);

  /** The newest chat, as the server has it. If the page has got new messages while this
   *  waited, the answer is out of date and is dropped. */
  async function load() {
    const idBefore = nextId.current;
    setLoadError("");
    try {
      const [chats, newCart, newProfile, orders] = await Promise.all([
        api<{ chat_id: number }[]>("GET", "/api/chats"),
        api<Cart>("GET", "/api/cart"),
        api<Profile>("GET", "/api/profile"),
        loadOrders(),
      ]);
      const saved = chats.length
        ? await api<SavedChat>("GET", `/api/chats/${chats[0].chat_id}/messages`)
        : null;
      if (nextId.current !== idBefore) return;
      if (saved) {
        chatId.current = saved.chat_id;
        setMessages(
          saved.messages.map((message) => ({
            ...message,
            id: nextId.current++,
            events: message.events.map((event) => withCurrentOrder(event, orders)),
          })),
        );
        setPendingId(saved.pending?.pending_id ?? null);
      }
      setCart(newCart);
      setProfile(newProfile);
    } catch (error) {
      setLoadError((error as Error).message);
    }
  }

  async function loadOrders(): Promise<Order[]> {
    const orders = await api<Order[]>("GET", "/api/orders");
    setActiveOrders(orders.filter((order) => !isFinished(order)));
    return orders;
  }

  function newChat() {
    chatId.current = null;
    setMessages([]);
    setPendingId(null);
    setActiveOrders([]); // some of them have been delivered since the page loaded
    loadOrders().catch((error) => setLoadError(error.message));
  }

  function add(role: Message["role"], text: string): number {
    const id = nextId.current++;
    setMessages((all) => [...all, { id, role, text, events: [] }]);
    return id;
  }

  /** Send a message, or confirm a question, and show the answer while it arrives.
   *  One turn at a time: until it is done, a second call does nothing. */
  async function runTurn(shown: string, action: "messages" | "confirm", body: object) {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setPendingId(null); // the server closes the open question too, whatever the message is
    add("user", shown);
    const answer = add("assistant", "");
    try {
      chatId.current ??= (await api<{ chat_id: number }>("POST", "/api/chats")).chat_id;
      let done = false;
      for await (const event of stream(`/api/chats/${chatId.current}/${action}`, body)) {
        show(answer, event);
        done = event.type === "done";
      }
      if (!done) throw new Error("the stream ended early");
    } catch (error) {
      show(answer, { type: "error", data: { code: "page", message: sendError(error), retry_after: null } });
    }
    running.current = false;
    setBusy(false);
    refreshCart();
  }

  /** Put one event where it belongs: the answer, the cart, or the open question. */
  function show(answer: number, event: TurnEvent) {
    if (event.type === "done") return;
    if (event.type === "cart") {
      cartVersion.current++;
      setCart(event.data);
      return;
    }
    if (event.type === "preview") setPendingId(event.data.pending_id);
    setMessages((all) =>
      all.map((message) => {
        if (message.id !== answer) return message;
        if (event.type === "text") return { ...message, text: message.text + event.data.text };
        return { ...message, events: [...message.events, event] };
      }),
    );
  }

  /** A message can save a restriction without a cart event, so ask after each turn. */
  async function refreshCart() {
    const version = ++cartVersion.current;
    const fresh = await api<Cart>("GET", "/api/cart").catch(() => null);
    // Something newer may have come while we waited.
    if (fresh && version === cartVersion.current) setCart(fresh);
  }

  async function clearRestrictions() {
    const cleared = await api<Cart>("DELETE", "/api/cart/restrictions");
    cartVersion.current++;
    setCart(cleared);
  }

  return {
    messages,
    cart,
    profile,
    activeOrders,
    pendingId,
    busy,
    loadError,
    load,
    newChat,
    clearRestrictions,
    send: (text: string) => runTurn(text, "messages", { text }),
    confirm: (pendingId: string) => runTurn("yes", "confirm", { pending_id: pendingId }),
    addStatus: (text: string) => add("status", text),
  };
}

/** A saved chat has each order as it was then. Show it as it is now. */
function withCurrentOrder(event: TurnEvent, orders: Order[]): TurnEvent {
  if (event.type !== "order_status") return event;
  const now = orders.find((order) => order.order_id === event.data.order_id);
  return now ? { type: "order_status", data: now } : event;
}

function sendError(error: unknown): string {
  if (error instanceof ApiError && error.status === 409) {
    return "That question is no longer open, so nothing was ordered. Ask Genie to show the order again.";
  }
  if (error instanceof ApiError && error.status > 0) return error.message;
  // The request may have reached the server, and Genie finishes a turn even if we are gone.
  return "The connection was lost, but Genie may have finished. Reload the page to see the answer before you try again.";
}
