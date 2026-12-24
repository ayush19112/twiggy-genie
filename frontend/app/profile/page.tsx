"use client";

import { useEffect, useState } from "react";
import { Form } from "@/components/Form";
import { Header } from "@/components/Header";
import { ProfileFields, readProfile } from "@/components/ProfileFields";
import { api } from "@/lib/api";
import type { Profile } from "@/lib/types";

export default function ProfilePage() {
  const [profile, setProfile] = useState<Profile>();
  const [note, setNote] = useState("Loading your profile");

  useEffect(() => {
    api<Profile>("GET", "/api/profile")
      .then((loaded) => {
        setProfile(loaded);
        setNote("");
      })
      .catch((error) => setNote(error.message));
  }, []);

  async function save(form: FormData) {
    setNote("");
    await api("PUT", "/api/profile", readProfile(form));
    setNote("Saved. Genie uses this from your next message.");
  }

  return (
    <>
      <Header />
      <main className="page">
        <h1>Your profile</h1>
        {profile && (
          <Form button="Save profile" onSubmit={save}>
            <ProfileFields profile={profile} />
          </Form>
        )}
        <p role="status">{note}</p>
      </main>
    </>
  );
}
