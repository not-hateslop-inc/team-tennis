const rows = [...document.querySelectorAll('[data-review-status]')];
const unreviewedCount = document.querySelector('#unreviewed-count');
const confirmedCount = document.querySelector('#confirmed-count');

for (const row of rows) {
    const form = row.querySelector('[data-update-url]');
    if (!form) continue;

    form.addEventListener('submit', async (event) => {
        event.preventDefault();
        const status = form.elements.review_status;
        const feedback = form.querySelector('.form-feedback');
        const submit = form.querySelector('button[type="submit"]');
        const selected = status.value;
        feedback.textContent = '저장 중…';
        submit.disabled = true;
        status.disabled = true;

        try {
            const response = await fetch(form.dataset.updateUrl, {
                method: 'PATCH',
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': form.elements.csrfmiddlewaretoken.value,
                },
                body: JSON.stringify({review_status: selected}),
            });
            const result = await response.json();
            if (!response.ok) {
                feedback.textContent = result.error.message;
                return;
            }

            row.dataset.reviewStatus = result.data.review_status;
            row.querySelector('[data-status-badge]').textContent = status.selectedOptions[0].textContent;
            unreviewedCount.textContent = rows.filter((item) => item.dataset.reviewStatus === 'unreviewed').length;
            confirmedCount.textContent = rows.filter((item) => item.dataset.reviewStatus === 'confirmed').length;
            feedback.textContent = '저장했습니다.';
        } catch {
            feedback.textContent = '저장 결과를 확인할 수 없습니다. 다시 시도해 주세요.';
        } finally {
            submit.disabled = false;
            status.disabled = false;
        }
    });
}
