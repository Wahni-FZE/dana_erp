document.addEventListener('DOMContentLoaded', () => {
  const pageSize = 20;
  const activeTab = document.querySelector('.tab-btn.active');
  let searchTimer;

  for (const tab of document.querySelectorAll('.tab-btn')) {
    const panel = document.querySelector(tab.dataset.tabTarget);
    const search = panel.querySelector('.stock-list-search');
    const notice = panel.querySelector('.stock-list-notice');
    const table = panel.querySelector('table');
    const rows = table.querySelector('tbody');
    const paging = panel.querySelector('.stock-list-paging');
    const previous = panel.querySelector('.stock-list-previous');
    const next = panel.querySelector('.stock-list-next');
    const entryType = panel.dataset.stockEntryType;
    const statuses = [table.dataset.draft, table.dataset.submitted, table.dataset.cancelled];
    let offset = 0;
    let revision = 0;

    function showLoading() {
      rows.replaceChildren();
      table.hidden = true;
      previous.disabled = true;
      next.disabled = true;
      notice.textContent = notice.dataset.loading;
    }

    async function loadPage(start = 0) {
      const request = ++revision;
      showLoading();
      const filters = entryType ? { stock_entry_type: entryType } : {};
      const term = search.value.trim();
      if (term) filters.name = ['like', `%${term}%`];

      const query = new URLSearchParams({
        doctype: entryType ? 'Stock Entry' : 'Batch',
        fields: JSON.stringify(entryType ? ['name', 'posting_date', 'docstatus'] : ['name', 'item']),
        filters: JSON.stringify(filters),
        order_by: entryType ? 'posting_date desc, name desc' : 'modified desc, name desc',
        limit_start: start,
        limit_page_length: pageSize + 1,
      });

      try {
        const response = await fetch(`/api/method/frappe.client.get_list?${query}`, {
          credentials: 'same-origin',
          cache: 'no-store',
        });
        if (!response.ok) throw new Error('List request failed');

        const { message: records } = await response.json();
        if (request !== revision) return;
        if (!Array.isArray(records)) throw new Error('Invalid list response');

        for (const record of records.slice(0, pageSize)) {
          const row = document.createElement('tr');
          row.className = 'border-b';
          const values = entryType
            ? [record.name, record.posting_date, statuses[record.docstatus]]
            : [record.name, record.item];

          for (const value of values) {
            const cell = document.createElement('td');
            cell.className = 'px-3 py-2';
            cell.textContent = value ?? '';
            row.append(cell);
          }
          rows.append(row);
        }

        offset = start;
        table.hidden = records.length === 0;
        notice.textContent = table.hidden ? notice.dataset.empty : '';
        previous.disabled = offset === 0;
        next.disabled = records.length <= pageSize;
        paging.hidden = previous.disabled && next.disabled;
      } catch {
        if (request !== revision) return;
        notice.textContent = notice.dataset.error;
        paging.hidden = true;
      }
    }

    tab.addEventListener('click', () => {
      clearTimeout(searchTimer);
      loadPage();
    });
    search.addEventListener('input', () => {
      revision++;
      showLoading();
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => loadPage(), 250);
    });
    previous.addEventListener('click', () => loadPage(offset - pageSize));
    next.addEventListener('click', () => loadPage(offset + pageSize));
    if (tab === activeTab) loadPage();
  }
});
