export function renderChart(result, input, chartCanvas) {
	const isDark = document.body.classList.contains("dark-mode");

	const chartType = /pie/i.test(input)
		? "pie"
		: /line/i.test(input)
		? "line"
		: "bar";

	const keys = Object.keys(result[0]);
	const xKey = keys.find(k => isNaN(result[0][k]) || typeof result[0][k] === "string");
	const yKey = keys.find(k => !isNaN(result[0][k]));

	if (!xKey || !yKey) return;

	const labels = result.map(r => r[xKey]);
	const values = result.map(r => Number(r[yKey]));

	if (window.chartInstance) window.chartInstance.destroy();
	window.chartInstance = new Chart(chartCanvas, {
		type: chartType,
		data: {
			labels: labels,
			datasets: [{
				label: yKey,
				data: values,
				backgroundColor: chartType === "pie" ? ["#007bff", "#28a745", "#ffc107", "#dc3545"] : "rgba(0, 123, 255, 0.7)",
				borderColor: chartType === "pie" ? "#fff" : "rgba(0, 123, 255, 1)",
				borderWidth: 1
			}]
		},
		options: {
			responsive: true,
			maintainAspectRatio: false,
			plugins: {
				legend: { labels: { color: isDark ? "#fff" : "#000" }},
				title: {
					display: true,
					text: `Graph of ${yKey} vs ${xKey}`,
					color: isDark ? "#fff" : "#000"
				}
			},
			scales: chartType === "pie" ? {} : {
				x: {
					ticks: { color: isDark ? "#fff" : "#000" },
					grid: { color: isDark ? "rgba(255,255,255,0.1)" : "rgba(0,0,0,0.1)" }
				},
				y: {
					ticks: { color: isDark ? "#fff" : "#000" },
					grid: { color: isDark ? "rgba(255,255,255,0.1)" : "rgba(0,0,0,0.1)" }
				}
			}
		}
	});
	chartCanvas.style.display = "block";
}

export function clearConfiguredChart(chartCanvas) {
	if (!chartCanvas) return;
	if (chartCanvas._chartInstance) {
		chartCanvas._chartInstance.destroy();
		chartCanvas._chartInstance = null;
	}
	chartCanvas.style.display = "none";
}

export function renderConfiguredChart(chartCanvas, chartConfig) {
	if (!chartCanvas || !chartConfig) return;
	clearConfiguredChart(chartCanvas);
	chartCanvas._chartInstance = new Chart(chartCanvas, chartConfig);
	chartCanvas.style.display = "block";
}
