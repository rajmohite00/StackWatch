export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-background p-4">
      {/* Brand mark */}
      <div className="mb-8 flex flex-col items-center gap-2 text-center">
        <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-accent shadow-[var(--shadow-elevated)]">
          <span className="text-sm font-bold text-white">SW</span>
        </div>
        <span className="text-lg font-bold tracking-tight text-text">StackWatch</span>
        <span className="text-sm text-muted">Monitor. Alert. Resolve.</span>
      </div>
      <div className="w-full max-w-md">{children}</div>
    </div>
  );
}
