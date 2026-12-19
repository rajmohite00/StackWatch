import Link from "next/link";
import { BrandWordmark } from "@/components/layout/brand";
import { ProductPreview } from "@/components/marketing/product-preview";

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="grid min-h-screen bg-background lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
      {/* Form column */}
      <div className="flex min-h-screen flex-col px-5 py-6 sm:px-10">
        <Link href="/" aria-label="StackWatch home" className="self-start rounded-md">
          <BrandWordmark />
        </Link>
        <div className="flex flex-1 items-center justify-center py-10">
          <div className="sw-page-enter w-full max-w-[400px]">{children}</div>
        </div>
        <p className="text-xs text-subtle">
          Uptime, API and SSL monitoring for small software teams
        </p>
      </div>

      {/* Product panel */}
      <aside className="relative hidden overflow-hidden border-l border-border bg-surface-raised/50 lg:flex lg:flex-col lg:justify-center lg:px-12 xl:px-20">
        <div className="sw-page-enter mx-auto w-full max-w-[560px] [animation-delay:100ms]">
          <p className="text-sm text-muted">When a check fails, StackWatch shows you</p>
          <p className="mt-1 text-[22px] leading-snug font-medium tracking-[-0.015em] text-text">
            the incident, the deploy before it, and a likely cause
          </p>
          <ProductPreview className="mt-8" />
        </div>
      </aside>
    </div>
  );
}
