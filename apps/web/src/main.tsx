import "@fontsource-variable/fraunces";
import "@fontsource-variable/inter";
import "@fontsource-variable/jetbrains-mono";
import "./design-system/tokens.css";

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { App } from "./app/App";
import { restoreSession } from "./features/account/session";

const container = document.getElementById("root");
if (!container) throw new Error("The #root element is missing from index.html");

void restoreSession();

createRoot(container).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
