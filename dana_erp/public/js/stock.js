function clearReceiptBatchData(element) {
  clearChangedBatchData(element);
}

function clearChangedBatchData(element) {
  if (element.dataset.resolvedBatch !== element.value.trim()) clearBatchData(element);
}

function clearBatchData(element) {
  delete element.dataset.resolvedBatch;
  const row = element.closest('tr');
  row.querySelector('.item-code').value = '';
  row.querySelector('.available-qty').value = '';

  const warehouse = row.querySelector('.warehouse') || row.querySelector('.s-warehouse');
  if (warehouse?.tagName === 'SELECT') {
    const input = document.createElement('input');
    input.type = 'text';
    input.readOnly = true;
    input.className = warehouse.className;
    input.classList.remove('bg-white');
    input.classList.add('bg-gray-100');
    input.id = warehouse.id;
    input.name = warehouse.name;
    warehouse.replaceWith(input);
  } else if (warehouse) {
    warehouse.value = '';
  }
}

document.getElementById('issueModal')?.addEventListener('input', event => {
  if (event.target.matches('.batch-no')) clearChangedBatchData(event.target);
});

function showBatchLookupError(element, feedback, message) {
  clearBatchData(element);
  if (feedback) {
    feedback.textContent = message;
    feedback.classList.remove('hidden');
  }
}

async function fetchBatchData(element, includeReceiptDestinations = false) {
  if (element.disabled) return;

  const batchNo = element.value.trim();
  const row = element.closest('tr');
  const form = row.closest('form');
  const modalError = form.querySelector('#receiptModalError, #issue-message');
  if (modalError) {
    modalError.textContent = '';
    modalError.classList.add('hidden');
  }

  clearChangedBatchData(element);
  if (!batchNo) return;

  element.disabled = true;
  try {
    const receiptQuery = includeReceiptDestinations ? '&include_receipt_destinations=1' : '';
    const res = await fetch(`/api/method/dana_erp.stock.get_batch_details?batch_no=${encodeURIComponent(batchNo)}${receiptQuery}`, { credentials: 'include' });
    if (res.ok === false) throw new Error(`Batch lookup returned HTTP ${res.status}`);
    const raw = await res.json();
    if (element.value.trim() !== batchNo) return;

    const outer = raw?.message;
    if (outer?.status === 'error') {
      showBatchLookupError(element, modalError, outer.message || 'Batch not found');
      return;
    }

    const msg = outer?.message;
    if (outer?.status !== 'success' ||
        typeof msg?.item_code !== 'string' || !msg.item_code.trim() ||
        !Number.isFinite(msg.batch_qty) ||
        !Array.isArray(msg.warehouses) || msg.warehouses.some(w =>
          typeof w?.warehouse !== 'string' || !w.warehouse.trim() || !Number.isFinite(w.available_qty)
        ) ||
        (msg.batch_warehouse !== undefined && typeof msg.batch_warehouse !== 'string') ||
        (includeReceiptDestinations && msg.receipt_destinations !== undefined &&
          (!Array.isArray(msg.receipt_destinations) ||
            msg.receipt_destinations.some(warehouse => typeof warehouse !== 'string' || !warehouse.trim())))) {
      showBatchLookupError(element, modalError, 'Invalid response from server');
      return;
    }

    element.dataset.resolvedBatch = batchNo;
    row.querySelector('.item-code').value = msg.item_code;
    const warehouseInput = row.querySelector('.warehouse') || row.querySelector('.s-warehouse');
    const warehouses = msg.warehouses;
    
    if (warehouseInput) {
      if (warehouses.length > 1) {
        const select = document.createElement('select');
        select.className = warehouseInput.className + ' border p-2 rounded w-full bg-white';
        select.innerHTML = warehouses.map(w => `<option value="${w.warehouse}" data-qty="${w.available_qty}">${w.warehouse} — ${w.available_qty}</option>`).join('');
        select.id = warehouseInput.id || '';
        select.name = warehouseInput.name || '';
        warehouseInput.replaceWith(select);
        
        select.addEventListener('change', () => {
          const qty = select.selectedOptions[0]?.dataset?.qty || '';
          row.querySelector('.available-qty').value = qty;
        });
        
        select.dispatchEvent(new Event('change'));
      } else if (warehouses.length === 1) {
        const w = warehouses[0];
        if (warehouseInput.tagName === 'SELECT') {
          warehouseInput.innerHTML = `<option value="${w.warehouse}">${w.warehouse}</option>`;
        } else {
          warehouseInput.value = w.warehouse || '';
        }
        row.querySelector('.available-qty').value = (w.available_qty != null) ? w.available_qty : (msg.batch_qty || '');
      } else if (includeReceiptDestinations && msg.receipt_destinations?.length) {
        const select = document.createElement('select');
        select.className = warehouseInput.className;
        select.classList.remove('bg-gray-100');
        select.classList.add('bg-white');
        select.id = warehouseInput.id;
        select.name = warehouseInput.name;
        select.add(new Option(form.dataset.warehousePlaceholder, ''));
        for (const warehouse of msg.receipt_destinations) {
          select.add(new Option(warehouse, warehouse));
        }
        const wasDestinationSelect = warehouseInput.options?.[0]?.value === '';
        if (wasDestinationSelect && msg.receipt_destinations.includes(warehouseInput.value)) {
          select.value = warehouseInput.value;
        }
        warehouseInput.replaceWith(select);
        row.querySelector('.available-qty').value = msg.batch_qty;
        select.focus();
        return;
      } else {
        if (warehouseInput.tagName === 'SELECT') {
          const input = document.createElement('input');
          input.type = 'text';
          input.readOnly = includeReceiptDestinations;
          input.className = warehouseInput.className;
          input.id = warehouseInput.id || '';
          input.name = warehouseInput.name || '';
          warehouseInput.replaceWith(input);
          input.value = msg.batch_warehouse || '';
        } else {
          warehouseInput.value = msg.batch_warehouse || '';
        }
        row.querySelector('.available-qty').value = msg.batch_qty != null ? msg.batch_qty : '';
      }
    } else {
      console.error('Warehouse input not found - check class names');
    }
    
    row.querySelector('.qty').focus();
  } catch (err) {
    if (element.value.trim() === batchNo) {
      showBatchLookupError(element, modalError, 'Error fetching batch details');
    }
    console.error(err);
  } finally {
    element.disabled = false;
  }
}





































