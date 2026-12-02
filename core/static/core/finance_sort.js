document.querySelectorAll('form[data-auto-sort] select[name="sort"]').forEach((select) => {
  select.addEventListener('change', () => select.form.requestSubmit());
});
