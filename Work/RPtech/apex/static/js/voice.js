export function initVoice() {
	const micBtn = document.getElementById("micBtn");
	const userInput = document.getElementById("userInput");
	const queryForm = document.getElementById("queryForm");

	if (!micBtn || !userInput || !queryForm) return;

	let recognition;
	if ("webkitSpeechRecognition" in window || "SpeechRecognition" in window) {
		const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
		recognition = new SpeechRecognition();
		recognition.lang = "en-US";
		recognition.interimResults = false;
		recognition.continuous = false;

		micBtn.addEventListener("click", () => {
			if (micBtn.classList.contains("listening")) {
				recognition.stop();
				micBtn.classList.remove("listening");
			} else {
				recognition.start();
				micBtn.classList.add("listening");
			}
		});

		recognition.onresult = (event) => {
			userInput.value = event.results[0][0].transcript;
			micBtn.classList.remove("listening");
			queryForm.requestSubmit();
		};

		recognition.onerror = recognition.onend = () => micBtn.classList.remove("listening");
	} else {
		micBtn.disabled = true;
		micBtn.title = "Voice recognition not supported in this browser.";
	}
}
