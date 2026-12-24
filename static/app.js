// Small helpers. Every form also works without this file.

// Quantity steppers on the shop page.
document.querySelectorAll('.stepper button[data-step]').forEach(function (button) {
    var input = button.parentElement.querySelector('input');
    button.hidden = false;
    button.addEventListener('click', function () {
        var next = (parseInt(input.value, 10) || 0) + Number(button.dataset.step);
        input.value = Math.min(Number(input.max), Math.max(Number(input.min), next));
    });
});

// A typed quantity in the cart is saved as soon as it is changed.
document.querySelectorAll('form[data-autosubmit] input[type=number]').forEach(function (input) {
    input.addEventListener('change', function () { input.form.requestSubmit(); });
});

// No second order from a double click.
document.querySelectorAll('form[data-once]').forEach(function (form) {
    form.addEventListener('submit', function () {
        var button = form.querySelector('button');
        button.disabled = true;
        button.textContent = 'Placing your order…';
    });
});
window.addEventListener('pageshow', function (event) { if (event.persisted) location.reload(); });

document.querySelectorAll('[data-print]').forEach(function (button) {
    button.addEventListener('click', function () { window.print(); });
});

// Say a photo is too big before uploading it.
document.querySelectorAll('input[type=file][data-max]').forEach(function (input) {
    input.addEventListener('change', function () {
        var tooBig = input.files[0] && input.files[0].size > Number(input.dataset.max);
        input.setCustomValidity(tooBig ? 'This photo is over 1 MB. Please choose a smaller one.' : '');
        input.reportValidity();
    });
});

// Messages leave by themselves; problems stay until clicked.
document.querySelectorAll('.toast').forEach(function (toast) {
    toast.addEventListener('click', function () { toast.remove(); });
    if (!toast.classList.contains('error')) setTimeout(function () { toast.remove(); }, 5000);
});

// Admin chart: one series, so no legend.
var chartData = document.getElementById('chart-data');
if (chartData && window.Chart) {
    var data = JSON.parse(chartData.textContent);
    Chart.defaults.font.family = '"Anek Latin", system-ui, sans-serif';
    Chart.defaults.font.size = 14;
    Chart.defaults.color = '#535b54';
    new Chart(document.getElementById('myChart'), {
        type: 'bar',
        data: {
            labels: data.labels,
            datasets: [{ label: 'Products', data: data.sizes, backgroundColor: '#2a7a50', hoverBackgroundColor: '#14432d', borderRadius: 4, maxBarThickness: 26 }]
        },
        options: {
            indexAxis: 'y',
            maintainAspectRatio: false,
            animation: matchMedia('(prefers-reduced-motion: reduce)').matches ? false : { duration: 400 },
            plugins: { legend: { display: false } },
            scales: { x: { beginAtZero: true, ticks: { precision: 0 }, grid: { color: '#e8e6dd' }, border: { display: false } }, y: { grid: { display: false } } }
        }
    });
}
