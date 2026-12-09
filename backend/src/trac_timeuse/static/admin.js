/*
 * Shared helpers for the admin pages (templates/admin_*.html).
 *
 * admin_base.html loads this file before the page's own scripts. The templates
 * carry no inline event handlers or inline styles, so the pages can be served
 * under a strict Content-Security-Policy; the wiring for shared controls lives
 * here as delegated listeners, page-specific wiring in the page's own (nonced)
 * script block. Keep genuinely shared behaviour here only.
 */
(function () {
    'use strict';

    const rootPath = document.documentElement.dataset.rootPath || '';

    /**
     * Switch one tab group to the given panel.
     *
     * The group is the nearest [data-tab-group]; older markup without that
     * attribute still works through the .study-section / .tab-content fallbacks.
     * Panels are matched by id inside the group, so the caller never needs to
     * escape study short names.
     */
    window.switchTab = function switchTab(tabId, button) {
        const group =
            button.closest('[data-tab-group]') ||
            button.closest('.study-section') ||
            button.parentElement.parentElement;
        if (!group) {
            return;
        }

        group.querySelectorAll('.tab').forEach((tab) => tab.classList.remove('active'));
        group.querySelectorAll('.tab-panel').forEach((panel) => panel.classList.remove('active'));
        button.classList.add('active');

        const panel = Array.from(group.querySelectorAll('.tab-panel')).find(
            (candidate) => candidate.id === tabId
        );
        if (panel) {
            panel.classList.add('active');
        }

        // The overview keeps the active study/tab in the URL.
        if (typeof window.updateAdminViewState === 'function') {
            window.updateAdminViewState(group.dataset.studyId || null, tabId);
        }

        document.dispatchEvent(
            new CustomEvent('admin:tab-shown', { detail: { tabId, group, panel } })
        );

        // Optional deep-linking: remember the tab in the URL fragment.
        if (group.hasAttribute('data-tab-persist') && window.history.replaceState) {
            window.history.replaceState(null, '', `#${tabId}`);
        }
    };

    // A tab button declares its panel in data-tab, so markup stays free of
    // inline handlers and one delegated listener serves every page.
    document.addEventListener('click', (event) => {
        const tab = event.target.closest('.tab[data-tab]');
        if (tab) {
            window.switchTab(tab.dataset.tab, tab);
        }
    });

    // Restore a tab selected through the URL fragment of a persisting group.
    document.addEventListener('DOMContentLoaded', () => {
        const hash = window.location.hash.slice(1);
        if (!hash) {
            return;
        }
        document.querySelectorAll('[data-tab-persist]').forEach((group) => {
            const button = group.querySelector(`.tab[data-tab="${CSS.escape(hash)}"]`);
            if (button) {
                window.switchTab(hash, button);
            }
        });
    });

    // Bar widths that depend on data (the UX-signal day bars) are applied here
    // rather than as a style attribute, which a strict CSP forbids.
    document.addEventListener('DOMContentLoaded', () => {
        document.querySelectorAll('[data-fill-pct]').forEach((element) => {
            const pct = Number(element.dataset.fillPct);
            if (Number.isFinite(pct)) {
                element.style.width = `${Math.max(0, Math.min(100, pct))}%`;
            }
        });
    });

    /* ── Collapsible table columns ──────────────────────────────────────────
     *
     * Tables whose width depends on study content (one column per external
     * task, one per day label) cannot be sized when the template is written.
     * A ``.table-container`` carrying ``data-col-menu="<stable key>"`` gets a
     * "Columns" toolbar whose checkboxes hide the columns a user does not
     * need, and the choice is remembered per table.
     *
     * A column is identified by its header text rather than by its index, so
     * inserting a column into the template does not shift a saved selection;
     * a column that disappeared is simply ignored. A ``<th>`` marked
     * ``data-col-fixed`` stays out of the menu - the row identifier and the
     * action cell must remain reachable.
     *
     * This runs at parse time (admin.js is the last script of the body, so the
     * tables are complete), which applies a saved selection before the first
     * paint instead of reflowing the table afterwards.
     */
    const HIDDEN_COLUMNS_KEY = 'trac.adminHiddenColumns.v1';

    function readHiddenColumns() {
        try {
            const parsed = JSON.parse(
                window.localStorage.getItem(HIDDEN_COLUMNS_KEY) || '{}'
            );
            const usable = parsed && typeof parsed === 'object' && !Array.isArray(parsed);
            return usable ? parsed : {};
        } catch (error) {
            return {};
        }
    }

    function writeHiddenColumns(key, tokens) {
        try {
            const all = readHiddenColumns();
            if (tokens.length) {
                all[key] = tokens;
            } else {
                delete all[key];
            }
            window.localStorage.setItem(HIDDEN_COLUMNS_KEY, JSON.stringify(all));
        } catch (error) {
            // Private mode or a full quota: the choice lasts for this page view.
        }
    }

    /** One descriptor per header cell: column index, label and menu token. */
    function columnDescriptors(table) {
        const headerRow = table.tHead && table.tHead.rows[0];
        if (!headerRow) {
            return [];
        }
        const seen = new Map();
        return Array.from(headerRow.cells).map((th, index) => {
            const label = (th.dataset.colLabel || th.textContent || '')
                .replace(/\s+/g, ' ')
                .trim();
            const count = (seen.get(label) || 0) + 1;
            seen.set(label, count);
            return {
                index,
                th,
                label,
                // Two headers may read the same ("Participants" in two blocks);
                // the suffix keeps their saved states apart.
                token: count > 1 ? `${label}#${count}` : label,
                fixed: th.hasAttribute('data-col-fixed'),
            };
        });
    }

    function setHiddenColumns(table, descriptors, hiddenTokens) {
        const hidden = new Set(hiddenTokens);
        const hiddenIndexes = new Set(
            descriptors
                .filter((column) => !column.fixed && hidden.has(column.token))
                .map((column) => column.index)
        );
        for (const row of Array.from(table.rows)) {
            Array.from(row.cells).forEach((cell, index) => {
                cell.classList.toggle('is-col-hidden', hiddenIndexes.has(index));
            });
        }
    }

    function enhanceTableColumns(container) {
        const key = (container.dataset.colMenu || '').trim();
        const table = container.querySelector('table');
        if (!key || !table || !table.tHead) {
            return;
        }

        const descriptors = columnDescriptors(table);
        const configurable = descriptors.filter((column) => !column.fixed && column.label);
        if (configurable.length < 2) {
            // Two columns (a key/value table) have nothing worth hiding.
            return;
        }

        const known = new Set(configurable.map((column) => column.token));
        const saved = readHiddenColumns()[key];
        let hiddenTokens = (Array.isArray(saved) ? saved : []).filter((token) =>
            known.has(token)
        );

        const summaryLabel = document.createElement('span');
        summaryLabel.textContent = 'Columns';

        const summary = document.createElement('summary');
        summary.append(summaryLabel);

        const panel = document.createElement('div');
        panel.className = 'col-menu-panel';

        const hint = document.createElement('p');
        hint.className = 'col-menu-hint';
        hint.textContent =
            'Untick a column to hide it. The choice is remembered in this browser.';

        const list = document.createElement('fieldset');
        list.className = 'col-menu-list';

        const inputs = [];
        for (const column of configurable) {
            const item = document.createElement('label');
            item.className = 'col-menu-item';

            const input = document.createElement('input');
            input.type = 'checkbox';
            input.checked = !hiddenTokens.includes(column.token);
            input.addEventListener('change', () => {
                if (input.checked) {
                    hiddenTokens = hiddenTokens.filter((token) => token !== column.token);
                } else if (!hiddenTokens.includes(column.token)) {
                    hiddenTokens = hiddenTokens.concat(column.token);
                }
                refresh();
            });

            const text = document.createElement('span');
            text.textContent = column.label;

            item.append(input, text);
            list.append(item);
            inputs.push({ input, token: column.token });
        }

        const showAll = document.createElement('button');
        showAll.type = 'button';
        showAll.className = 'btn-secondary btn-sm';
        showAll.textContent = 'Show all columns';
        showAll.addEventListener('click', () => {
            hiddenTokens = [];
            refresh();
        });

        const actions = document.createElement('div');
        actions.className = 'col-menu-actions';
        actions.append(showAll);

        panel.append(hint, list, actions);

        const details = document.createElement('details');
        details.className = 'col-menu';
        details.append(summary, panel);

        function renderSummary() {
            summaryLabel.textContent = hiddenTokens.length
                ? `Columns · ${hiddenTokens.length} hidden`
                : 'Columns';
        }

        function refresh() {
            setHiddenColumns(table, descriptors, hiddenTokens);
            for (const entry of inputs) {
                entry.input.checked = !hiddenTokens.includes(entry.token);
            }
            renderSummary();
            writeHiddenColumns(key, hiddenTokens);
        }

        if (container.parentNode) {
            container.parentNode.insertBefore(details, container);
        }
        setHiddenColumns(table, descriptors, hiddenTokens);
        renderSummary();
    }

    document.querySelectorAll('.table-container[data-col-menu]').forEach(enhanceTableColumns);

    /**
     * fetch() against the API with credentials and uniform error handling.
     *
     * Resolves with the parsed JSON body (or null for an empty body) and throws
     * an Error carrying the API's `detail` text on any non-2xx response.
     */
    window.adminFetch = async function adminFetch(path, options = {}) {
        const response = await fetch(`${window.location.origin}${rootPath}${path}`, {
            credentials: 'same-origin',
            ...options,
        });

        let body = null;
        try {
            body = await response.json();
        } catch (error) {
            body = null;
        }

        if (!response.ok) {
            throw new Error((body && body.detail) || `Request failed (${response.status})`);
        }
        return body;
    };

    /** Write a message into a status element, coloured by kind: info/ok/error. */
    window.setStatus = function setStatus(element, message, kind = 'info') {
        if (!element) {
            return;
        }
        const colours = { info: 'var(--muted)', ok: 'var(--ok)', error: 'var(--danger-strong)' };
        element.textContent = message || '';
        element.style.color = colours[kind] || colours.info;
    };

    /** Copy text to the clipboard, returning false when the browser refuses. */
    window.copyToClipboard = async function copyToClipboard(text) {
        try {
            await navigator.clipboard.writeText(text);
            return true;
        } catch (error) {
            return false;
        }
    };

    /**
     * Pick a readable y-axis: a round step and the ticks from 0 to the top.
     *
     * The naive ``max / ticks`` loop produced duplicate labels for small
     * participant counts (0, 0, 1, 1, 2), which reads like a broken chart.
     */
    function niceAxis(maxValue, targetTicks = 5) {
        if (!Number.isFinite(maxValue) || maxValue <= 0) {
            return { max: 1, ticks: [0, 1] };
        }
        const rough = maxValue / targetTicks;
        const magnitude = Math.pow(10, Math.floor(Math.log10(rough)));
        const normalized = rough / magnitude;
        let step = 10;
        if (normalized <= 1) step = 1;
        else if (normalized <= 2) step = 2;
        else if (normalized <= 5) step = 5;
        step *= magnitude;
        const max = Math.ceil(maxValue / step) * step;
        const ticks = [];
        for (let value = 0; value <= max + step / 1000; value += step) {
            ticks.push(Math.round(value));
        }
        return { max, ticks };
    }

    /** Shared multi-line canvas chart: dates/labels, series, grid and legend. */
    window.drawAdminLineChart = function drawAdminLineChart(canvasId, labels, series, options = {}) {
        const canvas = document.getElementById(canvasId);
        if (!canvas || !Array.isArray(labels) || labels.length < 2) return;

        const drawable = (Array.isArray(series) ? series : []).filter(
            (item) => item && Array.isArray(item.data) && item.data.length === labels.length
        );
        const allValues = [];
        for (const item of drawable) allValues.push(...item.data);

        const cssWidth = canvas.getBoundingClientRect().width || canvas.width;
        const cssHeight = canvas.getBoundingClientRect().height || canvas.height;
        const ctx = canvas.getContext('2d');
        const dpr = window.devicePixelRatio || 1;
        canvas.width = cssWidth * dpr;
        canvas.height = cssHeight * dpr;
        ctx.setTransform(1, 0, 0, 1, 0, 0);
        ctx.scale(dpr, dpr);
        const w = cssWidth;
        const h = cssHeight;
        const pad = { top: 30, right: 24, bottom: 55, left: 55 };
        const plotW = w - pad.left - pad.right;
        const plotH = h - pad.top - pad.bottom;

        const axis = niceAxis(Math.max(...allValues, 1));
        const dayOffsets = labels.map((label) => {
            const parsed = new Date(label);
            return Number.isNaN(parsed.getTime()) ? null : parsed;
        });
        const firstDate = dayOffsets.find((value) => value !== null);
        const lastDate = [...dayOffsets].reverse().find((value) => value !== null);
        const totalDays =
            firstDate && lastDate ? (lastDate - firstDate) / (1000 * 60 * 60 * 24) : 0;

        function xPos(index) {
            if (firstDate && totalDays > 0 && dayOffsets[index]) {
                return (
                    pad.left +
                    ((dayOffsets[index] - firstDate) / (1000 * 60 * 60 * 24)) *
                        (plotW / totalDays)
                );
            }
            return labels.length > 1
                ? pad.left + (index / (labels.length - 1)) * plotW
                : pad.left;
        }
        function yPos(value) {
            return pad.top + plotH - (value / axis.max) * plotH;
        }

        ctx.clearRect(0, 0, w, h);

        ctx.strokeStyle = 'rgba(28,28,28,0.08)';
        ctx.lineWidth = 1;
        for (const tick of axis.ticks) {
            const y = yPos(tick);
            ctx.beginPath();
            ctx.moveTo(pad.left, y);
            ctx.lineTo(w - pad.right, y);
            ctx.stroke();
            ctx.fillStyle = 'var(--muted, #6b7280)';
            ctx.font = '11px sans-serif';
            ctx.textAlign = 'right';
            ctx.fillText(String(tick), pad.left - 8, y + 4);
        }

        ctx.save();
        ctx.translate(14, pad.top + plotH / 2);
        ctx.rotate(-Math.PI / 2);
        ctx.fillStyle = 'var(--muted, #6b7280)';
        ctx.font = '12px sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText(options.yLabel || 'Participants', 0, 0);
        ctx.restore();

        const labelCount = Math.min(8, labels.length);
        const labelStep = Math.max(1, Math.floor(labels.length / labelCount));
        for (let i = 0; i < labels.length; i += labelStep) {
            const raw = String(labels[i]);
            const parts = raw.split('-');
            const text = parts.length === 3 ? `${parts[1]}/${parts[2]}` : raw;
            ctx.fillStyle = 'var(--muted, #6b7280)';
            ctx.font = '10px sans-serif';
            ctx.textAlign = 'center';
            ctx.fillText(text, xPos(i), pad.top + plotH + 16);
        }
        ctx.fillText(options.xLabel || 'Date', pad.left + plotW / 2, h - 5);

        for (const item of drawable) {
            const colour = item.color || '#4f46e5';
            ctx.strokeStyle = colour;
            ctx.lineWidth = item.width || 2;
            ctx.lineJoin = 'round';
            if (item.dash) ctx.setLineDash(item.dash);
            ctx.beginPath();
            for (let i = 0; i < item.data.length; i++) {
                const x = xPos(i);
                const y = yPos(item.data[i]);
                if (i === 0) ctx.moveTo(x, y);
                else ctx.lineTo(x, y);
            }
            ctx.stroke();
            ctx.setLineDash([]);

            if (item.fill) {
                ctx.lineTo(xPos(item.data.length - 1), yPos(0));
                ctx.lineTo(xPos(0), yPos(0));
                ctx.closePath();
                ctx.fillStyle = colour + '18';
                ctx.fill();
            }
        }

        const legendId = options.legendId || canvas.dataset.legendId;
        const legend = legendId ? document.getElementById(legendId) : null;
        if (legend) {
            legend.replaceChildren();
            for (const item of drawable) {
                const entry = document.createElement('span');
                const swatch = document.createElement('span');
                swatch.className = 'legend-swatch';
                swatch.style.backgroundColor = item.color || '#4f46e5';
                entry.append(swatch, document.createTextNode(item.label || ''));
                legend.append(entry);
            }
        }

        if (firstDate && labels.length) {
            const todayStr = new Date().toISOString().slice(0, 10);
            const todayIdx = labels.findIndex((label) => String(label) >= todayStr);
            if (todayIdx >= 0 && todayIdx < labels.length) {
                const x = xPos(todayIdx);
                ctx.strokeStyle = 'rgba(220,38,38,0.5)';
                ctx.setLineDash([4, 3]);
                ctx.lineWidth = 1.5;
                ctx.beginPath();
                ctx.moveTo(x, pad.top);
                ctx.lineTo(x, pad.top + plotH);
                ctx.stroke();
                ctx.setLineDash([]);
                ctx.fillStyle = 'rgba(220,38,38,0.7)';
                ctx.font = '10px sans-serif';
                ctx.textAlign = 'center';
                ctx.fillText('Today', x, pad.top - 8);
            }
        }

        canvas.dataset.drawn = 'true';
    };

    /**
     * Cumulative started / submitted / skipped participants for one study.
     *
     * The data object is the server's ``completion_progress``; the legend is
     * built from the series that actually exist, so a study without external
     * tasks or skips does not explain lines it does not draw.
     */
    window.drawCompletionChart = function drawCompletionChart(canvasId, data) {
        if (!data) return;
        const series = [
            {
                label: 'Started the study',
                data: data.started || [],
                color: '#0ea5e9',
                width: 2.2,
            },
            {
                label: 'Completed time-use diary',
                data: data.submitted || [],
                color: '#4f46e5',
                width: 2.6,
            },
        ];
        if (data.has_external_tasks && Array.isArray(data.all_completed)) {
            series.push({
                label: 'Completed everything (incl. external tasks)',
                data: data.all_completed,
                color: '#059669',
                width: 2.2,
                dash: [6, 3],
            });
        }
        if (data.has_skipped && Array.isArray(data.skipped)) {
            series.push({
                label: 'Skipped diary',
                data: data.skipped,
                color: '#d97706',
                width: 2,
                dash: [4, 3],
            });
        }
        window.drawAdminLineChart(canvasId, data.dates || [], series, {
            yLabel: 'Participants',
            xLabel: 'Date',
        });
    };

    /**
     * Box plot of activity entries per participant for each study day.
     *
     * Whiskers are p10-p90, the box is the IQR, the line is the median and the
     * diamond is the mean. When at most 150 participants contributed to a day
     * the server sends the individual values, and they are drawn as a faint
     * strip behind the box so small studies still show the spread.
     */
    window.drawDistributionChart = function drawDistributionChart(canvasId, days) {
        const canvas = document.getElementById(canvasId);
        if (!canvas || !Array.isArray(days)) return;

        const entries = days.filter((day) => day && Number(day.participants) > 0);
        const cssWidth = canvas.getBoundingClientRect().width || canvas.width;
        const cssHeight = canvas.getBoundingClientRect().height || canvas.height;
        const ctx = canvas.getContext('2d');
        const dpr = window.devicePixelRatio || 1;
        canvas.width = cssWidth * dpr;
        canvas.height = cssHeight * dpr;
        ctx.setTransform(1, 0, 0, 1, 0, 0);
        ctx.scale(dpr, dpr);
        const w = cssWidth;
        const h = cssHeight;
        const pad = { top: 26, right: 20, bottom: 62, left: 55 };
        const plotW = w - pad.left - pad.right;
        const plotH = h - pad.top - pad.bottom;

        ctx.clearRect(0, 0, w, h);
        if (!entries.length) {
            ctx.fillStyle = 'var(--muted, #6b7280)';
            ctx.font = '13px sans-serif';
            ctx.textAlign = 'center';
            ctx.fillText('No activity data yet.', w / 2, h / 2);
            return;
        }

        let maxValue = 1;
        for (const day of entries) {
            maxValue = Math.max(maxValue, Number(day.max) || 0, Number(day.mean) || 0);
        }
        const axis = niceAxis(maxValue);
        const slotW = plotW / entries.length;
        const boxW = Math.min(52, slotW * 0.52);

        function yPos(value) {
            return pad.top + plotH - (Number(value) / axis.max) * plotH;
        }

        ctx.strokeStyle = 'rgba(28,28,28,0.08)';
        ctx.lineWidth = 1;
        for (const tick of axis.ticks) {
            const y = yPos(tick);
            ctx.beginPath();
            ctx.moveTo(pad.left, y);
            ctx.lineTo(w - pad.right, y);
            ctx.stroke();
            ctx.fillStyle = 'var(--muted, #6b7280)';
            ctx.font = '11px sans-serif';
            ctx.textAlign = 'right';
            ctx.fillText(String(tick), pad.left - 8, y + 4);
        }

        ctx.save();
        ctx.translate(14, pad.top + plotH / 2);
        ctx.rotate(-Math.PI / 2);
        ctx.fillStyle = 'var(--muted, #6b7280)';
        ctx.font = '12px sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText('Activity entries per participant', 0, 0);
        ctx.restore();

        entries.forEach((day, index) => {
            const center = pad.left + slotW * (index + 0.5);

            if (Array.isArray(day.values)) {
                ctx.fillStyle = 'rgba(79,70,229,0.22)';
                day.values.forEach((value, valueIndex) => {
                    const pseudo = ((valueIndex * 2654435761) % 1000) / 1000;
                    const x = center + (pseudo - 0.5) * boxW * 0.9;
                    const y = yPos(value);
                    ctx.beginPath();
                    ctx.arc(x, y, 1.8, 0, Math.PI * 2);
                    ctx.fill();
                });
            }

            ctx.strokeStyle = '#4f46e5';
            ctx.lineWidth = 1.4;
            const top = yPos(day.p90);
            const bottom = yPos(day.p10);
            ctx.beginPath();
            ctx.moveTo(center, top);
            ctx.lineTo(center, bottom);
            ctx.stroke();
            ctx.beginPath();
            ctx.moveTo(center - boxW * 0.22, top);
            ctx.lineTo(center + boxW * 0.22, top);
            ctx.moveTo(center - boxW * 0.22, bottom);
            ctx.lineTo(center + boxW * 0.22, bottom);
            ctx.stroke();

            const boxTop = yPos(day.p75);
            const boxBottom = yPos(day.p25);
            ctx.fillStyle = 'rgba(79,70,229,0.12)';
            ctx.fillRect(center - boxW / 2, boxTop, boxW, Math.max(1, boxBottom - boxTop));
            ctx.strokeRect(center - boxW / 2, boxTop, boxW, Math.max(1, boxBottom - boxTop));

            ctx.strokeStyle = '#3730a3';
            ctx.lineWidth = 2;
            ctx.beginPath();
            ctx.moveTo(center - boxW / 2, yPos(day.median));
            ctx.lineTo(center + boxW / 2, yPos(day.median));
            ctx.stroke();

            const meanY = yPos(day.mean);
            ctx.fillStyle = '#dc2626';
            ctx.beginPath();
            ctx.moveTo(center, meanY - 4);
            ctx.lineTo(center + 4, meanY);
            ctx.lineTo(center, meanY + 4);
            ctx.lineTo(center - 4, meanY);
            ctx.closePath();
            ctx.fill();

            const label = String(day.label || day.name || '');
            ctx.fillStyle = 'var(--muted, #6b7280)';
            ctx.font = '10px sans-serif';
            ctx.textAlign = 'center';
            if (entries.length > 8 || label.length > 9) {
                ctx.save();
                ctx.translate(center, pad.top + plotH + 18);
                ctx.rotate(-Math.PI / 7);
                ctx.fillText(label, 0, 0);
                ctx.restore();
            } else {
                ctx.fillText(label, center, pad.top + plotH + 18);
            }
            ctx.fillText(`n=${day.participants}`, center, pad.top + plotH + 34);
        });

        canvas.dataset.drawn = 'true';
    };

    /**
     * Cumulative completions with one line per study plus the total.
     *
     * Separate from `drawCompletionChart` on purpose: the study detail charts
     * keep their filled two-series look, while a multi-study chart needs thin
     * lines, a palette and a legend. The data is already aggregated by the
     * server from one participant query, so this only draws.
     */
    window.drawCompletionSeriesChart = function drawCompletionSeriesChart(
        canvasId,
        dates,
        totalSeries,
        studies
    ) {
        const canvas = document.getElementById(canvasId);
        if (!canvas || !dates || dates.length < 2) return;

        const cssWidth = canvas.getBoundingClientRect().width || canvas.width;
        const cssHeight = canvas.getBoundingClientRect().height || canvas.height;
        const ctx = canvas.getContext('2d');
        const dpr = window.devicePixelRatio || 1;
        canvas.width = cssWidth * dpr;
        canvas.height = cssHeight * dpr;
        ctx.scale(dpr, dpr);
        const w = cssWidth;
        const h = cssHeight;
        const pad = { top: 30, right: 30, bottom: 55, left: 55 };
        const plotW = w - pad.left - pad.right;
        const plotH = h - pad.top - pad.bottom;

        const series = Array.isArray(studies) ? studies : [];
        const values = Array.isArray(totalSeries) ? [...totalSeries] : [];
        for (const study of series) {
            if (Array.isArray(study.cumulative)) values.push(...study.cumulative);
        }
        const maxVal = Math.max(...values, 1);
        const xCount = dates.length;
        const totalDays =
            (new Date(dates[dates.length - 1]) - new Date(dates[0])) /
            (1000 * 60 * 60 * 24);
        const xStep = totalDays > 0 ? plotW / totalDays : plotW;
        const yScale = plotH / Math.max(maxVal, 1);

        function xPos(i) {
            const dayOffset =
                (new Date(dates[i]) - new Date(dates[0])) /
                (1000 * 60 * 60 * 24);
            return pad.left + dayOffset * xStep;
        }
        function yPos(v) {
            return pad.top + plotH - v * yScale;
        }

        ctx.clearRect(0, 0, w, h);

        ctx.strokeStyle = 'rgba(28,28,28,0.08)';
        ctx.lineWidth = 1;
        const yTicks = 5;
        for (let i = 0; i <= yTicks; i++) {
            const v = Math.round((maxVal / yTicks) * i);
            const y = yPos(v);
            ctx.beginPath();
            ctx.moveTo(pad.left, y);
            ctx.lineTo(w - pad.right, y);
            ctx.stroke();
            ctx.fillStyle = 'var(--muted, #6b7280)';
            ctx.font = '11px sans-serif';
            ctx.textAlign = 'right';
            ctx.fillText(String(v), pad.left - 8, y + 4);
        }

        ctx.save();
        ctx.translate(14, pad.top + plotH / 2);
        ctx.rotate(-Math.PI / 2);
        ctx.fillStyle = 'var(--muted, #6b7280)';
        ctx.font = '12px sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText('Participants', 0, 0);
        ctx.restore();

        const xLabelCount = Math.min(8, xCount);
        const xStepLabels = Math.max(1, Math.floor(xCount / xLabelCount));
        for (let i = 0; i < xCount; i += xStepLabels) {
            const x = xPos(i);
            ctx.fillStyle = 'var(--muted, #6b7280)';
            ctx.font = '10px sans-serif';
            ctx.textAlign = 'center';
            const parts = dates[i].split('-');
            ctx.fillText(parts[1] + '/' + parts[2], x, pad.top + plotH + 16);
        }
        ctx.fillText('Date', pad.left + plotW / 2, h - 5);

        const palette = [
            '#0ea5e9',
            '#059669',
            '#d97706',
            '#dc2626',
            '#7c3aed',
            '#db2777',
            '#0891b2',
            '#65a30d',
            '#ea580c',
            '#9333ea',
            '#475569',
            '#b45309',
        ];

        function drawLine(data, colour, width) {
            if (!Array.isArray(data) || data.length < 2) return;
            ctx.strokeStyle = colour;
            ctx.lineWidth = width;
            ctx.lineJoin = 'round';
            ctx.beginPath();
            for (let i = 0; i < data.length; i++) {
                const x = xPos(i);
                const y = yPos(data[i]);
                if (i === 0) ctx.moveTo(x, y);
                else ctx.lineTo(x, y);
            }
            ctx.stroke();
        }

        const legend = document.getElementById('serverCompletionLegend');
        if (legend) legend.replaceChildren();

        // Per-study lines first, total last so it stays on top.
        series.forEach((study, index) => {
            const colour = palette[index % palette.length];
            drawLine(study.cumulative, colour, 1.6);
            if (!legend) return;
            const item = document.createElement('span');
            const swatch = document.createElement('span');
            swatch.className = 'legend-swatch';
            swatch.style.backgroundColor = colour;
            item.append(
                swatch,
                document.createTextNode(
                    `${study.name_short} (${study.total_finished})`
                )
            );
            item.title = study.name || study.name_short;
            legend.append(item);
        });
        drawLine(totalSeries, '#4f46e5', 3);

        if (legend) {
            const item = document.createElement('span');
            const swatch = document.createElement('span');
            swatch.className = 'legend-swatch legend-swatch--primary';
            item.append(
                swatch,
                document.createTextNode(canvas.dataset.totalLabel || 'All studies')
            );
            legend.prepend(item);
        }

        const todayStr = new Date().toISOString().slice(0, 10);
        const todayIdx = dates.findIndex((d) => d >= todayStr);
        if (todayIdx >= 0 && todayIdx < dates.length) {
            const x = xPos(todayIdx);
            ctx.strokeStyle = 'rgba(220,38,38,0.5)';
            ctx.setLineDash([4, 3]);
            ctx.lineWidth = 1.5;
            ctx.beginPath();
            ctx.moveTo(x, pad.top);
            ctx.lineTo(x, pad.top + plotH);
            ctx.stroke();
            ctx.setLineDash([]);
            ctx.fillStyle = 'rgba(220,38,38,0.7)';
            ctx.font = '10px sans-serif';
            ctx.textAlign = 'center';
            ctx.fillText('Today', x, pad.top - 8);
        }

        canvas.dataset.drawn = 'true';
    };

    /**
     * The server-wide message, shown as a dismissible banner on every admin page.
     *
     * Deliberately client-side: one fetch and one DOM node keep this out of the
     * seven template contexts and out of the base template, and a banner is
     * never worth turning a broken request into a page error.
     *
     * "I read it" is a fact about this browser, so the dismissal lives in
     * localStorage, keyed by the message's opaque key. The key changes when the
     * text or the switch changes, which is how an edited maintenance window
     * reaches someone who dismissed the previous one.
     */
    const DISMISSED_MESSAGES_KEY = 'trac.adminDismissedMessages.v1';

    function dismissedMessageKeys() {
        try {
            const raw = window.localStorage.getItem(DISMISSED_MESSAGES_KEY);
            const parsed = raw ? JSON.parse(raw) : [];
            return Array.isArray(parsed) ? parsed.filter((key) => typeof key === 'string') : [];
        } catch (error) {
            return [];
        }
    }

    function rememberDismissedMessage(key) {
        try {
            const keys = dismissedMessageKeys();
            if (!keys.includes(key)) {
                keys.push(key);
            }
            // The list is a dismissal ledger, not a log: keep it short.
            window.localStorage.setItem(
                DISMISSED_MESSAGES_KEY,
                JSON.stringify(keys.slice(-20))
            );
        } catch (error) {
            // Private mode or a full quota: the banner reappears next time.
        }
    }

    async function showAdminMessageBanner() {
        const container = document.querySelector('.container');
        if (!container || typeof window.adminFetch !== 'function') {
            return;
        }

        let payload = null;
        try {
            payload = await window.adminFetch('/api/admin/messages');
        } catch (error) {
            return;
        }

        const message = payload && payload.server;
        if (!message || !message.text || dismissedMessageKeys().includes(message.key)) {
            return;
        }

        const banner = document.createElement('div');
        banner.className = 'admin-message-banner';
        banner.setAttribute('role', 'status');

        const text = document.createElement('p');
        text.className = 'admin-message-banner-text';
        text.textContent = message.text;

        const close = document.createElement('button');
        close.type = 'button';
        close.className = 'admin-message-banner-close';
        close.setAttribute('aria-label', 'Dismiss message');
        close.textContent = '\u00d7';
        close.addEventListener('click', () => {
            rememberDismissedMessage(message.key);
            banner.remove();
        });

        banner.append(text, close);
        container.insertBefore(banner, container.firstChild);
    }

    document.addEventListener('DOMContentLoaded', () => {
        void showAdminMessageBanner();
    });
})();
