"use client";

import Link from "next/link";
import { useState } from "react";
import { api } from "@/lib/api";

export function Header() {
  const [error, setError] = useState("");

  async function logOut() {
    try {
      await api("POST", "/api/auth/logout");
      window.location.assign("/login"); // a full load, so nothing of this user stays in memory
    } catch {
      setError("Could not log out. Try again.");
    }
  }

  return (
    <header className="top">
      <Link href="/chat" className="brand">
        Twiggy Genie
      </Link>
      <nav>
        <Link href="/chat">Chat</Link>
        <Link href="/profile">Profile</Link>
        <Link href="/connect">Connect an AI app</Link>
        <button className="link" onClick={logOut}>
          Log out
        </button>
      </nav>
      {error && <p role="alert">{error}</p>}
    </header>
  );
}
