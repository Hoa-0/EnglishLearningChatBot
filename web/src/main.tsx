import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./theme/fonts.css";
import "./theme/tokens.css";
import "./theme/app.css";
import App from "./App";
import { ProfileProvider } from "./state/profile";
import { TechModeProvider } from "./state/techMode";
import { AppDataProvider } from "./state/app";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ProfileProvider>
      <TechModeProvider>
        <AppDataProvider>
          <App />
        </AppDataProvider>
      </TechModeProvider>
    </ProfileProvider>
  </StrictMode>,
);
