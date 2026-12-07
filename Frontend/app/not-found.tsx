import Link from "next/link";

export default function NotFound() {
  return (
    <div className="flex min-h-[60vh] flex-col items-center justify-center gap-3 p-6 text-center">
      <h1 className="text-xl font-semibold text-text">Page not found</h1>
      <p className="max-w-md text-sm text-muted">
        The resource you requested does not exist or you do not have access to it.
      </p>
      <Link
        href="/"
        className="mt-2 rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:opacity-90"
      >
        Return home
      </Link>
    </div>
  );
}
