import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { applyTheme, consumeTokenFromHash, getTheme } from "./config";
import "./styles/fonts.css";
import "./styles/tokens.css";
import "./styles/app.css";

applyTheme(getTheme());
consumeTokenFromHash();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
