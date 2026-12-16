/* Trabajos: filtro por categoría. Sin JS se ven todos y los botones quedan ocultos. */
(function () {
  'use strict';
  const filtros = document.querySelector('.tr-filtros');
  const grid = document.getElementById('tr-grid');
  if (!filtros || !grid) return;
  const botones = Array.from(filtros.querySelectorAll('.tr-f'));
  const cards = Array.from(grid.querySelectorAll('.tr-card'));

  botones.forEach((b) => {
    const cat = b.dataset.cat;
    const n = cat === 'todos' ? cards.length : cards.filter((c) => c.dataset.cat === cat).length;
    const num = b.querySelector('span');
    if (num) num.textContent = n;
  });

  function elegir(cat) {
    let visibles = 0;
    cards.forEach((c) => {
      const ver = cat === 'todos' || c.dataset.cat === cat;
      c.hidden = !ver;
      if (ver) c.querySelector('.tr-num').textContent = String(++visibles).padStart(2, '0');
    });
    grid.classList.toggle('solo-pocos', visibles <= 3);
    botones.forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.cat === cat)));
  }

  filtros.addEventListener('click', (e) => {
    const b = e.target.closest('.tr-f');
    if (b) elegir(b.dataset.cat);
  });
  filtros.hidden = false;
})();
