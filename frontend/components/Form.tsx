"use client";

import { useState, type FormEvent, type ReactNode } from "react";

/** A form that shows when it is working and what went wrong. */
export function Form(props: {
  button: string;
  onSubmit: (form: FormData) => Promise<void>;
  children: ReactNode;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      await props.onSubmit(form);
    } catch (problem) {
      setError((problem as Error).message);
    }
    setBusy(false);
  }

  return (
    <form onSubmit={submit}>
      {props.children}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button className="button" disabled={busy}>
        {busy ? "Please wait" : props.button}
      </button>
    </form>
  );
}
