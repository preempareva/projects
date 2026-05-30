import { initTheme } from "./theme.js";
import { initForm } from "./form.js";
import { initEmail } from "./email.js";
import { initVoice } from "./voice.js";
import { initWorkspaceShell } from "./workspaceShellV2.js";

document.addEventListener("DOMContentLoaded", () => {
	initTheme();
	initForm();
	initEmail();
	initVoice();
	initWorkspaceShell();
});
