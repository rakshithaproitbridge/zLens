import { useState } from "react";

import { Button } from "./ui";

/** Shows the tracking snippet with a copy button. */
export function Snippet({ code }: { code: string }) {
  const [copied, setCopied] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false); // clipboard blocked: the text is still selectable
    }
  }

  return (
    <div className="space-y-2">
      <pre className="overflow-x-auto rounded-lg border border-line bg-surface-2 p-3 text-xs leading-relaxed text-ink">
        <code>{code}</code>
      </pre>
      <div className="flex items-center gap-3">
        <Button variant="secondary" onClick={copy} type="button">
          {copied ? "Copied ✓" : "Copy snippet"}
        </Button>
        <span className="text-xs text-ink-2">
          Paste it inside the <code>&lt;head&gt;</code> of every page you want to track.
        </span>
      </div>
    </div>
  );
}
