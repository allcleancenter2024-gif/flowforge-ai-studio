/* Automatic floating "Back to Top" button when page is long and scrolled. */
(function initFlowForgeBackToTop() {
    if (typeof document === 'undefined' || typeof window === 'undefined') return;

    const btn = document.createElement('button');
    btn.type = 'button';
    btn.id = 'flowforgeBackToTop';
    btn.textContent = '↑ 위로 가기';
    btn.setAttribute('aria-label', '페이지 맨 위로 이동');
    btn.style.cssText = [
        'position:fixed',
        'right:1rem',
        'bottom:1.25rem',
        'z-index:9999',
        'padding:0.6rem 0.95rem',
        'border-radius:9999px',
        'border:1px solid #38bdf8',
        'background:#0f172a',
        'color:#f8fafc',
        'font-size:0.85rem',
        'font-weight:700',
        'box-shadow:0 8px 24px rgba(0,0,0,0.4)',
        'cursor:pointer',
        'display:none',
        'transition:opacity 0.2s ease, transform 0.2s ease'
    ].join(';');

    function updateVisibility() {
        const doc = document.documentElement;
        const pageIsLong = (doc && doc.scrollHeight > window.innerHeight * 1.15);
        const scrolledEnough = (window.scrollY || window.pageYOffset || 0) > 200;
        const show = Boolean(pageIsLong && scrolledEnough);
        btn.style.display = show ? 'inline-flex' : 'none';
        btn.setAttribute('aria-hidden', show ? 'false' : 'true');
    }

    btn.addEventListener('click', function () {
        if (typeof window.scrollTo === 'function') {
            try {
                window.scrollTo({ top: 0, behavior: 'smooth' });
            } catch (_) {
                window.scrollTo(0, 0);
            }
        }
    });

    function mount() {
        if (document.body && !document.getElementById('flowforgeBackToTop')) {
            document.body.appendChild(btn);
        }
        updateVisibility();
    }

    window.addEventListener('scroll', updateVisibility, { passive: true });
    window.addEventListener('resize', updateVisibility, { passive: true });
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', mount);
    } else {
        mount();
    }
    window.FlowForgeBackToTop = { updateVisibility, button: btn };
})();
