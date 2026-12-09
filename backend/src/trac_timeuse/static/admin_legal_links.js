/*
 * The deployment's legal pages (imprint and data protection). Super admins edit
 * them on the admin overview; a save needs no restart because the values live
 * in the database (see server_settings.py).
 */
(function () {
    'use strict';

    const form = document.querySelector('[data-legal-links-form]');
    if (!form) {
        return;
    }

    const saveBtn = form.querySelector('#legalLinksSaveBtn');
    const statusEl = form.querySelector('#legalLinksStatus');
    const fields = Array.from(form.querySelectorAll('[data-legal-link]'));

    function collect() {
        const payload = {};
        for (const field of fields) {
            payload[field.dataset.legalLink] = field.value.trim();
        }
        return payload;
    }

    async function save() {
        saveBtn.disabled = true;
        window.setStatus(statusEl, 'Saving…');
        try {
            const saved = await window.adminFetch('/api/admin/settings/legal-links', {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(collect()),
            });
            // Show the server's normalized values (trimmed, empty means off).
            for (const field of fields) {
                field.value = saved[field.dataset.legalLink] || '';
            }
            window.setStatus(
                statusEl,
                'Saved. Participants see the new links on their next page load.',
                'ok'
            );
        } catch (error) {
            window.setStatus(statusEl, error.message || 'Saving failed.', 'error');
        } finally {
            saveBtn.disabled = false;
        }
    }

    saveBtn.addEventListener('click', save);
    // The form has no native action; keep Enter from reloading the page and
    // discarding the values when JavaScript is in charge.
    form.addEventListener('submit', (event) => event.preventDefault());
})();
