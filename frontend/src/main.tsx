import { StrictMode, Suspense, lazy } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
import Workspace from "./pages/Workspace";

// The Token usage window is a page of its own (?window=usage): it loads only there, so the main window carries none of its code.
const UsageWindow = lazy(() => import("./features/usage/UsageWindow").then((m) => ({ default: m.UsageWindow })));
const usage = new URLSearchParams(window.location.search).get("window") === "usage";

createRoot(document.getElementById("root")!).render(<StrictMode>{usage ? <Suspense fallback={null}><UsageWindow /></Suspense> : <Workspace />}</StrictMode>);
