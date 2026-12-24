import Link from "next/link";

export default function Home() {
  return (
    <main className="home">
      <div>
        <p className="brand">Twiggy Genie</p>
        <h1>Say what you want to eat</h1>
        <p className="lead">
          Genie finds dishes that fit your diet, allergies and budget, and shows you the bill.
          Nothing is ordered until you say yes.
        </p>
        <div className="row">
          <Link className="button" href="/signup">
            Create an account
          </Link>
          <Link className="button quiet" href="/login">
            Log in
          </Link>
        </div>
      </div>
      <figure>
        <figcaption>Things you can ask</figcaption>
        <p className="bubble">Jain food, gluten free</p>
        <p className="bubble">Something spicy under 300, in 30 minutes</p>
        <p className="bubble">Dosa for two, no peanuts</p>
      </figure>
    </main>
  );
}
