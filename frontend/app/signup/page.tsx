"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { Form } from "@/components/Form";
import { ProfileFields, readProfile } from "@/components/ProfileFields";
import { api } from "@/lib/api";

export default function SignUp() {
  const router = useRouter();

  async function signUp(form: FormData) {
    await api("POST", "/api/auth/signup", {
      email: form.get("email"),
      password: form.get("password"),
      ...readProfile(form),
    });
    router.push("/chat");
  }

  return (
    <main className="page">
      <Link href="/" className="brand">
        Twiggy Genie
      </Link>
      <h1>Create an account</h1>
      <Form button="Create account" onSubmit={signUp}>
        <label>
          Email
          <input name="email" type="email" required maxLength={300} autoComplete="email" />
        </label>
        <label>
          Password, at least 8 characters
          <input
            name="password"
            type="password"
            required
            minLength={8}
            maxLength={300}
            autoComplete="new-password"
          />
        </label>
        <ProfileFields />
      </Form>
      <p>
        Have an account? <Link href="/login">Log in</Link>
      </p>
    </main>
  );
}
