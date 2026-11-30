/*
 * The Studies page filter. Client-side on purpose: the list is already on the
 * page, and an admin typing a study name should not wait for a round trip.
 */
(function () {
    'use strict';

    const rows = Array.from(document.querySelectorAll('[data-study-row]'));
    const search = document.querySelector('[data-study-search-input]');
    const status = document.querySelector('[data-study-status-filter]');
    const count = document.getElementById('studiesFilterCount');
    const noResults = document.getElementById('studiesNoResults');

    if (!rows.length) {
        return;
    }

    function applyFilters() {
        const term = (search ? search.value : '').trim().toLowerCase();
        const wanted = status ? status.value : 'all';
        let visible = 0;

        for (const row of rows) {
            const haystack = [
                row.dataset.studyName || '',
                row.dataset.studyShort || '',
                row.dataset.studyOwners || '',
                row.dataset.studyMode || '',
            ]
                .join(' ')
                .toLowerCase();
            const statuses = (row.dataset.studyStatus || '').split(/\s+/);
            const matchesText = !term || haystack.includes(term);
            const matchesStatus = wanted === 'all' || statuses.includes(wanted);
            const matches = matchesText && matchesStatus;
            row.hidden = !matches;
            if (matches) {
                visible += 1;
            }
        }

        if (count) {
            count.textContent =
                visible === rows.length
                    ? `${rows.length} studies`
                    : `Showing ${visible} of ${rows.length} studies`;
        }
        if (noResults) {
            noResults.hidden = visible !== 0;
        }
    }

    search?.addEventListener('input', applyFilters);
    status?.addEventListener('change', applyFilters);
    applyFilters();
})();
