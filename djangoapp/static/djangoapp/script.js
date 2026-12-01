
(function () {
  'use strict';

  var SLOT_MINUTES = 50;     // every slot is 09:00 - 09:50 style
  var MAX_EQUIPMENT = 5;     // same limit as the number field
  var DAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];

  var labForm = document.forms['lab-booking'];
  var equipForm = document.forms['equipment-booking'];
  var form = labForm || equipForm;
  if (!form) { return; }

  var isLab = !!labForm;
  var storeKey = isLab ? 'labBookings' : 'equipmentBookings';
  var bookings = loadBookings();

  /* ---------- Small helpers ---------- */
  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) { node.className = className; }
    if (text !== undefined) { node.textContent = text; }
    return node;
  }

  function loadBookings() {
    try { return JSON.parse(localStorage.getItem(storeKey)) || []; }
    catch (e) { return []; }
  }

  function saveBookings() {
    try { localStorage.setItem(storeKey, JSON.stringify(bookings)); }
    catch (e) { /* storage unavailable: list still works for this visit */ }
  }

  function parseDate(value) {
    return value ? new Date(value + 'T00:00:00') : null;
  }

  function todayStart() {
    var d = new Date();
    d.setHours(0, 0, 0, 0);
    return d;
  }

  function toISO(d) {
    var m = String(d.getMonth() + 1).padStart(2, '0');
    var day = String(d.getDate()).padStart(2, '0');
    return d.getFullYear() + '-' + m + '-' + day;
  }

  function prettyDate(d) {
    return DAYS[d.getDay()] + ', ' + d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
  }

  function plural(n, word) {
    return n + ' ' + word + (n === 1 ? '' : 's');
  }

  function checked(name) {
    return Array.prototype.slice.call(form.querySelectorAll('input[name="' + name + '"]:checked'));
  }

  /* ---------- Read the form (name, details, slots, equipment count) ---------- */
  function readValues() {
    var f = form.elements;
    var v = {
      name: f.name.value.trim(),
      email: f.email.value.trim(),
      role: f.role.value.trim(),
      purpose: f.purpose.options[f.purpose.selectedIndex].text,
      department: f.department.options[f.department.selectedIndex].text,
      date: f.date.value
    };
    if (isLab) {
      v.students = parseInt(f.total_students.value, 10) || 0;
      v.slots = checked('slots').map(function (c) { return c.value; });
      v.slotLabels = checked('slots').map(function (c) { return c.parentElement.textContent.replace(/\s+/g, ' ').replace(/Class in session/, '').trim(); });
    } else {
      v.count = parseInt(f.equipment_count.value, 10) || 0;
      v.items = checked('equipment').map(function (c) { return c.value; });
    }
    return v;
  }

  /* ---------- Timetable: which cells are busy on which weekday ---------- */
  // Reads the table in the page, so editing the table also updates the rules.
  function buildTimetable() {
    var map = {};
    var rows = document.querySelectorAll('table tbody tr');
    Array.prototype.forEach.call(rows, function (row) {
      var start = row.cells[0].textContent.trim().slice(0, 5);
      map[start] = row.cells;
    });
    return map;
  }
  var timetable = buildTimetable();

  function isBusy(slotStart, date) {
    var cells = timetable[slotStart];
    if (!cells || !date) { return false; }       // 13:00+ isn't in the timetable, so it's free
    var cell = cells[date.getDay()];             // column 0 is time, 1 = MON ... 6 = SAT
    return !!cell && cell.classList.contains('busy');
  }

  function classNameAt(slotStart, date) {
    var cell = timetable[slotStart] && timetable[slotStart][date.getDay()];
    return cell ? cell.textContent.trim() : '';
  }

  /* ---------- Date input: no past dates ---------- */
  var dateInput = form.elements.date;
  dateInput.min = toISO(todayStart());

  /* ---------- Dynamic elements: live summary line ---------- */
  var live = el('p', 'live-summary');
  live.setAttribute('aria-live', 'polite');
  live.hidden = true;
  var submitBtn = form.querySelector('button[type="submit"]');
  form.insertBefore(live, form.querySelector('.notice'));

  function updateLive() {
    var v = readValues();
    var text = '';
    if (isLab) {
      if (v.slots.length) {
        var mins = v.slots.length * SLOT_MINUTES;
        text = plural(v.slots.length, 'slot') + ' selected: ' + mins + ' minutes (' + (mins / 60).toFixed(1) + ' hours) of lab time.';
        if (v.students) {
          text += ' About ' + Math.round(mins / v.students * 10) / 10 + ' minutes per student.';
        }
      }
    } else {
      var left = MAX_EQUIPMENT - v.items.length;
      if (v.items.length) {
        text = plural(v.items.length, 'item') + ' selected';
        if (v.count) {
          var diff = v.count - v.items.length;
          text += diff === 0 ? ': matches your count.' :
                  diff > 0 ? ': pick ' + plural(diff, 'more item') + ' to match your count of ' + v.count + '.' :
                  ': ' + plural(-diff, 'item') + ' more than your count.';
        } else {
          text += '. You can borrow ' + plural(left, 'more item') + '.';
        }
      }
    }
    live.textContent = text;
    live.hidden = !text;
  }

  /* ---------- Lab page: flag slots that clash with a class ---------- */
  function refreshSlotAvailability() {
    var date = parseDate(dateInput.value);
    var boxes = form.querySelectorAll('input[name="slots"]');
    Array.prototype.forEach.call(boxes, function (box) {
      var label = box.parentElement;
      var oldTag = label.querySelector('.slot-tag');
      if (oldTag) { oldTag.remove(); }              // remove the old element
      var busy = date && isBusy(box.value, date);
      label.classList.toggle('is-busy', !!busy);
      box.disabled = !!busy;
      if (busy) {
        box.checked = false;
        label.appendChild(el('span', 'slot-tag', classNameAt(box.value, date) + ' class'));   // add a new one
      }
    });
    updateLive();
  }

  /* ---------- Equipment page: stop ticking more than the limit ---------- */
  function limitEquipment(e) {
    var box = e.target;
    if (box.name !== 'equipment') { return; }
    var limit = MAX_EQUIPMENT;
    if (checked('equipment').length > limit) {
      box.checked = false;
      showErrors(['You can borrow at most ' + plural(limit, 'item') + (limit < MAX_EQUIPMENT ? ' (your count field says ' + limit + ')' : '') + '.']);
    } 
    else {
       v.items = checked('equipment').map(function (c) { return c.value; });
       v.count = 0;      // the old count field no longer exists
    }
  }

  /* ---------- Error box: added and removed dynamically ---------- */
  var errorBox = null;
  function clearErrors() {
    if (errorBox) { errorBox.remove(); errorBox = null; }
  }

  function showErrors(messages) {
    clearErrors();
    errorBox = el('div', 'form-errors');
    errorBox.setAttribute('role', 'alert');
    errorBox.appendChild(el('strong', '', 'Please fix the following:'));
    var list = el('ul');
    messages.forEach(function (m) { list.appendChild(el('li', '', m)); });
    errorBox.appendChild(list);
    form.insertBefore(errorBox, submitBtn);
    errorBox.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }

  /* ---------- Validation ---------- */
  function validate(v) {
    var errors = [];
    var date = parseDate(v.date);

    if (date) {
      if (date < todayStart()) { errors.push('The date is in the past. Pick today or a later date.'); }
      else if (date.getDay() === 0) { errors.push('The lab timetable covers Monday to Saturday. Pick a different day.'); }
    }

    if (isLab) {
      if (!v.slots.length) { errors.push('Choose at least one booking slot.'); }
      if (date) {
        v.slots.forEach(function (s) {
          if (isBusy(s, date)) { errors.push(s + ' clashes with ' + classNameAt(s, date) + ' on ' + DAYS[date.getDay()] + '.'); }
        });
      }
    } else {
      if (!v.items.length) { errors.push('Choose at least one piece of equipment.'); }
      if (v.count > MAX_EQUIPMENT) { errors.push('Count of equipment cannot be more than ' + MAX_EQUIPMENT + '.'); }
      if (v.items.length && v.count && v.items.length !== v.count) {
        errors.push('You entered a count of ' + v.count + ' but ticked ' + plural(v.items.length, 'item') + '. Make them match.');
      }
    }
    return errors;
  }

  /* ---------- Summary + calculated results ---------- */
  function buildSummary(v) {
    var date = parseDate(v.date);
    var rows = [
      ['Name', v.name],
      ['Email', v.email],
      ['Role', v.role],
      ['Department', v.department],
      ['Purpose', v.purpose],
      ['Date', prettyDate(date)]
    ];
    if (isLab) {
      var mins = v.slots.length * SLOT_MINUTES;
      var sorted = v.slots.slice().sort();
      var last = sorted[sorted.length - 1];
      rows.push(['Students', String(v.students)]);
      rows.push(['Slots', v.slotLabels.join(', ')]);
      rows.push(['Total lab time', plural(v.slots.length, 'slot') + ' = ' + mins + ' minutes (' + (mins / 60).toFixed(1) + ' hours)']);
      rows.push(['Time per student', (Math.round(mins / v.students * 10) / 10) + ' minutes']);
      rows.push(['Booked window', sorted[0] + ' to ' + last.slice(0, 2) + ':50']);
    } else {
      rows.push(['Equipment', v.items.join(', ')]);
      rows.push(['Items borrowed', v.items.length + ' of ' + MAX_EQUIPMENT + ' allowed (' + (MAX_EQUIPMENT - v.items.length) + ' left)']);
    }
    return rows;
  }

  var summaryPanel = null;
  function showSummary(rows, title) {
    if (summaryPanel) { summaryPanel.remove(); }
    summaryPanel = el('article', 'summary');
    summaryPanel.setAttribute('aria-live', 'polite');
    summaryPanel.appendChild(el('h3', '', title));
    var dl = el('dl');
    rows.forEach(function (r) {
      dl.appendChild(el('dt', '', r[0]));
      dl.appendChild(el('dd', '', r[1]));
    });
    summaryPanel.appendChild(dl);
    form.insertAdjacentElement('afterend', summaryPanel);
    summaryPanel.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }


  var listPanel = null;
  var listEl = null;

  function renderBookings() {
    if (!bookings.length) {
      if (listPanel) { listPanel.remove(); listPanel = null; listEl = null; }
      return;
    }
    if (!listPanel) {
      listPanel = el('article');
      listPanel.appendChild(el('h3', '', isLab ? 'My lab bookings' : 'My equipment requests'));
      listEl = el('ul', 'booking-list');
      listPanel.appendChild(listEl);
      var contact = document.querySelector('main article:last-of-type');
      main().insertBefore(listPanel, contact);
    }
    listEl.textContent = '';
    bookings.forEach(function (b, i) {
      var li = el('li');
      li.appendChild(el('span', '', b.text));
      var btn = el('button', '', 'Cancel');
      btn.type = 'button';
      btn.addEventListener('click', function () {
        if (confirm('Cancel this ' + (isLab ? 'booking' : 'request') + '?\n\n' + b.text)) {
          bookings.splice(i, 1);
          saveBookings();
          renderBookings();
        }
      });
      li.appendChild(btn);
      listEl.appendChild(li);
    });
  }

  function main() { return document.querySelector('main'); }

  function bookingText(v) {
    var d = prettyDate(parseDate(v.date));
    return isLab
      ? d + ': ' + v.slots.join(', ') + ' (' + v.slots.length * SLOT_MINUTES + ' min) for ' + v.name
      : d + ': ' + v.items.join(', ') + ' for ' + v.name;
  }

  form.addEventListener('submit', function (e) {
  clearErrors();
  var v = readValues();
  var errors = validate(v);
  if (errors.length) {
    e.preventDefault();               // stop only when there are errors
    showErrors(errors);
    return;
  }
  var rows = buildSummary(v);
  var detail = rows.map(function (r) { return r[0] + ': ' + r[1]; }).join('\n');
  if (!confirm('Please confirm your ' + (isLab ? 'lab booking' : 'equipment request') + ':\n\n' + detail)) {
    e.preventDefault();               // user clicked Cancel
  }
  // otherwise the browser posts the form to Django
});

  /* ---------- Wire up live updates ---------- */
  form.addEventListener('change', function (e) {
    if (isLab) {
      if (e.target === dateInput) { refreshSlotAvailability(); } else { updateLive(); }
    } else {
      limitEquipment(e);
      updateLive();
    }
  });
  form.addEventListener('input', function (e) {
    var n = e.target.name;
    if (n === 'total_students' || n === 'equipment_count') { updateLive(); }
  });

  /* ---------- Start ---------- */
  
  updateLive();
})();
