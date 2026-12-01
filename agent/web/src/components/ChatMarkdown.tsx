import { createElement, type ReactElement, type ReactNode } from "react";
import "../../../../client-qwen/project-reply.js";

declare global {
  var kiaraProjectMarkdown: (text: string, references: string[], onReference: ((reference: string) => void) | undefined,
    element: (type: string, props: Record<string, unknown> | null, ...children: ReactNode[]) => ReactElement) => ReactElement;
}

export function ChatMarkdown({ text, references = [], onReference }: {
  text: string;
  references?: string[];
  onReference?: (reference: string) => void;
}) {
  return globalThis.kiaraProjectMarkdown(text, references, onReference, createElement);
}
