// InvoiceLess: the few conveniences that need a script. Kept out of the pages so the CSP can forbid inline code.
document.addEventListener('click', (event) => {
  const print = event.target.closest('[data-print]');
  if (print) { event.preventDefault(); window.print(); }
});
// Ticking an invoice in "assign by hand" focuses its amount, so a share can be typed right away.
document.addEventListener('change', (event) => {
  const box = event.target;
  if (box.matches('.il-manual input[type=checkbox]') && box.checked) {
    const amount = box.closest('tr').querySelector('.il-share input');
    if (amount) amount.focus();
  }
});
if (window.matchMedia('(prefers-color-scheme: dark)').matches) document.documentElement.classList.add('dark');
