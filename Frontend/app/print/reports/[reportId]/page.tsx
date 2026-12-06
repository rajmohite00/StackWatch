"use client";

import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { Printer } from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ErrorState } from "@/components/feedback/error-state";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { reportPreviewQueryOptions } from "@/lib/api/queries/reports";

export default function PrintableReportPage() {
  const params = useParams<{ reportId: string }>();
  const previewQuery = useQuery(reportPreviewQueryOptions(params.reportId));

  if (previewQuery.isLoading) {
    return (
      <div className="mx-auto max-w-5xl space-y-4 p-8">
        <Skeleton className="h-10 w-72" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }

  if (previewQuery.error || !previewQuery.data) {
    return (
      <div className="mx-auto max-w-3xl p-8">
        <ErrorState
          error={previewQuery.error ?? new Error("Report unavailable or expired.")}
          onRetry={() => void previewQuery.refetch()}
        />
      </div>
    );
  }

  const { report, project_name, headers, rows, summary } = previewQuery.data;
  const chartRows =
    report.type === "uptime"
      ? rows.slice(0, 30).map((r) => ({
          label: String(r.date ?? ""),
          uptime: Number(r.uptime_pct ?? 100),
        }))
      : [];

  return (
    <main className="mx-auto max-w-5xl space-y-6 bg-background p-6 text-text sm:p-10 print:bg-white print:p-0 print:text-black">
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-border pb-4">
        <div className="space-y-1">
          <p className="text-xs font-medium uppercase tracking-wider text-muted">
            StackWatch {report.type} Report
          </p>
          <h1 className="text-2xl font-semibold tracking-tight">{project_name}</h1>
          <p className="font-mono text-xs text-muted">
            Range: {report.range_start.slice(0, 10)} → {report.range_end.slice(0, 10)} · Format:{" "}
            {report.format.toUpperCase()}
          </p>
        </div>
        <Button type="button" size="sm" onClick={() => window.print()} className="print:hidden">
          <Printer className="h-4 w-4" />
          <span>Print / Save as PDF</span>
        </Button>
      </div>

      <section className="grid gap-3 sm:grid-cols-3">
        {Object.entries(summary).map(([key, val]) => (
          <div key={key} className="rounded-lg border border-border bg-surface p-3 print:bg-white">
            <p className="text-xs uppercase tracking-wider text-muted">{key.replace(/_/g, " ")}</p>
            <p className="mt-1 text-xl font-semibold text-text">
              {val == null ? "—" : String(val)}
            </p>
          </div>
        ))}
      </section>

      {chartRows.length > 0 && (
        <section className="rounded-lg border border-border bg-surface p-4 print:bg-white">
          <h2 className="mb-3 text-sm font-semibold text-text">Daily Uptime (%)</h2>
          <div className="h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartRows}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E5E7EB" />
                <XAxis dataKey="label" tick={{ fontSize: 11 }} />
                <YAxis domain={[0, 100]} tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="uptime" fill="#2563EB" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>
      )}

      <section className="overflow-x-auto rounded-lg border border-border">
        <table className="w-full border-collapse text-left text-xs">
          <thead>
            <tr className="border-b border-border bg-surface print:bg-gray-100">
              {headers.map((col) => (
                <th key={col} className="px-3 py-2 font-semibold uppercase tracking-wider text-muted">
                  {col.replace(/_/g, " ")}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 ? (
              <tr>
                <td colSpan={Math.max(headers.length, 1)} className="px-3 py-6 text-center text-muted">
                  No records recorded in the selected date window.
                </td>
              </tr>
            ) : (
              rows.map((row, idx) => (
                <tr key={idx} className="border-b border-border last:border-b-0">
                  {headers.map((col) => (
                    <td key={col} className="px-3 py-2 font-mono text-text">
                      {row[col] == null ? "—" : String(row[col])}
                    </td>
                  ))}
                </tr>
              ))
            )}
          </tbody>
        </table>
      </section>
    </main>
  );
}
