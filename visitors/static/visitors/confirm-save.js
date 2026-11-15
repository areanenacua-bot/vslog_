(() => {
    const dialog = document.getElementById('save-confirmation');
    if (!dialog) return;

    const summary = document.getElementById('save-confirmation-summary');
    const confirmButton = document.getElementById('save-confirmation-submit');
    const forms = document.querySelectorAll('form[data-confirm-save]');
    let pendingForm = null;
    let pendingSubmitter = null;

    function addDetail(label, value) {
        const row = document.createElement('div');
        const term = document.createElement('dt');
        const detail = document.createElement('dd');
        term.textContent = label;
        detail.textContent = value;
        row.append(term, detail);
        summary.append(row);
    }

    forms.forEach(form => form.addEventListener('submit', event => {
        event.preventDefault();
        if (form.dataset.submitting === 'true' || !form.reportValidity()) return;

        pendingForm = form;
        pendingSubmitter = event.submitter;
        document.getElementById('save-confirmation-title').textContent = form.dataset.confirmTitle || 'Save changes?';
        document.getElementById('save-confirmation-description').textContent = form.dataset.confirmMessage || 'Review these details before saving.';
        confirmButton.textContent = form.dataset.confirmLabel || 'Confirm save';
        confirmButton.disabled = false;
        summary.replaceChildren();
        if (form.dataset.confirmSubject) addDetail('Account', form.dataset.confirmSubject);

        Array.from(form.elements).forEach(field => {
            if (field.disabled || !field.name || !field.labels || field.type === 'password' || field.dataset.sensitive === 'true' || field.type === 'hidden' || field.type === 'submit' || field.type === 'button') return;
            const label = field.labels[0]?.textContent.replace(/\*/g, '').replace(/\(optional\)/g, '').trim();
            const value = field.tagName === 'SELECT'
                ? Array.from(field.selectedOptions).map(option => option.textContent.trim()).join(', ')
                : field.value.trim();
            if (label && value) addDetail(label, value);
        });
        if (form.querySelector('input[type="password"], input[data-sensitive="true"]')) addDetail('Password', 'New password entered');

        dialog.showModal();
        document.getElementById('save-confirmation-cancel').focus();
    }));

    function clearPending() {
        pendingForm = null;
        pendingSubmitter = null;
    }
    document.getElementById('save-confirmation-cancel').addEventListener('click', () => {
        clearPending();
        dialog.close();
    });
    dialog.addEventListener('cancel', clearPending);
    confirmButton.addEventListener('click', () => {
        const form = pendingForm;
        if (!form || form.dataset.submitting === 'true') return;
        if (!form.reportValidity()) {
            clearPending();
            dialog.close();
            return;
        }
        // Preserve a named submit button if a form adds one in the future.
        if (pendingSubmitter?.name) {
            const field = document.createElement('input');
            field.type = 'hidden';
            field.name = pendingSubmitter.name;
            field.value = pendingSubmitter.value;
            field.dataset.confirmSubmitter = 'true';
            form.append(field);
        }
        form.dataset.submitting = 'true';
        confirmButton.disabled = true;
        HTMLFormElement.prototype.submit.call(form);
    });

    // A restored form must remain usable after navigating back from a save.
    window.addEventListener('pageshow', () => {
        forms.forEach(form => {
            delete form.dataset.submitting;
            form.querySelectorAll('[data-confirm-submitter]').forEach(field => field.remove());
        });
        confirmButton.disabled = false;
        clearPending();
        if (dialog.open) dialog.close();
    });
})();
