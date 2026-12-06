import { Fragment } from "react";

function renderInlineCode(text: string): React.ReactNode[] {
  const parts = text.split(/(`[^`]+`)/g);
  return parts.map((part, idx) => {
    if (part.startsWith("`") && part.endsWith("`") && part.length >= 2) {
      return (
        <code
          key={idx}
          className="rounded border border-border bg-background px-1 py-0.5 font-mono text-[0.85em] text-text"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    return <Fragment key={idx}>{part}</Fragment>;
  });
}

/**
 * Minimal safe Markdown subset renderer (paragraphs, lists, inline code).
 * Never interprets raw HTML or arbitrary link targets.
 */
export function SafeMarkdown({
  content,
  className,
}: {
  content: string;
  className?: string;
}) {
  const blocks = content
    .split(/\n{2,}/)
    .map((b) => b.trim())
    .filter(Boolean);

  return (
    <div className={className ?? "space-y-2 text-sm text-text"}>
      {blocks.map((block, bIdx) => {
        const lines = block.split("\n").map((l) => l.trim()).filter(Boolean);
        const isUnordered = lines.length > 0 && lines.every((l) => /^[-*]\s+/.test(l));
        if (isUnordered) {
          return (
            <ul key={bIdx} className="list-disc space-y-1 pl-5">
              {lines.map((line, lIdx) => (
                <li key={lIdx}>{renderInlineCode(line.replace(/^[-*]\s+/, ""))}</li>
              ))}
            </ul>
          );
        }
        const isOrdered = lines.length > 0 && lines.every((l) => /^\d+\.\s+/.test(l));
        if (isOrdered) {
          return (
            <ol key={bIdx} className="list-decimal space-y-1 pl-5">
              {lines.map((line, lIdx) => (
                <li key={lIdx}>{renderInlineCode(line.replace(/^\d+\.\s+/, ""))}</li>
              ))}
            </ol>
          );
        }
        return (
          <p key={bIdx} className="leading-relaxed">
            {renderInlineCode(lines.join(" "))}
          </p>
        );
      })}
    </div>
  );
}
