(() => {
    const buttons = document.querySelectorAll('[data-password-toggle]');
    buttons.forEach(button => {
        button.addEventListener('click', () => {
            const input = document.getElementById(button.getAttribute('aria-controls'));
            if (!input) return;
            const reveal = input.type === 'password';
            input.type = reveal ? 'text' : 'password';
            button.setAttribute('aria-pressed', String(reveal));
            button.setAttribute('aria-label', reveal ? 'Hide password' : 'Show password');
            button.querySelector('i').className = reveal ? 'bi bi-eye-slash' : 'bi bi-eye';
        });
    });
    window.addEventListener('pageshow', () => buttons.forEach(button => {
        const input = document.getElementById(button.getAttribute('aria-controls'));
        if (input) input.type = 'password';
        button.setAttribute('aria-pressed', 'false');
        button.setAttribute('aria-label', 'Show password');
        button.querySelector('i').className = 'bi bi-eye';
    }));
})();