document.addEventListener('DOMContentLoaded', function () {
  const modal = document.getElementById('editBatchModal');
  const form = document.getElementById('edit-batch-form');
  const batchNoInput = document.getElementById('eb-batch-no');
  const itemCodeInput = document.getElementById('eb-item-code');
  const qtyInput = document.getElementById('eb-qty');
  const warehouseInput = document.getElementById('eb-warehouse');
  const machineInput = document.getElementById('eb-machine');
  const operatorInput = document.getElementById('eb-operator');
  const bookInput = document.getElementById('eb-book-salesperson');
  const physicalLocationInputLabel = document.getElementById('eb-physical-location-label');
  const physicalLocationInput = document.getElementById('eb-physical-location');
  const commentsInput = document.getElementById('eb-comments');

  const saveBtn = document.getElementById('edit-batch-save');
  const saveText = document.getElementById('edit-batch-save-text');
  const saveSpinner = document.getElementById('edit-batch-save-spinner');
  const cancelBtn = document.getElementById('edit-batch-cancel');
  const messageEl = document.getElementById('edit-batch-message');
  let loadedBatch = '';
  let lookupController;
  let saving = false;

  function updateSaveButton() {
    saveBtn.disabled = saving || !loadedBatch;
  }
  function clearBatchFields() {
    loadedBatch = '';
    updateSaveButton();
    itemCodeInput.value = '';
    qtyInput.value = '';
    warehouseInput.value = '';
    machineInput.value = '';
    operatorInput.value = '';
    bookInput.value = '';
    physicalLocationInput.value = '';
    physicalLocationInputLabel.value = '';
    commentsInput.value = '';
  }
  function clearForm() {
    lookupController?.abort();
    batchNoInput.disabled = false;
    batchNoInput.value = '';
    clearBatchFields();
    clearMessage();
  }
  function showButtonLoading() {
    saving = true;
    if (saveSpinner) saveSpinner.classList.remove('hidden');
    if (saveText) saveText.textContent = 'Saving...';
    updateSaveButton();
  }
  function hideButtonLoading() {
    saving = false;
    if (saveSpinner) saveSpinner.classList.add('hidden');
    if (saveText) saveText.textContent = 'Update Batch';
    updateSaveButton();
  }
  function showMessage(text, type) {
    if (!messageEl) return;
    messageEl.textContent = text || '';
    messageEl.classList.remove('hidden', 'text-red-600', 'text-green-600', 'text-gray-700');
    if (type === 'success') messageEl.classList.add('text-green-600');
    else if (type === 'error') messageEl.classList.add('text-red-600');
    else messageEl.classList.add('text-gray-700');
  }
  function clearMessage() {
    if (!messageEl) return;
    messageEl.textContent = '';
    messageEl.classList.add('hidden');
    messageEl.classList.remove('text-red-600', 'text-green-600', 'text-gray-700');
  }
  function showLookupError(message) {
    clearBatchFields();
    showMessage(message, 'error');
  }

  batchNoInput.addEventListener('input', function () {
    if (batchNoInput.value.trim() !== loadedBatch) clearBatchFields();
  });
  batchNoInput.addEventListener('blur', async function (ev) {
    if (batchNoInput.disabled) return;

    const batch = batchNoInput.value.trim();
    // This blur precedes the submit click. Keep the loaded batch ready to save.
    if (batch && batch === loadedBatch && ev.relatedTarget === saveBtn) return;

    clearMessage();
    if (batch !== loadedBatch) clearBatchFields();
    if (!batch) return;

    loadedBatch = '';
    updateSaveButton();
    batchNoInput.disabled = true;
    lookupController = new AbortController();
    const { signal } = lookupController;
    try {
      const res = await fetch(`/api/method/dana_erp.stock.get_batch_details?batch_no=${encodeURIComponent(batch)}`, {
        credentials: 'include',
        signal,
      });
      if (!res.ok) throw new Error(`Batch lookup returned HTTP ${res.status}`);
      const raw = await res.json();
      if (signal.aborted || batchNoInput.value.trim() !== batch) return;

      const outer = raw?.message;
      if (outer?.status === 'error') {
        showLookupError(outer.message || 'Batch not found');
        return;
      }
      const msg = outer?.message;
      const warehousesFromBatch = msg?.warehouses ?? [];
      if (outer?.status !== 'success' ||
          typeof msg?.item_code !== 'string' || !msg.item_code.trim() ||
          (msg.batch_qty != null && !Number.isFinite(msg.batch_qty)) ||
          [msg.batch_warehouse, msg.machine_name, msg.operator_name, msg.book_for_salesperson,
            msg.custom_physical_locations, msg.custom_comments].some(value => value != null && typeof value !== 'string') ||
          !Array.isArray(warehousesFromBatch) || warehousesFromBatch.some(row => {
            const warehouse = row?.warehouse || row?.name;
            return typeof warehouse !== 'string' || !warehouse.trim() ||
              (row.available_qty != null && !Number.isFinite(row.available_qty));
          })) {
        showLookupError('Invalid response from server');
        return;
      }
      itemCodeInput.value = msg.item_code;
      if (warehousesFromBatch.length > 0) {
        warehouseInput.value = warehousesFromBatch[0].warehouse || warehousesFromBatch[0].name || '';
        qtyInput.value = warehousesFromBatch[0].available_qty != null ? warehousesFromBatch[0].available_qty : (msg.batch_qty != null ? msg.batch_qty : '');
      } else {
        warehouseInput.value = msg.batch_warehouse || '';
        qtyInput.value = msg.batch_qty != null ? msg.batch_qty : '';
      }
      machineInput.value = msg.machine_name || '';
      operatorInput.value = msg.operator_name || '';
      bookInput.value = msg.book_for_salesperson || '';
      physicalLocationInputLabel.value = msg.custom_physical_locations || '';
      commentsInput.value = msg.custom_comments || '';
      loadedBatch = batch;
    } catch (err) {
      if (!signal.aborted && batchNoInput.value.trim() === batch) {
        console.error(err);
        showLookupError('Error fetching batch details');
      }
    } finally {
      if (!signal.aborted) {
        lookupController = undefined;
        batchNoInput.disabled = false;
        updateSaveButton();
      }
    }
  });

  form.addEventListener('submit', async function (ev) {
    ev.preventDefault();
    const batch = batchNoInput.value.trim();
    if (!batch || batch !== loadedBatch || saving) return;

    clearMessage();
    showButtonLoading();
    const payload = {
      batch_no: batch,
      machine: (machineInput.value || '').trim(),
      operator: (operatorInput.value || '').trim(),
      book_for_salesperson: (bookInput.value || '').trim(),
      custom_physical_locations: (physicalLocationInput.value || '').trim(),
      custom_comments: (commentsInput.value || '').trim()
    };
    const formData = new FormData();
    formData.append('data', JSON.stringify(payload));
    try {
      const res = await fetch('/api/method/dana_erp.stock.update_batch_book_for_salesperson', {
        method: 'POST',
        credentials: 'include',
        headers: { 'X-Frappe-CSRF-Token': frappe.csrf_token },
        body: formData
      });
      const data = await res.json();
      if (batchNoInput.value.trim() !== batch) return;
      if (data && ((data.message && data.message.status === 'success') || data.status === 'success' || (data.message && data.message.updated))) {
        showMessage('Batch updated', 'success');
      } else {
        const err = (data && data.message && (data.message.message || data.message)) || JSON.stringify(data);
        showMessage('Error updating batch: ' + err, 'error');
      }
    } catch (err) {
      console.error(err);
      if (batchNoInput.value.trim() === batch) {
        showMessage('Error updating batch. Check console.', 'error');
      }
    } finally {
      hideButtonLoading();
    }
  });

  cancelBtn.addEventListener('click', clearForm);

  (function init() {
    clearForm();
    hideButtonLoading();
  })();

  window.openEditBatchModal = function (batchNo) {
    clearForm();
    if (batchNo) batchNoInput.value = batchNo;
    showModal(modal);
    if (batchNo) batchNoInput.dispatchEvent(new Event('blur'));
  };
});


