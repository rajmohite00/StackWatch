export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-background p-4">
      <div className="mb-6 text-center">
        <span className="text-lg font-semibold tracking-tight text-text">StackWatch</span>
      </div>
      <div className="w-full max-w-md">{children}</div>
    </div>
  );
}
