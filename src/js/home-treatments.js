(function () {
  function initialiseTreatmentCarousel() {
    var carousel = document.querySelector('[data-treatment-carousel]');
    if (!carousel) return;

    var menu = carousel.querySelector('.treatment-tabs-menu');
    var items = menu ? Array.prototype.slice.call(menu.querySelectorAll('.tab-button')) : [];
    var previous = carousel.querySelector('[data-treatment-prev]');
    var next = carousel.querySelector('[data-treatment-next]');

    if (!menu || items.length < 3 || !previous || !next) return;

    var active = items.findIndex(function (item) {
      return item.classList.contains('w--current');
    });

    if (active < 0) active = 0;

    function wrap(index) {
      return (index + items.length) % items.length;
    }

    function render() {
      var visible = [wrap(active - 1), active, wrap(active + 1)];

      items.forEach(function (item, index) {
        var visiblePosition = visible.indexOf(index);
        var isActive = index === active;

        item.style.display = visiblePosition === -1 ? 'none' : 'flex';
        item.style.order = visiblePosition === -1 ? '' : String(visiblePosition + 1);
        item.setAttribute('aria-hidden', visiblePosition === -1 ? 'true' : 'false');
        item.setAttribute('aria-selected', isActive ? 'true' : 'false');
        item.setAttribute('tabindex', visiblePosition === -1 ? '-1' : '0');
        item.classList.toggle('treatment-carousel-current', isActive);
      });
    }

    function select(index, focusSelected) {
      active = wrap(index);
      render();

      // Keep Webflow's existing tab behaviour: the selected tab still opens
      // the matching details panel and image below the carousel.
      items[active].click();
      render();

      if (focusSelected) items[active].focus();
    }

    items.forEach(function (item, index) {
      item.addEventListener('click', function () {
        active = index;
        render();
      });
    });

    previous.addEventListener('click', function () {
      select(active - 1, true);
    });

    next.addEventListener('click', function () {
      select(active + 1, true);
    });

    render();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initialiseTreatmentCarousel);
  } else {
    initialiseTreatmentCarousel();
  }
})();
