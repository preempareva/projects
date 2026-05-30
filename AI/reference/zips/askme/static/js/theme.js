// static/js/theme.js

// ----------------------
// Initialize dark mode toggle
// ----------------------
export function initTheme() {
	const toggle = document.getElementById("darkModeToggle");
	const currentTheme = localStorage.getItem("theme");

	// Apply theme based on saved preference
	if (currentTheme === "dark") {
		document.body.classList.add("dark-mode");
		if (toggle) toggle.checked = true;
	}

	// Toggle handler (if toggle exists)
	if (toggle) {
		toggle.addEventListener("change", function () {
			const isDark = this.checked;
			document.body.classList.toggle("dark-mode", isDark);
			localStorage.setItem("theme", isDark ? "dark" : "light");
			applyThemeToUI(); // Apply theme to UI elements immediately
		});
	}

	// Apply theme on page load
	applyThemeToUI();
}

// ----------------------
// Check if dark mode is active
// ----------------------
export function isDarkMode() {
	return document.body.classList.contains("dark-mode") ||
	       document.documentElement.classList.contains("dark-mode") ||
	       localStorage.getItem("theme") === "dark";
}

// ----------------------
// Apply theme to UI elements
// ----------------------
export function applyThemeToUI() { 
    const dark = isDarkMode(); 
    const chatBox = document.querySelector(".center-box"); 
    const input = document.getElementById("userInput"); 
    const submitBtn = document.querySelector('#queryForm button[type="submit"]'); 
    const micBtn = document.getElementById("micBtn"); 

    if (chatBox) { 
        chatBox.style.backgroundColor = dark ? "#2b2b2b" : "#fff"; 
        chatBox.style.border = "none"; 
        chatBox.style.color = dark ? "#f8f9fa" : "#000"; 
    } 
    if (input) { 
        input.style.backgroundColor = dark ? "#2b2b2b" : "#ffffff"; 
        input.style.color = dark ? "#f8f9fa" : "#000000"; 
        input.style.borderColor = dark ? "#555555" : "#cccccc"; 
        input.style.caretColor = dark ? "#ffffff" : "#000000"; 
    } 
    if (submitBtn) { 
        submitBtn.style.background = "none"; 
        submitBtn.style.color = dark ? "#fff" : "#000"; 
        submitBtn.style.border = "none"; 
    } 
    if (micBtn) { 
        micBtn.style.color = dark ? "#fff" : "#000"; 
        micBtn.style.background = "none"; 
        micBtn.style.border = "none"; 
    } 
}

