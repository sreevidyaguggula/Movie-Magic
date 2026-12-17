/* Movie Magic - Client-Side Interactivity */

document.addEventListener("DOMContentLoaded", () => {
  initSeatSelection();
  initPaymentSimulationForm();
  initSnackCart();
});

let currentSeatTotal = 0;
let currentSnackTotal = 0;

function getCsrfToken() {
  const meta = document.querySelector('meta[name="csrf-token"]');
  return meta ? meta.getAttribute("content") : "";
}

function updateCombinedTotals() {
  const ticketChargesDisplay = document.getElementById("ticketChargesDisplay");
  const snackChargesDisplay = document.getElementById("snackChargesDisplay");
  const totalAmountDisplay = document.getElementById("totalAmountDisplay");
  const modalTicketDisplay = document.getElementById("modalTicketDisplay");
  const modalSnackDisplay = document.getElementById("modalSnackDisplay");
  const modalTotalDisplay = document.getElementById("modalTotalDisplay");

  const finalTotal = currentSeatTotal + currentSnackTotal;

  if (ticketChargesDisplay) ticketChargesDisplay.textContent = `₹${currentSeatTotal}`;
  if (snackChargesDisplay) snackChargesDisplay.textContent = `₹${currentSnackTotal}`;
  if (totalAmountDisplay) totalAmountDisplay.textContent = `₹${finalTotal}`;
  if (modalTicketDisplay) modalTicketDisplay.textContent = `₹${currentSeatTotal}`;
  if (modalSnackDisplay) modalSnackDisplay.textContent = `₹${currentSnackTotal}`;
  if (modalTotalDisplay) modalTotalDisplay.textContent = `₹${finalTotal}`;
}

function initSeatSelection() {
  const seatContainer = document.getElementById("seatMapContainer");
  if (!seatContainer) return;

  const ticketPrice = parseInt(seatContainer.dataset.ticketPrice || "200", 10);
  const maxSeats = parseInt(seatContainer.dataset.maxSeats || "10", 10);
  const selectedSeatsInput = document.getElementById("selectedSeatsInput");
  const selectedSeatsDisplay = document.getElementById("selectedSeatsDisplay");
  const seatCountDisplay = document.getElementById("seatCountDisplay");
  const modalSeatsDisplay = document.getElementById("modalSeatsDisplay");
  const openPaymentBtn = document.getElementById("openPaymentModalBtn");
  const seatLimitAlert = document.getElementById("seatLimitAlert");

  const selected = new Set();

  function refreshSummary() {
    const sorted = Array.from(selected).sort((a, b) => {
      const ra = a.replace(/[0-9]/g, "");
      const rb = b.replace(/[0-9]/g, "");
      if (ra !== rb) return ra.localeCompare(rb);
      return parseInt(a.replace(/\D/g, ""), 10) - parseInt(b.replace(/\D/g, ""), 10);
    });

    currentSeatTotal = sorted.length * ticketPrice;
    const seatsLabel = sorted.length > 0 ? sorted.join(", ") : "None";

    if (selectedSeatsInput) selectedSeatsInput.value = sorted.join(",");
    if (selectedSeatsDisplay) selectedSeatsDisplay.textContent = seatsLabel;
    if (seatCountDisplay) seatCountDisplay.textContent = String(sorted.length);
    if (modalSeatsDisplay) modalSeatsDisplay.textContent = seatsLabel;
    if (openPaymentBtn) openPaymentBtn.disabled = sorted.length === 0;

    updateCombinedTotals();
  }

  seatContainer.querySelectorAll(".seat-btn[data-seat-status='AVAILABLE']").forEach((btn) => {
    btn.addEventListener("click", () => {
      const seatId = btn.dataset.seatId;
      if (!seatId) return;

      if (selected.has(seatId)) {
        selected.delete(seatId);
        btn.classList.remove("seat-selected");
        btn.classList.add("seat-available");
        btn.setAttribute("aria-pressed", "false");
        if (seatLimitAlert) seatLimitAlert.classList.add("d-none");
      } else {
        if (selected.size >= maxSeats) {
          if (seatLimitAlert) seatLimitAlert.classList.remove("d-none");
          return;
        }
        selected.add(seatId);
        btn.classList.remove("seat-available");
        btn.classList.add("seat-selected");
        btn.setAttribute("aria-pressed", "true");
        if (seatLimitAlert) seatLimitAlert.classList.add("d-none");
      }
      refreshSummary();
    });
  });

  refreshSummary();
}

function initPaymentSimulationForm() {
  const form = document.getElementById("bookingPaymentForm");
  const submitBtn = document.getElementById("confirmSimulatedPayBtn");
  if (!form || !submitBtn) return;

  form.addEventListener("submit", () => {
    submitBtn.disabled = true;
    submitBtn.innerHTML =
      '<span class="spinner-border spinner-border-sm me-2" role="status" aria-hidden="true"></span>Processing Simulated Payment...';
  });
}

