import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { App } from "./AppEntry";
import { AsyncActivityIndicator } from "./components/AsyncActivityIndicator";
import { PublicationWait } from "./components/PublicationWait";
import { BrowserWorkspace } from "./components/BrowserWorkspace";
import { useWorkspaceAppearance } from "./hooks/useWorkspaceAppearance";

const detachedBrowser = window.location.pathname === "/app"
  && new URLSearchParams(window.location.search).get("kiara-browser") === "detached";

// Fenêtre secondaire du navigateur : uniquement le Bureau, même apparence et
// mêmes styles globaux, sans monter l’application complète.
function DetachedBrowser() {
  const appearance = useWorkspaceAppearance();
  return <main className="workspace-shell kiara-browser-detached" data-workspace-theme={appearance.theme}
    style={{...appearance.style, minHeight: "100vh", display: "flex", flexDirection: "column"}}>
    <BrowserWorkspace active/>
  </main>;
}

const root = createRoot(document.getElementById("root")!);

if (detachedBrowser) {
  document.documentElement.style.height = "100%";
  document.body.style.height = "100%";
  document.body.classList.add("agent-workspace-body");
  void import("./styles/app.css").then(() => {
    root.render(
      <StrictMode>
        <ErrorBoundary><DetachedBrowser /></ErrorBoundary>
      </StrictMode>,
    );
  });
} else {
  root.render(
    <StrictMode>
      <ErrorBoundary><App /><AsyncActivityIndicator /><PublicationWait /></ErrorBoundary>
    </StrictMode>,
  );
}
