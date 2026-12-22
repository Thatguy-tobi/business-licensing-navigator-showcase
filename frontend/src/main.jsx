import { Component, StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import ArchitecturePage from "./pages/ArchitecturePage.jsx";
import Chat from "./pages/Chat.jsx";
import FilingPage from "./pages/FilingPage.jsx";
import Landing from "./pages/Landing.jsx";
import PathPage from "./pages/PathPage.jsx";
import RemindersPage from "./pages/RemindersPage.jsx";
import UsagePage from "./pages/UsagePage.jsx";
import { AppProvider } from "./state.jsx";
import "./styles.css";

// If a page fails while drawing, show a way back instead of a blank screen (one error would
// otherwise remove the whole app). It resets when the user moves to another page.
class PageError extends Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }

  static getDerivedStateFromError(error) {
    return { error };
  }

  componentDidCatch(error, info) {
    console.error("Page failed to draw:", error, info.componentStack);
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="page" style={{ display: "grid", placeItems: "center", padding: 24 }}>
        <div style={{ maxWidth: 460, textAlign: "center" }}>
          <h1 style={{ fontSize: 28 }}>This page could not be shown</h1>
          <p style={{ color: "var(--ink-2)" }}>Something went wrong while drawing it. Your conversation and checklist are safe.</p>
          <div style={{ display: "flex", gap: 8, justifyContent: "center" }}>
            <button className="btn primary small" onClick={() => location.reload()}>Reload<span className="nest">↻</span></button>
            <a className="btn quiet small" href="/chat">Go to the chat</a>
          </div>
        </div>
      </div>
    );
  }
}

function App() {
  const location = useLocation();
  return (
    <PageError key={location.pathname}>
      <Routes>
      <Route path="/" element={<Landing />} />
      <Route path="/chat" element={<Chat />} />
      <Route path="/path" element={<PathPage />} />
      <Route path="/reminders" element={<RemindersPage />} />
      <Route path="/filing" element={<FilingPage />} />
      <Route path="/admin/usage" element={<UsagePage />} />
      <Route path="/architecture" element={<ArchitecturePage />} />
      <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </PageError>
  );
}

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <BrowserRouter>
      <AppProvider>
        <App />
      </AppProvider>
    </BrowserRouter>
  </StrictMode>,
);
