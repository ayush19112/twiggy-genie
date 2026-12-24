"use client";

import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { clock } from "@/lib/format";
import type { Order, OrderResult } from "@/lib/types";
import { Bill } from "./Bill";

const POLL_MS = 10_000;
const STAGES: Record<string, string> = {
  PLACED: "Placed",
  ACCEPTED: "Accepted",
  PREPARING: "Being prepared",
  OUT_FOR_DELIVERY: "Out for delivery",
  DELIVERED: "Delivered",
};

export function isFinished(order: Order): boolean {
  return order.order_status === "DELIVERED" || order.order_status === "CANCELLED";
}

/** Shows one order and asks the server for its status until it is delivered or cancelled. */
export function OrderCard(props: { first: Order; onChange: (text: string) => void }) {
  const [order, setOrder] = useState(props.first);
  const [error, setError] = useState("");
  const status = useRef(props.first.order_status);
  const id = props.first.order_id;
  const finished = isFinished(order);

  function show(next: Order) {
    if (status.current === "CANCELLED") return; // an answer that was asked before the cancel
    if (next.order_status !== status.current) props.onChange(changeText(next));
    status.current = next.order_status;
    setOrder(next);
  }

  useEffect(() => {
    if (finished) return;
    let timer: ReturnType<typeof setTimeout>;
    let stopped = false;
    async function poll() {
      try {
        const result = await api<OrderResult>("GET", `/api/orders/${id}`);
        if (stopped) return;
        if (result.order) show(result.order);
        setError("");
      } catch {
        if (stopped) return;
        setError("Could not refresh the status. Trying again.");
      }
      timer = setTimeout(poll, POLL_MS);
    }
    timer = setTimeout(poll, POLL_MS);
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [id, finished]);

  async function cancel() {
    setError("");
    try {
      const result = await api<OrderResult>("POST", `/api/orders/${id}/cancel`);
      if (result.order) show(result.order);
      if (result.status !== "ok") setError(result.message);
    } catch (problem) {
      setError((problem as Error).message);
    }
  }

  return (
    <section className="slip" aria-label={`Order ${id}`}>
      <h3>
        Order #{id}, {order.restaurant_name}
      </h3>
      {order.order_status === "CANCELLED" ? (
        <p className="warning">Cancelled</p>
      ) : (
        <Progress status={order.order_status} />
      )}
      <Bill items={order.items} total={order.total} />
      <p className="hint">
        Placed at {clock(order.placed_at)}, about {order.eta_minutes} minutes to {order.address}
      </p>
      {order.can_cancel && (
        <button className="button quiet" onClick={cancel}>
          Cancel order
        </button>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}

function Progress({ status }: { status: string }) {
  const reached = Object.keys(STAGES).indexOf(status);
  return (
    <ol className="progress">
      {Object.values(STAGES).map((label, index) => (
        <li
          key={label}
          className={index <= reached ? "reached" : ""}
          aria-current={index === reached ? "step" : undefined}
        >
          {label}
        </li>
      ))}
    </ol>
  );
}

function changeText(order: Order): string {
  const name = `Order #${order.order_id}`;
  if (order.order_status === "CANCELLED") return `${name} is cancelled`;
  return `${name}: ${STAGES[order.order_status].toLowerCase()}`;
}
