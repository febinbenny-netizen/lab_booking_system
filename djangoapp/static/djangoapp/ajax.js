/*
 * AJAX layer for the Lab Booking System (Fetch API, JSON).
 *
 * Progressive enhancement: every page still works without this file. The normal
 * <form method="post"> is still there; when this script is loaded it simply sends the
 * same request in the background with fetch() and updates the page without a reload.
 *
 * What it adds
 *   1. Lab booking page (GET)    : changing the date asks /api/slots/ which slots are free.
 *   2. Lab booking page (POST)   : the form is submitted with fetch(); errors / success appear on the page.
 *   3. Equipment page   (POST)   : same as 2 for equipment requests.
 *   4. List pages       (POST)   : Delete removes the table row without reloading.
 *
 * Sessions and cookies are untouched: fetch() sends the same cookies (labsite_sessionid,
 * labsite_csrftoken) as a normal request, and Django's Set-Cookie headers on the JSON response
 * (the "last purpose / department" cookies) are stored by the browser exactly as before.
 *
 * Must be loaded AFTER script.js on the booking pages (script.js does the client-side validation
 * and the confirm() box; if it cancels the submit, this file does nothing).
 */
(function () {
  'use strict';

  /* ---------- Helpers ---------- */
  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) { node.className = className; }
    if (text !== undefined) { node.textContent = text; }   // textContent: server text is never run as HTML
    return node;
  }

  function csrfToken(scope) {
    var field = (scope || document).querySelector('[name=csrfmiddlewaretoken]') ||
                document.querySelector('[name=csrfmiddlewaretoken]');
    return field ? field.value : '';
  }

  /**
   * One place that sends every request.
   * - Adds the CSRF header and X-Requested-With (Django uses it to know this is AJAX).
   * - If the session expired or the ID card is missing, Django answers with a redirect to the login /
   *   upload page. fetch() follows it silently, so we notice (response.redirected) and go there.
   * - Throws an Error for anything that is not JSON, so callers always get an object back.
   * Returns { status, ok, data } - HTTP errors such as 400 are returned, not thrown, because the
   * body then holds the validation messages.
   */
  async function sendRequest(url, options, scope) {
    options = options || {};
    options.credentials = 'same-origin';                       // send the session + CSRF cookies
    options.headers = Object.assign({
      'X-Requested-With': 'XMLHttpRequest',
      'X-CSRFToken': csrfToken(scope),
      'Accept': 'application/json'
    }, options.headers || {});

    var response = await fetch(url, options);

    if (response.redirected) {                                 // login or ID-card page
      window.location.href = response.url;
      throw new Error('Redirecting...');
    }
    var type = response.headers.get('content-type') || '';
    if (type.indexOf('application/json') === -1) {
      throw new Error('Unexpected response from the server (HTTP ' + response.status + ').');
    }
    return { status: response.status, ok: response.ok, data: await response.json() };
  }

  function showSuccess(message, linkUrl, linkText) {
    var main = document.querySelector('main');
    var old = document.getElementById('ajax-success');
    if (old) { old.remove(); }
    var list = el('ul', 'messages');
    list.id = 'ajax-success';
    list.setAttribute('role', 'status');
    var li = el('li', 'success', message + ' ');
    if (linkUrl) {
      var a = el('a', '', linkText);
      a.href = linkUrl;
      li.appendChild(a);
    }
    list.appendChild(li);
    var h1 = main.querySelector('h1');
    main.insertBefore(list, h1 ? h1.nextSibling : main.firstChild);
    list.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }

  function clearBox(id) {
    var old = document.getElementById(id);
    if (old) { old.remove(); }
  }

  function showErrors(form, messages) {
    clearBox('ajax-errors');
    var box = el('div', 'form-errors');
    box.id = 'ajax-errors';
    box.setAttribute('role', 'alert');
    box.appendChild(el('strong', '', 'Please fix the following:'));
    var ul = el('ul');
    messages.forEach(function (m) { ul.appendChild(el('li', '', m)); });
    box.appendChild(ul);
    form.insertBefore(box, form.querySelector('button[type="submit"]'));
    box.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }

  /* =====================================================================
   * 1 + 2 + 3.  Booking pages (lab_book.html, lab_equip_book.html)
   * ===================================================================== */
  var labForm = document.forms['lab-booking'];
  var equipForm = document.forms['equipment-booking'];
  var form = labForm || equipForm;

  if (form) {
    var isLab = !!labForm;
    var submitBtn = form.querySelector('button[type="submit"]');
    var submitLabel = submitBtn ? submitBtn.textContent : '';

    /* ---- 1. Fetch GET: live slot availability (lab page only) ---- */
    var dateInput = form.elements.date;
    var slotRequest = 0;                                       // ignore answers from an older request

    async function refreshSlotsFromServer() {
      if (!isLab || !dateInput.value) { return; }
      var ticket = ++slotRequest;
      try {
        var result = await sendRequest('/api/slots/?date=' + encodeURIComponent(dateInput.value));
        if (ticket !== slotRequest || !result.ok || !result.data.ok) { return; }

        var byslot = {};
        result.data.slots.forEach(function (s) { byslot[s.slot] = s.status; });

        Array.prototype.forEach.call(form.querySelectorAll('input[name="slots"]'), function (box) {
          var label = box.parentElement;
          var old = label.querySelector('.slot-tag-booked');
          if (old) { old.remove(); }
          if (byslot[box.value] === 'booked') {                // taken by someone else (classes are handled by script.js)
            box.checked = false;
            box.disabled = true;
            label.classList.add('is-busy');
            label.appendChild(el('span', 'slot-tag slot-tag-booked', 'Already booked'));
          }
        });
        form.dispatchEvent(new Event('change'));               // let script.js refresh its live summary
      } catch (error) {
        /* availability is a convenience only; the server re-checks everything on submit */
      }
    }

    if (isLab) {
      dateInput.addEventListener('change', refreshSlotsFromServer);
      refreshSlotsFromServer();                                // date may already be filled (restored draft)
    }

    /* ---- 2 + 3. Fetch POST: submit the form in the background ---- */
    form.addEventListener('submit', async function (event) {
      if (event.defaultPrevented) { return; }                  // script.js found errors or the user pressed Cancel
      event.preventDefault();                                  // stop the full-page form submission

      clearBox('ajax-errors');
      clearBox('ajax-success');
      submitBtn.disabled = true;
      submitBtn.textContent = 'Submitting...';

      try {
        var result = await sendRequest(window.location.pathname, {
          method: 'POST',
          body: new FormData(form)                             // same fields as the normal post (incl. csrf token)
        }, form);

        if (result.ok && result.data.ok) {
          showSuccess(result.data.message, result.data.redirect,
                      isLab ? 'View my bookings' : 'View my requests');
          form.reset();
          Array.prototype.forEach.call(form.querySelectorAll('input[name="equipment"]'), function (box) {
            var qty = document.getElementById(box.dataset.qty);   // keep the quantity boxes in step with the ticks
            if (qty) { qty.disabled = !box.checked; if (!box.checked) { qty.value = 1; } }
          });
          Array.prototype.forEach.call(form.querySelectorAll('input[name="slots"]'), function (box) {
            box.disabled = false;
            box.parentElement.classList.remove('is-busy');
            var tags = box.parentElement.querySelectorAll('.slot-tag');
            Array.prototype.forEach.call(tags, function (t) { t.remove(); });
          });
          form.dispatchEvent(new Event('change'));
        } else if (result.data && result.data.errors) {
          showErrors(form, result.data.errors);                // server-side validation messages
        } else {
          showErrors(form, ['The request could not be completed (HTTP ' + result.status + ').']);
        }
      } catch (error) {
        if (error.message !== 'Redirecting...') {
          showErrors(form, ['Could not reach the server: ' + error.message + ' You can try again.']);
        }
      } finally {
        submitBtn.disabled = false;
        submitBtn.textContent = submitLabel;
      }
    });
  }

  /* =====================================================================
   * 4.  List pages: delete a booking / request without reloading
   * ===================================================================== */
  var deleteForms = document.querySelectorAll('form[data-ajax-delete]');
  var status = document.getElementById('ajax-status');

  function say(text, isError) {
    if (!status) { return; }
    status.textContent = text;
    status.className = 'ajax-status' + (isError ? ' is-error' : '');
  }

  Array.prototype.forEach.call(deleteForms, function (delForm) {
    delForm.addEventListener('submit', async function (event) {
      if (event.defaultPrevented) { return; }                  // the inline confirm() said Cancel
      event.preventDefault();

      var row = delForm.closest('tr');
      var button = delForm.querySelector('button');
      button.disabled = true;
      say('Deleting...', false);

      try {
        var result = await sendRequest(delForm.getAttribute('action'), { method: 'POST' }, delForm);
        if (result.ok && result.data.ok) {
          row.classList.add('row-removing');
          setTimeout(function () {
            var body = row.parentElement;
            row.remove();
            if (!body.querySelector('tr[data-row]')) {         // table is now empty
              var empty = el('tr');
              var cell = el('td', '', body.getAttribute('data-empty-text') || 'Nothing left.');
              cell.colSpan = 6;
              empty.appendChild(cell);
              body.appendChild(empty);
            }
          }, 250);
          say(result.data.message, false);
        } else {
          button.disabled = false;
          say((result.data && result.data.message) || 'Could not delete (HTTP ' + result.status + ').', true);
        }
      } catch (error) {
        button.disabled = false;
        if (error.message !== 'Redirecting...') { say('Could not reach the server: ' + error.message, true); }
      }
    });
  });
})();
