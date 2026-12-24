"use client";

import { useEffect, useState } from "react";
import { Header } from "@/components/Header";
import { api } from "@/lib/api";

/** The token is only in this page's memory: leave the page and it is gone. */
export default function Connect() {
  const [url, setUrl] = useState("");
  const [token, setToken] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => setUrl(`${window.location.origin}/mcp`), []);

  async function create() {
    setBusy(true);
    setError("");
    try {
      setToken((await api<{ token: string }>("POST", "/api/auth/mcp-token")).token);
    } catch (problem) {
      setError((problem as Error).message);
    }
    setBusy(false);
  }

  return (
    <>
      <Header />
      <main className="page">
        <h1>Connect an AI app</h1>
        <p>
          Any app that speaks MCP over HTTP can order for you, with your diet, allergies and budget
          applied. Give it this address and a token.
        </p>
        <CopyField label="Server address" value={url} />
        {token ? (
          <>
            <CopyField label="Header to send" value={`Authorization: Bearer ${token}`} />
            <CopyField label="Token only" value={token} />
            <p className="warning">
              Copy it now. It is not shown again after you leave this page. Anyone who has it can
              order as you.
            </p>
          </>
        ) : (
          <button className="button" onClick={create} disabled={busy}>
            {busy ? "Please wait" : "Get MCP token"}
          </button>
        )}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </main>
    </>
  );
}

function CopyField({ label, value }: { label: string; value: string }) {
  const [note, setNote] = useState("Copy");

  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setNote("Copied");
    } catch {
      setNote("Select and copy it yourself");
    }
  }

  return (
    <div className="copy">
      <label>
        {label}
        <input readOnly value={value} onFocus={(event) => event.target.select()} />
      </label>
      <button className="button quiet" onClick={copy} aria-label={`${note}: ${label}`}>
        {note}
      </button>
    </div>
  );
}
