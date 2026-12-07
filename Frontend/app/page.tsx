import Link from "next/link";

export default function HomePage() {
  return (
    <main className="flex min-h-screen flex-col items-center justify-center bg-background p-6 text-center">
      <h1 className="text-2xl font-semibold tracking-tight text-text">StackWatch</h1>
      <p className="mt-2 max-w-md text-sm text-muted">
        Deployment intelligence and synthetic application monitoring for small software teams.
      </p>
      <div className="mt-6 flex gap-3">
        <Link
          href="/login"
          className="rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:opacity-90"
        >
          Sign in
        </Link>
        <Link
          href="/signup"
          className="rounded-lg border border-border-strong bg-surface px-4 py-2 text-sm font-medium text-text hover:bg-background"
        >
          Create account
        </Link>
      </div>
    </main>
  );
}
