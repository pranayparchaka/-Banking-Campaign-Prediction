/* Chart.js visualizers for Overview (donut + ROC) and Capacity Analysis. */
(function () {
  const charts = {};

  function destroy(name) {
    if (charts[name]) {
      charts[name].destroy();
      delete charts[name];
    }
  }

  /* Customer Response Distribution donut chart on #overview. */
  function responseChart(responders, total) {
    if (!window.Chart) return;
    destroy('response');
    const no = Math.max(0, total - responders);
    charts.response = new Chart(document.getElementById('responseChart'), {
      type: 'doughnut',
      data: {
        labels: ['Subscribed', 'Not subscribed'],
        datasets: [{
          data: [responders, no],
          backgroundColor: ['#3b82f6', '#596273'],
          borderWidth: 0,
          hoverOffset: 5,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: '76%',
        plugins: {
          legend: { display: false },
          tooltip: {
            callbacks: {
              label: c => `${c.label}: ${Number(c.raw).toLocaleString()}`,
            },
          },
        },
      },
    });
  }

  /* Held-out ROC curve chart on #overview. */
  function rocChart(result) {
    if (!window.Chart) return;
    destroy('roc');
    const ctx = document.getElementById('rocChart');
    if (!ctx) return;
    charts.roc = new Chart(ctx, {
      type: 'line',
      data: {
        datasets: [
          {
            label: `ROC curve (AUC ${Number(result.roc_auc).toFixed(4)})`,
            data: result.fpr.map((value, index) => ({ x: value, y: result.tpr[index] })),
            borderColor: '#6ea8ff',
            backgroundColor: 'rgba(59,130,246,.18)',
            fill: true,
            tension: 0.12,
            pointRadius: 0,
            borderWidth: 3,
          },
          {
            label: 'Random classifier',
            data: result.reference_fpr.map((value, index) => ({ x: value, y: result.reference_tpr[index] })),
            borderColor: '#7d8798',
            borderDash: [6, 6],
            pointRadius: 0,
            borderWidth: 1.5,
            fill: false,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        parsing: false,
        plugins: {
          legend: {
            display: true,
            labels: {
              color: '#cbd5e5',
              boxWidth: 12,
              font: { size: 10 },
            },
          },
          tooltip: {
            callbacks: {
              label: c => `${c.dataset.label}: FPR ${Number(c.parsed.x).toFixed(3)}, TPR ${Number(c.parsed.y).toFixed(3)}`,
            },
          },
        },
        scales: {
          x: {
            type: 'linear',
            min: 0,
            max: 1,
            title: { display: true, text: 'False Positive Rate', color: '#9aa5b5' },
            ticks: { color: '#8e99aa' },
            grid: { color: 'rgba(255,255,255,.07)' },
          },
          y: {
            min: 0,
            max: 1,
            title: { display: true, text: 'True Positive Rate', color: '#9aa5b5' },
            ticks: { color: '#8e99aa' },
            grid: { color: 'rgba(255,255,255,.07)' },
          },
        },
      },
    });
  }

  /* What-if expected responders curve on #capacity. */
  function capacityScenario(result,comparison) {
    if (!window.Chart) return;
    destroy('capacity');
    const ctx = document.getElementById('capacityChart');
    if (!ctx) return;
    const rows = Array.isArray(comparison) && comparison.length
      ? comparison
      : [{ limit: Number(result.capacity_percentage), expected: Number(result.expected_responders_estimate) }];
    charts.capacity = new Chart(ctx, {
      type: 'line',
      data: {
        labels: rows.map(row => `${row.limit}%`),
        datasets: [{
          label: 'Expected responders estimate',
          data: rows.map(row => Number(row.expected || 0)),
          borderColor: '#6ea8ff',
          backgroundColor: 'rgba(59,130,246,.18)',
          fill: true,
          tension: 0.18,
          pointRadius: 4,
          pointBackgroundColor: '#8db9ff',
          borderWidth: 2,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          tooltip: {
            callbacks: {
              label: c => `${Number(c.raw).toFixed(2)} expected responders (estimate)`,
            },
          },
        },
        scales: {
          y: {
            beginAtZero: true,
            title: { display: true, text: 'Expected responders (estimate)', color: '#9aa5b5' },
            ticks: { color: '#8e99aa' },
            grid: { color: 'rgba(255,255,255,.07)' },
          },
          x: {
            title: { display: true, text: 'Contact limit', color: '#9aa5b5' },
            ticks: { color: '#8e99aa' },
            grid: { display: false },
          },
        },
      },
    });
  }

  window.DashboardCharts = { responseChart, rocChart, capacityScenario };
})();
