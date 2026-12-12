import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { App } from "./AppEntry";
import { AsyncActivityIndicator } from "./components/AsyncActivityIndicator";
import { PublicationWait } from "./components/PublicationWait";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ErrorBoundary><App /><AsyncActivityIndicator /><PublicationWait /></ErrorBoundary>
  </StrictMode>,
);
