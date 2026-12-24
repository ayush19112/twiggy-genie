"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { Form } from "@/components/Form";
import { api } from "@/lib/api";

export default function LogIn() {
  const router = useRouter();

  async function logIn(form: FormData) {
    await api("POST", "/api/auth/login", {
      email: form.get("email"),
      password: form.get("password"),
    });
    router.push("/chat");
  }

  return (
    <main className="page">
      <Link href="/" className="brand">
        Twiggy Genie
      </Link>
      <h1>Log in</h1>
      <Form button="Log in" onSubmit={logIn}>
        <label>
          Email
          <input name="email" type="email" required autoComplete="email" />
        </label>
        <label>
          Password
          <input name="password" type="password" required autoComplete="current-password" />
        </label>
      </Form>
      <p>
        New here? <Link href="/signup">Create an account</Link>
      </p>
    </main>
  );
}