function initSnackCart() {
  const initialTotalEl = document.getElementById("snackCartInitialTotal");
  if (initialTotalEl) {
    currentSnackTotal = parseInt(initialTotalEl.value || "0", 10);
    updateCombinedTotals();
  }

  document.addEventListener("click", async (evt) => {
    const addBtn = evt.target.closest("[data-snack-add]");
    const qtyBtn = evt.target.closest("[data-snack-delta]");
    const removeBtn = evt.target.closest("[data-snack-remove]");
    const clearBtn = evt.target.closest("#clearSnackCartBtn");

    if (!addBtn && !qtyBtn && !removeBtn && !clearBtn) return;
    evt.preventDefault();

    let url = "";
    let body = {};

    if (addBtn) {
      url = "/cart/add";
      body = { snack_id: addBtn.dataset.snackAdd, quantity: 1 };
    } else if (qtyBtn) {
      url = "/cart/update";
      body = {
        snack_id: qtyBtn.dataset.snackId,
        delta: parseInt(qtyBtn.dataset.snackDelta || "0", 10),
      };
    } else if (removeBtn) {
      url = "/cart/remove";
      body = { snack_id: removeBtn.dataset.snackRemove };
    } else if (clearBtn) {
      url = "/cart/clear";
    }

    try {
      const resp = await fetch(url, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCsrfToken(),
          "X-Requested-With": "XMLHttpRequest",
        },
        body: JSON.stringify(body),
      });
      const data = await resp.json();
      if (!resp.ok || !data.ok) {
        alert(data.error || "Unable to update snack cart.");
        return;
      }
      renderSnackCartUI(data.cart);
    } catch (err) {
      console.error("Snack cart request failed:", err);
    }
  });
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function renderSnackCartUI(cart) {
  currentSnackTotal = cart.total_amount || 0;

  // Update navbar badge
  const navBadge = document.getElementById("navSnackBadge");
  if (navBadge) {
    navBadge.textContent = String(cart.total_qty || 0);
    navBadge.classList.toggle("d-none", !cart.total_qty);
  }

  // Update hidden JSON input on seat booking page if present
  const snackJsonInput = document.getElementById("snackCartJsonInput");
  if (snackJsonInput) {
    const map = {};
    (cart.items || []).forEach((it) => {
      map[it.snack_id] = it.quantity;
    });
    snackJsonInput.value = JSON.stringify(map);
  }

  // Update inline qty badges on snack cards (both snacks.html and seats.html)
  const qtyById = {};
  (cart.items || []).forEach((it) => {
    qtyById[it.snack_id] = it.quantity;
  });
  document.querySelectorAll("[data-snack-qty-badge]").forEach((el) => {
    const sid = el.dataset.snackQtyBadge;
    const q = qtyById[sid] || 0;
    el.textContent = q > 0 ? `${q} in cart` : "";
    el.classList.toggle("d-none", q === 0);
  });

  // Update Snacks page cart panel if present
  const cartItemsBox = document.getElementById("snackCartItemsContainer");
  const cartEmptyBox = document.getElementById("snackCartEmpty");
  const cartBillEl = document.getElementById("snackCartBillTotal");
  const modalSnackBillEl = document.getElementById("modalSnackOrderTotal");
  const snackCheckoutBtn = document.getElementById("openSnackCheckoutBtn");
  const clearCartBtn = document.getElementById("clearSnackCartBtn");

  if (cartItemsBox) {
    if (!cart.items || cart.items.length === 0) {
      cartItemsBox.innerHTML = "";
      if (cartEmptyBox) cartEmptyBox.classList.remove("d-none");
    } else {
      if (cartEmptyBox) cartEmptyBox.classList.add("d-none");
      cartItemsBox.innerHTML = cart.items
        .map(
          (item) => `
          <div class="d-flex justify-content-between align-items-center gap-2 py-2 border-bottom border-secondary border-opacity-25">
            <div class="flex-grow-1">
              <div class="fw-semibold small text-white">${escapeHtml(item.snack_name)}</div>
              <div class="text-muted-mm" style="font-size: 0.78rem;">₹${item.unit_price} × ${item.quantity} = <strong class="text-info">₹${item.subtotal}</strong></div>
            </div>
            <div class="btn-group btn-group-sm" role="group">
              <button type="button" class="btn btn-outline-secondary" data-snack-id="${escapeHtml(item.snack_id)}" data-snack-delta="-1" aria-label="Decrease quantity">-</button>
              <span class="btn btn-dark disabled text-white px-2">${item.quantity}</span>
              <button type="button" class="btn btn-outline-secondary" data-snack-id="${escapeHtml(item.snack_id)}" data-snack-delta="1" aria-label="Increase quantity">+</button>
            </div>
            <button type="button" class="btn btn-sm btn-outline-danger" data-snack-remove="${escapeHtml(item.snack_id)}" title="Remove item">
              <i class="bi bi-trash"></i>
            </button>
          </div>`
        )
        .join("");
    }
  }

  if (cartBillEl) cartBillEl.textContent = `₹${currentSnackTotal}`;
  if (modalSnackBillEl) modalSnackBillEl.textContent = `₹${currentSnackTotal}`;
  if (snackCheckoutBtn) snackCheckoutBtn.disabled = !cart.items || cart.items.length === 0;
  if (clearCartBtn) clearCartBtn.classList.toggle("d-none", !cart.items || cart.items.length === 0);

  // Update Seat Selection page selected snacks summary list
  const seatSnackList = document.getElementById("seatPageSnackList");
  if (seatSnackList) {
    if (!cart.items || cart.items.length === 0) {
      seatSnackList.innerHTML = '<span class="text-muted-mm">No snacks selected</span>';
    } else {
      seatSnackList.innerHTML = cart.items
        .map(
          (item) =>
            `<div class="d-flex justify-content-between small"><span>${escapeHtml(item.snack_name)} × ${item.quantity}</span><span>₹${item.subtotal}</span></div>`
        )
        .join("");
    }
  }

  updateCombinedTotals();
}
