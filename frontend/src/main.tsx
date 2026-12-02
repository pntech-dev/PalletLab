import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { App } from "./App";
import { Toaster } from "./design/Toast";
import "@fontsource-variable/inter";
import "./design/tokens.css";
import "./styles.css";
import "./design/components.css";

createRoot(document.getElementById("root")!).render(
    <StrictMode>
        <App />
        <Toaster />
    </StrictMode>,
);
