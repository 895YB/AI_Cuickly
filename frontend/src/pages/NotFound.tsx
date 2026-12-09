import { Link } from "react-router";

export function NotFound() {
  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col justify-center gap-4 px-6">
      <h1 className="font-display text-4xl">Page not found</h1>
      <Link className="text-accent-text underline-offset-4 hover:underline" to="/">
        Back to home
      </Link>
    </main>
  );
}
