/* board.js: the Yard Repair board (yardmaint/templates/yardmaint/board.html).

   Draws the lists and their cards from the data the page carries, then keeps
   them fresh by asking the server every few seconds whether anything changed.
   Wires the search box and the filter chips, "Show more" under a Ready list,
   drag and drop, the "Move to" window for screens without a mouse, and the
   card, list and delete windows.

   A Ready list keeps every finished card, so the server sends only its newest
   ones; the search and the chips are answered by the server too, so they look
   through every card and not only the ones on the screen.

   A viewer's page has no change control: the template leaves the windows and
   the change addresses out, and nothing here draws an edit button without
   them. The server refuses a change from a viewer whatever the page sends.

   Text from the server is always set with textContent, never as HTML. */
(function () {
    'use strict';

    var root = document.getElementById('ymRoot');
    var boardEl = document.getElementById('ymBoard');
    var dataEl = document.getElementById('ymData');
    if (!root || !boardEl || !dataEl) return;

    var POLL_MS = 5000;
    var cfg = root.dataset;
    var canChange = cfg.canChange === '1';
    var isAdmin = cfg.isAdmin === '1';
    var isSuper = cfg.isSuper === '1';

    var data = JSON.parse(dataEl.textContent);
    var lists = data.lists;
    var version = data.version;
    var archivedCount = data.archived || 0;

    var filter = { term: '', chip: 'all' };
    var limits = {};            // Ready list id -> how many of its cards this screen asked for
    var activeTab = null;       // the list a phone shows
    var paused = 0;             // > 0 while a window is open or a card is dragged
    var asked = 0;              // only the answer to the newest question is drawn
    var stale = false;          // the board changed while paused: ask again when free
    var dragId = null;
    var dragNode = null;        // the card in the air
    var slot = null;            // the dashed place where it would land
    var ghost = null;           // the card's copy that travels with the pointer
    var ghostAt = { x: 0, y: 0 };   // where on the card the pointer took hold
    // The browser's own picture of a dragged thing is see-through and fades
    // out, so it is swapped for nothing and the board draws the card itself.
    var noPicture = new Image();
    noPicture.src = 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7';

    var subEl = document.getElementById('ymSub');
    var tabsEl = document.getElementById('ymTabs');
    var searchEl = document.getElementById('ymSearch');
    var searchClear = document.getElementById('ymSearchClear');
    var toastEl = document.getElementById('ymToast');

    /* ------------------------------------------------------------ helpers */

    function el(tag, className, text) {
        var node = document.createElement(tag);
        if (className) node.className = className;
        if (text != null) node.textContent = text;
        return node;
    }

    function icon(name) {
        var node = el('i', 'bi ' + name);
        node.setAttribute('aria-hidden', 'true');
        return node;
    }

    /* The pictures the board draws itself. A truck is the icon font's; the
       trailer is the board's own (yardmaint.css, .ym-ico-trailer). */
    var STICKERS = {
        truck: 'bi-truck-front', trailer: 'ym-ico-trailer', repair: 'bi-wrench-adjustable', tools: 'bi-tools',
        engine: 'bi-gear', parking: 'bi-p-square', shop: 'bi-house-gear', warning: 'bi-exclamation-triangle',
        ready: 'bi-check-circle', waiting: 'bi-clock', electric: 'bi-lightning-charge', reefer: 'bi-snow',
        fuel: 'bi-fuel-pump', inspection: 'bi-clipboard-check', hold: 'bi-pause-circle', out: 'bi-box-arrow-right'
    };
    function picture(name) {
        var kind = STICKERS[name];
        if (!kind) return null;
        var node = kind.indexOf('bi-') === 0 ? icon(kind) : el('i', kind);
        node.setAttribute('aria-hidden', 'true');
        return node;
    }

    function button(className, label, iconName) {
        var node = el('button', className);
        node.type = 'button';
        if (iconName) node.appendChild(icon(iconName));
        if (label) node.appendChild(document.createTextNode(label));
        return node;
    }

    /* An address with a 0 where the id goes ('/card/0/update/') -> the real one. */
    function urlFor(template, id) {
        return template.replace('/0/', '/' + id + '/');
    }

    function toast(message) {
        if (!toastEl) return;
        toastEl.textContent = message;
        toastEl.classList.add('is-on');
        clearTimeout(toastEl._timer);
        toastEl._timer = setTimeout(function () { toastEl.classList.remove('is-on'); }, 3200);
    }

    /* Every call to the server. Rejects with the server's own words, so a
       refusal ("Your Yard Repair access is view only.") reaches the person. */
    function call(method, url, payload) {
        var options = {
            method: method,
            credentials: 'same-origin',
            headers: { 'X-Requested-With': 'XMLHttpRequest', 'Accept': 'application/json' }
        };
        if (method === 'POST') {
            options.headers['Content-Type'] = 'application/json';
            options.headers['X-CSRFToken'] = cfg.csrf || '';
            options.body = JSON.stringify(payload || {});
        }
        return fetch(url, options).then(function (response) {
            if (response.status === 401 && response.headers.get('X-Login-Url')) {
                window.location.href = response.headers.get('X-Login-Url');
            }
            return response.json().catch(function () { return {}; }).then(function (body) {
                if (!response.ok || body.ok === false) {
                    throw new Error(body.error || 'Could not reach the server. Try again.');
                }
                return body;
            });
        });
    }

    function findList(id) {
        for (var i = 0; i < lists.length; i++) {
            if (String(lists[i].id) === String(id)) return lists[i];
        }
        return null;
    }

    function findCard(id) {
        for (var i = 0; i < lists.length; i++) {
            for (var j = 0; j < lists[i].cards.length; j++) {
                if (String(lists[i].cards[j].id) === String(id)) return lists[i].cards[j];
            }
        }
        return null;
    }

    /* Take a card out of the board the page holds; returns where it stood. */
    function dropCard(id) {
        for (var i = 0; i < lists.length; i++) {
            for (var j = 0; j < lists[i].cards.length; j++) {
                if (String(lists[i].cards[j].id) === String(id)) {
                    lists[i].cards.splice(j, 1);
                    lists[i].total = Math.max(0, lists[i].total - 1);
                    return { list: lists[i], index: j };
                }
            }
        }
        return null;
    }

    /* Show a change at once, before the server answers: the card in its
       list at `index` (the top when none is given). sync() then brings the
       board as the server has it. */
    function placeCard(card, index) {
        dropCard(card.id);
        var list = findList(card.list_id);
        if (list) {
            var at = index == null ? 0 : Math.max(0, Math.min(index, list.cards.length));
            list.cards.splice(at, 0, card);
            list.total += 1;
        }
        render();
    }

    function take(answer) {
        lists = answer.lists;
        version = answer.version;
        if (answer.archived != null) archivedCount = answer.archived;
        render();
    }

    function filtering() {
        return filter.term !== '' || filter.chip !== 'all';
    }

    /* What this screen asks the board for: its search, its chip and how far
       "Show more" went on each Ready list. With `poll`, also the version it
       has, so an unchanged board costs a few bytes. */
    function question(poll) {
        var parts = [];
        if (poll) parts.push('v=' + encodeURIComponent(version));
        if (filter.term) parts.push('q=' + encodeURIComponent(filter.term));
        if (filter.chip !== 'all') parts.push('chip=' + encodeURIComponent(filter.chip));
        var more = Object.keys(limits).map(function (id) { return id + ':' + limits[id]; });
        if (more.length) parts.push('more=' + more.join(','));
        return cfg.urlState + (parts.length ? '?' + parts.join('&') : '');
    }

    /* Ask for the board now and draw it: after a change, a search, a chip or
       "Show more". While a window is open or a card is in the air the answer
       waits (release() asks again), so nothing moves under the person's hand. */
    function sync() {
        if (paused > 0) { stale = true; return; }
        var ask = ++asked;
        call('GET', question(false))
            .then(function (answer) {
                if (ask !== asked) return;
                if (paused > 0) { stale = true; return; }
                take(answer);
            })
            .catch(function (error) { toast(error.message); });
    }

    /* A window closed or a drag ended. */
    function release() {
        paused = Math.max(0, paused - 1);
        if (paused === 0 && stale) {
            stale = false;
            sync();
        }
    }

    /* How long the card has stood where it is: today, 1d, 2d ... */
    function ageOf(since) {
        var days = Math.floor((Date.now() / 1000 - since) / 86400);
        return days < 1 ? 'today' : days + 'd';
    }

    /* ------------------------------------------------------------ drawing */

    /* `still`: a card shown in the Archive window, which is not worked on. */
    function buildCard(card, still) {
        var live = canChange && !still;
        var node = el('article', 'ym-card ym-tone-' + card.tone + (live ? ' can-edit' : ''));
        node.dataset.id = card.id;
        node.dataset.rev = card.rev;
        node.dataset.tone = card.tone;
        node._card = card;
        if (live) {
            node.draggable = true;
            node.tabIndex = 0;
        }

        // The card shows only what the yard reads from across the room: the
        // picture of a truck or a trailer, the unit, its company, the issue
        // and how long it has stood in this list. The rest (the day and time,
        // the driver, a reopening) is in the card's window.
        var head = el('div', 'ym-card-head');
        var trailer = card.vehicle === 'trailer';
        var kind = el('span', 'ym-veh');
        kind.title = trailer ? 'Trailer' : 'Truck';
        kind.setAttribute('role', 'img');
        kind.setAttribute('aria-label', kind.title);
        kind.appendChild(picture(trailer ? 'trailer' : 'truck'));
        head.appendChild(kind);
        if (card.unit) head.appendChild(el('span', 'ym-unit', card.unit));
        if (card.company) {
            var company = el('span', 'ym-co', card.company);
            company.title = card.company;
            head.appendChild(company);
        }
        node.appendChild(head);

        // The issue, and beside its last line how long the card has stood
        // in this list: one row less, so more cards fit on a screen.
        var body = el('div', 'ym-card-body');
        if (card.issue) {
            var issue = el('p', 'ym-issue', card.issue);
            issue.title = card.issue;               // a long one is cut short on the card
            body.appendChild(issue);
        }
        var age = el('span', 'ym-age', ageOf(card.since));
        age.dataset.since = card.since;
        age.title = 'In this list since ' + card.when;
        body.appendChild(age);
        node.appendChild(body);

        if (live) {
            var edit = button('ym-edit', '', 'bi-pencil');
            edit.dataset.act = 'edit';
            edit.setAttribute('aria-label', 'Edit card ' + (card.unit || ''));
            node.appendChild(edit);

            var actions = el('div', 'ym-card-actions');
            var move = button('ym-card-btn ym-move', 'Move to', 'bi-arrow-left-right');
            move.dataset.act = 'move';
            actions.appendChild(move);
            node.appendChild(actions);
        }
        return node;
    }

    function buildMenu(col, list) {
        var old = col.querySelector('.ym-dots');
        if (old) old.remove();
        old = col.querySelector('.ym-menu');
        if (old) old.remove();

        var items = [];
        if (canChange) items.push(['edit-list', 'Edit', 'bi-pencil', '']);
        if (list.ready) items.push(['export', 'Export to Excel', 'bi-download', '']);
        if (isSuper) items.push(['delete-list', 'Delete list', 'bi-trash', 'is-danger']);
        if (!items.length) return;

        var head = col.querySelector('.ym-col-head');
        var dots = button('ym-dots', '', 'bi-three-dots-vertical');
        dots.dataset.act = 'menu';
        dots.setAttribute('aria-label', 'List actions');
        dots.setAttribute('aria-haspopup', 'true');
        dots.setAttribute('aria-expanded', 'false');
        head.appendChild(dots);

        var menu = el('div', 'ym-menu');
        menu.hidden = true;
        items.forEach(function (item) {
            var entry = button(item[3], item[1], item[2]);
            entry.dataset.act = item[0];
            menu.appendChild(entry);
        });
        head.appendChild(menu);
    }

    function buildColumn(list) {
        var col = el('section', 'ym-col');
        col.dataset.id = list.id;
        var head = el('header', 'ym-col-head');
        head.appendChild(el('span', 'ym-col-sticker'));
        head.appendChild(el('h2', 'ym-col-title'));
        head.appendChild(el('span', 'ym-count'));
        col.appendChild(head);
        var body = el('div', 'ym-col-body');
        var stack = el('div', 'ym-stack');
        body.appendChild(stack);
        col.appendChild(body);
        return col;
    }

    /* Bring the page in line with `lists`. A list or a card that did not
       change keeps its element, so nothing flickers and a scrolled list stays
       where it was; only what moved or changed is touched. */
    function render() {
        var cols = {};
        var cards = {};
        boardEl.querySelectorAll('.ym-col').forEach(function (node) { cols[node.dataset.id] = node; });
        boardEl.querySelectorAll('.ym-card').forEach(function (node) { cards[node.dataset.id] = node; });
        var keepCols = {};
        var keepCards = {};

        lists.forEach(function (list, at) {
            var col = cols[list.id] || buildColumn(list);
            keepCols[list.id] = true;
            col.querySelector('.ym-col-title').textContent = list.title;
            if (col.dataset.sticker !== (list.sticker || '')) {
                col.dataset.sticker = list.sticker || '';
                var mark = col.querySelector('.ym-col-sticker');
                mark.textContent = '';
                var drawn = picture(list.sticker);
                if (drawn) mark.appendChild(drawn);
                mark.hidden = !drawn;
            }
            col.dataset.color = list.color || '';
            if (col.dataset.kind !== list.kind) {
                col.dataset.kind = list.kind;
                buildMenu(col, list);
            }
            if (boardEl.children[at] !== col) boardEl.insertBefore(col, boardEl.children[at] || null);

            // "Add a card" stands under the first list, where new work arrives.
            // It is the list's foot, outside the part that scrolls, so it
            // stays on the screen however many cards the list holds.
            var body = col.querySelector('.ym-col-body');
            var adder = col.querySelector('.ym-add-card');
            if (canChange && at === 0 && !adder) {
                adder = button('ym-add-card', 'Add a card', 'bi-plus-lg');
                adder.dataset.act = 'add-card';
                col.appendChild(adder);
            } else if (adder && at !== 0) {
                adder.remove();
            }

            var stack = col.querySelector('.ym-stack');
            list.cards.forEach(function (card, index) {
                var node = cards[card.id];
                var fresh = !node || node.dataset.rev !== card.rev || node.dataset.tone !== card.tone;
                if (fresh) {
                    var built = buildCard(card);
                    if (node) node.remove();
                    node = built;
                    cards[card.id] = node;
                }
                keepCards[card.id] = true;
                if (stack.children[index] !== node) stack.insertBefore(node, stack.children[index] || null);
            });
            stack.classList.toggle('is-empty', list.cards.length === 0);
            stack.dataset.empty = filtering() ? 'No match' : (canChange ? 'Drop a card here' : 'No cards');

            // Under a Ready list that holds more cards than are on the screen.
            var more = body.querySelector('.ym-show-more');
            if (list.more && !more) {
                more = button('ym-show-more', '', 'bi-chevron-down');
                more.dataset.act = 'more';
                more.appendChild(el('span'));
                body.appendChild(more);
            } else if (!list.more && more) {
                more.remove();
                more = null;
            }
            if (more) {
                more.disabled = false;
                more.querySelector('span').textContent = filtering()
                    ? 'Show more'
                    : 'Show more (' + Math.max(0, list.total - list.cards.length) + ' older)';
            }
        });

        Object.keys(cards).forEach(function (id) { if (!keepCards[id]) cards[id].remove(); });
        Object.keys(cols).forEach(function (id) { if (!keepCols[id]) cols[id].remove(); });

        if (!findList(activeTab)) activeTab = lists.length ? lists[0].id : null;
        applyFilter();
    }

    /* ------------------------------------------------- search and filters */

    /* The counts, the line under the title and the phone tabs. A list's
       count is what it really holds; while searching it is "found / held". */
    function applyFilter() {
        var searching = filtering();
        var total = 0;
        var shown = 0;
        var ready = 0;
        var open = false;       // a Ready list has more matches than are shown
        lists.forEach(function (list) {
            var col = boardEl.querySelector('.ym-col[data-id="' + list.id + '"]');
            if (!col) return;
            total += list.total;
            shown += list.cards.length;
            if (list.ready) ready += list.total;
            if (list.more) open = true;
            list._found = list.cards.length + (list.more ? '+' : '');
            col.querySelector('.ym-count').textContent =
                searching ? list._found + ' / ' + list.total : String(list.total);
            col.classList.toggle('is-tab', String(list.id) === String(activeTab));
        });
        if (subEl) {
            subEl.textContent = searching
                ? shown + (open ? '+' : '') + ' of ' + total + ' found'
                : total + ' on the board · ' + ready + ' ready';
        }
        if (searchClear) searchClear.hidden = filter.term === '';
        var count = document.getElementById('ymArchiveCount');
        if (count) count.textContent = archivedCount ? String(archivedCount) : '';
        drawTabs(searching);
    }

    function drawTabs(searching) {
        if (!tabsEl) return;
        var have = tabsEl.querySelectorAll('.ym-tab');
        if (have.length !== lists.length) {
            tabsEl.textContent = '';
            lists.forEach(function () {
                var tab = button('ym-tab', '');
                tab.dataset.act = 'tab';
                tabsEl.appendChild(tab);
            });
            have = tabsEl.querySelectorAll('.ym-tab');
        }
        lists.forEach(function (list, at) {
            var tab = have[at];
            var on = String(list.id) === String(activeTab);
            tab.dataset.id = list.id;
            tab.textContent = list.title + ' · ' + (searching ? list._found : list.total);
            tab.classList.toggle('is-on', on);
            tab.setAttribute('aria-pressed', on ? 'true' : 'false');
        });
    }

    if (tabsEl) {
        tabsEl.addEventListener('click', function (event) {
            var tab = event.target.closest('.ym-tab');
            if (!tab) return;
            activeTab = tab.dataset.id;
            applyFilter();
        });
    }

    /* The search asks the server, so it finds a card in a long Ready list
       too, not only the cards on the screen. */
    function search() {
        var term = searchEl.value.trim();
        if (term === filter.term) return;
        filter.term = term;
        limits = {};
        sync();
    }

    var searchTimer = null;
    if (searchEl) {
        // Wait for a pause in typing, so the board does not reshuffle mid-number.
        searchEl.addEventListener('input', function () {
            clearTimeout(searchTimer);
            searchTimer = setTimeout(search, 300);
        });
        searchEl.addEventListener('keydown', function (event) {
            if (event.key !== 'Enter') return;
            clearTimeout(searchTimer);
            search();
        });
    }
    if (searchClear) {
        searchClear.addEventListener('click', function () {
            clearTimeout(searchTimer);
            searchEl.value = '';
            search();
            searchEl.focus();
        });
    }

    root.querySelectorAll('.ym-chip').forEach(function (chip) {
        chip.addEventListener('click', function () {
            filter.chip = chip.dataset.chip;
            root.querySelectorAll('.ym-chip').forEach(function (other) {
                var on = other === chip;
                other.classList.toggle('is-on', on);
                other.setAttribute('aria-pressed', on ? 'true' : 'false');
            });
            limits = {};
            sync();
        });
    });

    /* ------------------------------------------------------------ polling */

    /* Another person's change reaches this screen within POLL_MS. The
       version keeps the answer to a few bytes when nothing moved. Nothing is
       asked while a window is open or a card is in the air, so a poll never
       redraws what the person is working on. */
    function poll() {
        if (paused > 0 || document.hidden) return;
        var ask = ++asked;
        call('GET', question(true))
            .then(function (answer) {
                if (!answer.changed || ask !== asked) return;
                if (paused > 0) { stale = true; return; }
                take(answer);
            })
            .catch(function () { /* offline for a moment: the next tick asks again */ });
    }
    setInterval(poll, POLL_MS);
    document.addEventListener('visibilitychange', function () { if (!document.hidden) poll(); });

    /* The server's word after a change failed: show it and draw the board as
       the server has it, without reloading the page. */
    function recover(error) {
        toast(error && error.message ? error.message : 'Could not save. Try again.');
        sync();
    }

    // "today" turns into "1d" overnight on a board left open on a TV.
    setInterval(function () {
        boardEl.querySelectorAll('.ym-age').forEach(function (node) {
            node.textContent = ageOf(Number(node.dataset.since));
        });
    }, 10 * 60 * 1000);

    /* ------------------------------------------------- list menu (all levels) */

    function closeMenus() {
        boardEl.querySelectorAll('.ym-menu').forEach(function (menu) { menu.hidden = true; });
        boardEl.querySelectorAll('.ym-dots').forEach(function (dots) {
            dots.setAttribute('aria-expanded', 'false');
        });
    }
    document.addEventListener('click', function (event) {
        if (!event.target.closest('.ym-col-head')) closeMenus();
    });
    document.addEventListener('keydown', function (event) {
        if (event.key === 'Escape') closeMenus();
        var typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName);
        if (event.key === '/' && !typing && !document.querySelector('dialog[open]') && searchEl) {
            event.preventDefault();
            searchEl.focus();
        }
    });

    boardEl.addEventListener('click', function (event) {
        var target = event.target.closest('[data-act]');
        if (!target) return;
        var act = target.dataset.act;
        var col = target.closest('.ym-col');
        var cardNode = target.closest('.ym-card');

        if (act === 'menu') {
            var menu = col.querySelector('.ym-menu');
            var wasOpen = !menu.hidden;
            closeMenus();
            menu.hidden = wasOpen;
            target.setAttribute('aria-expanded', wasOpen ? 'false' : 'true');
            return;
        }
        closeMenus();
        if (act === 'export') {
            window.location.href = urlFor(cfg.urlExport, col.dataset.id);
            return;
        }
        if (act === 'more') {
            var long = findList(col.dataset.id);
            target.disabled = true;
            limits[long.id] = long.cards.length + 30;
            sync();
            return;
        }
        if (!canChange) return;
        if (act === 'add-card') openCard(col.dataset.id, null);
        if (act === 'edit-list') openList(findList(col.dataset.id));
        if (act === 'delete-list') deleteList(findList(col.dataset.id));
        if (act === 'edit') openCard(col.dataset.id, cardNode._card);
        if (act === 'move') openMove(cardNode._card);
    });

    /* --------------------------------------------------------- the archive */

    var archiveModal = document.getElementById('ymArchiveModal');
    var archiveRows = document.getElementById('ymArchiveRows');
    var archiveNote = document.getElementById('ymArchiveNote');
    var archiveMore = document.getElementById('ymArchiveMore');
    var archiveSearch = document.getElementById('ymArchiveSearch');
    var archiveLimit = 30;
    var archiveAsk = 0;
    var archiveTimer = null;

    var archivePart = 'trucks';
    var archiveParts = document.getElementById('ymArchiveParts');
    var PART_NAME = { trucks: 'Ready Trucks', trailers: 'Ready Trailers', deleted: 'Deleted' };

    function cell(text, className) {
        return el('td', className || '', text || '');
    }

    /* One part of the archive as a table, a row a card, like the cases on
       the Maintenance board. */
    function drawArchive(answer) {
        var finished = answer.part !== 'deleted';
        var table = el('table', 'ym-table');
        var head = el('tr');
        ['', 'Unit', 'Company', 'Driver', 'Issue', finished ? 'Ready' : 'Was in', 'Archived', ''].forEach(function (name) {
            head.appendChild(el('th', '', name));
        });
        var top = el('thead');
        top.appendChild(head);
        table.appendChild(top);
        var body = el('tbody');
        answer.rows.forEach(function (card) {
            var row = el('tr');
            var kind = el('span', 'ym-veh');
            kind.title = card.vehicle === 'trailer' ? 'Trailer' : 'Truck';
            kind.setAttribute('role', 'img');
            kind.setAttribute('aria-label', kind.title);
            kind.appendChild(picture(card.vehicle === 'trailer' ? 'trailer' : 'truck'));
            var first = el('td', 'ym-table-kind');
            first.appendChild(kind);
            row.appendChild(first);
            row.appendChild(cell(card.unit, 'ym-table-unit'));
            row.appendChild(cell(card.company));
            row.appendChild(cell(card.driver));
            row.appendChild(cell(card.issue, 'ym-table-issue'));
            row.appendChild(cell(finished ? card.ready : card.list, 'ym-table-when'));
            var when = cell(card.archived, 'ym-table-when');
            when.appendChild(el('small', '', card.archived_by === 'by itself' ? 'by itself' : 'by ' + card.archived_by));
            row.appendChild(when);
            var last = el('td', 'ym-table-act');
            if (cfg.urlCardRestore) {
                var back = button('ym-card-btn', 'Put back', 'bi-arrow-counterclockwise');
                back.dataset.act = 'restore';
                back.dataset.id = card.id;
                last.appendChild(back);
            }
            row.appendChild(last);
            body.appendChild(row);
        });
        table.appendChild(body);
        archiveRows.textContent = '';
        if (answer.rows.length) archiveRows.appendChild(table);
    }

    function loadArchive() {
        var mine = ++archiveAsk;
        var term = archiveSearch.value.trim();
        call('GET', cfg.urlArchive + '?part=' + archivePart + '&n=' + archiveLimit
                    + (term ? '&q=' + encodeURIComponent(term) : ''))
            .then(function (answer) {
                if (mine !== archiveAsk) return;
                archivedCount = answer.total;
                archiveParts.querySelectorAll('[data-part]').forEach(function (tab) {
                    var on = tab.dataset.part === answer.part;
                    tab.classList.toggle('is-on', on);
                    tab.setAttribute('aria-selected', on ? 'true' : 'false');
                    tab.querySelector('.ym-btn-count').textContent = String(answer.counts[tab.dataset.part] || 0);
                });
                drawArchive(answer);
                archiveMore.hidden = !answer.more;
                archiveMore.disabled = false;
                archiveNote.textContent = answer.rows.length
                    ? (term ? 'Found in ' + PART_NAME[answer.part] : 'The last archived first')
                    : (term ? 'Nothing in ' + PART_NAME[answer.part] + ' matches. Look at the numbers on the other parts.'
                            : 'Nothing here.');
                applyFilter();
            })
            .catch(function (error) { archiveNote.textContent = error.message; });
    }

    document.getElementById('ymArchive').addEventListener('click', function () {
        archiveLimit = 30;
        archivePart = 'trucks';
        archiveSearch.value = '';
        archiveRows.textContent = '';
        archiveNote.textContent = 'Loading\u2026';
        archiveMore.hidden = true;
        paused++;
        archiveModal.showModal();
        loadArchive();
    });
    archiveParts.addEventListener('click', function (event) {
        var tab = event.target.closest('[data-part]');
        if (!tab) return;
        archivePart = tab.dataset.part;
        archiveLimit = 30;
        archiveRows.scrollTop = 0;
        loadArchive();
    });
    archiveModal.addEventListener('close', release);
    archiveSearch.addEventListener('input', function () {
        clearTimeout(archiveTimer);
        archiveTimer = setTimeout(function () { archiveLimit = 30; loadArchive(); }, 250);
    });
    archiveSearch.addEventListener('keydown', function (event) {
        if (event.key === 'Enter') event.preventDefault();      // Enter must not close the window
    });
    archiveMore.addEventListener('click', function () {
        archiveMore.disabled = true;
        archiveLimit += 30;
        loadArchive();
    });
    archiveModal.addEventListener('click', function (event) {
        if (event.target.closest('[data-close]')) { archiveModal.close(); return; }
        var back = event.target.closest('[data-act="restore"]');
        if (!back) return;
        back.disabled = true;
        call('POST', urlFor(cfg.urlCardRestore, back.dataset.id))
            .then(function (answer) {
                var home = findList(answer.card.list_id);
                toast('Put back' + (home ? ' into ' + home.title : ''));
                stale = true;                   // closing the window asks for the board again
                loadArchive();
            })
            .catch(function (error) {
                archiveNote.textContent = error.message;
                back.disabled = false;
            });
    });

    /* ------------------------------------------------------------ the TV view */

    /* The board alone on the whole screen, in large writing, for the yard's
       TV. Everything still works in it: a card is dragged, added and edited
       as on a desk. It is entered with the TV button (full screen) or by
       opening the board's address with #tv at its end (for a TV that starts
       by itself); Esc or "Exit TV" leaves it. */
    var page = document.documentElement;
    var tvOn = false;
    var tvFull = false;         // this view put the browser in full screen
    var tvScale = 1;
    var tvWake = null;
    var tvClock = document.getElementById('ymTvClock');
    try { tvScale = parseFloat(window.localStorage.getItem('ymTvScale')) || 1; } catch (error) { tvScale = 1; }

    function tvSize(value) {
        tvScale = Math.min(1.8, Math.max(0.6, Math.round(value * 20) / 20));
        page.style.setProperty('--ym-tv-scale', String(tvScale));
        try { window.localStorage.setItem('ymTvScale', String(tvScale)); } catch (error) { /* a private window */ }
    }

    /* A screen that shows the board all day must not go to sleep. */
    function tvAwake(on) {
        if (!navigator.wakeLock) return;
        if (on && !tvWake) {
            navigator.wakeLock.request('screen').then(function (lock) {
                tvWake = lock;
                lock.addEventListener('release', function () { tvWake = null; });
            }).catch(function () { /* not allowed here: the screen keeps its own settings */ });
        } else if (!on && tvWake) {
            tvWake.release().catch(function () {});
            tvWake = null;
        }
    }

    function tvTick() {
        if (!tvOn || !tvClock) return;
        try {
            tvClock.textContent = new Intl.DateTimeFormat('en-US', {
                timeZone: cfg.timeZone || undefined, month: '2-digit', day: '2-digit',
                hour: '2-digit', minute: '2-digit', hour12: false
            }).format(new Date()).replace(',', '');
        } catch (error) { tvClock.textContent = ''; }
    }
    setInterval(tvTick, 20000);

    function tv(on, full) {
        tvOn = on;
        page.classList.toggle('ym-tv', on);
        if (on) {
            tvSize(tvScale);
            if (window.location.hash !== '#tv') window.history.replaceState(null, '', '#tv');
            if (full && page.requestFullscreen && !document.fullscreenElement) {
                page.requestFullscreen().then(function () { tvFull = true; }).catch(function () {});
            }
            tvTick();
        } else {
            if (window.location.hash === '#tv') {
                window.history.replaceState(null, '', window.location.pathname + window.location.search);
            }
            if (tvFull && document.fullscreenElement && document.exitFullscreen) document.exitFullscreen().catch(function () {});
            tvFull = false;
        }
        tvAwake(on);
    }

    document.getElementById('ymTv').addEventListener('click', function () { tv(true, true); });
    document.getElementById('ymTvExit').addEventListener('click', function () { tv(false); });
    document.getElementById('ymTvBigger').addEventListener('click', function () { tvSize(tvScale + 0.1); });
    document.getElementById('ymTvSmaller').addEventListener('click', function () { tvSize(tvScale - 0.1); });
    // Esc takes the browser out of full screen: the TV view goes with it.
    document.addEventListener('fullscreenchange', function () {
        if (!document.fullscreenElement && tvOn && tvFull) tv(false);
    });
    document.addEventListener('visibilitychange', function () {
        if (!document.hidden && tvOn) tvAwake(true);
    });
    document.addEventListener('keydown', function (event) {
        if (!tvOn || document.querySelector('dialog[open]')) return;
        if (/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName)) return;
        if (event.key === '+' || event.key === '=') tvSize(tvScale + 0.1);
        if (event.key === '-') tvSize(tvScale - 0.1);
    });
    if (window.location.hash === '#tv') tv(true, false);
    window.addEventListener('hashchange', function () {
        var wanted = window.location.hash === '#tv';
        if (wanted !== tvOn) tv(wanted, false);
    });

    render();
    if (!canChange) return;

    /* ============================ from here on: staff and admins only ====== */

    var cardModal = document.getElementById('ymCardModal');
    var cardForm = document.getElementById('ymCardForm');
    var cardTitle = document.getElementById('ymCardTitle');
    var cardError = document.getElementById('ymCardError');
    var cardSave = document.getElementById('ymCardSave');
    var cardArchive = document.getElementById('ymCardArchive');
    var unitHits = document.getElementById('ymUnitHits');
    var trail = document.getElementById('ymTrail');
    var trailRows = document.getElementById('ymTrailRows');
    var listModal = document.getElementById('ymListModal');
    var listTitle = document.getElementById('ymListTitle');
    var listName = document.getElementById('ymListName');
    var listKind = document.getElementById('ymListKind');
    var listError = document.getElementById('ymListError');
    var listSave = document.getElementById('ymListSave');
    var stickers = document.getElementById('ymStickers');
    var moveModal = document.getElementById('ymMoveModal');
    var moveLists = document.getElementById('ymMoveLists');
    var confirmModal = document.getElementById('ymConfirmModal');

    var editing = null;         // the card in the window; null while adding one
    var editingList = null;     // the list in the window; null while adding one
    var picked = null;          // the unit taken from the Trucks or Trailers list

    /* A window stops the polling while it is open. */
    function show(modal) {
        paused++;
        modal.showModal();
    }
    [cardModal, listModal, moveModal, confirmModal].forEach(function (modal) {
        if (!modal) return;
        modal.addEventListener('close', release);
        modal.addEventListener('click', function (event) {
            if (event.target.closest('[data-close]')) modal.close();
        });
    });

    function fail(node, message) {
        node.textContent = message;
        node.hidden = false;
    }

    /* ----------------------------------------------------- drag and drop */

    /* A copy of the card, solid and a little tilted, travels with the
       pointer. The card itself is folded away and a dashed place of its
       size stands where it would land, moving as the pointer moves over the
       lists. */
    function moveGhost(event) {
        if (!ghost) return;
        // (a browser reports 0,0 at the very end of a drag: not a place)
        if (!event.clientX && !event.clientY) return;
        ghost.style.transform = 'translate(' + (event.clientX - ghostAt.x) + 'px,'
            + (event.clientY - ghostAt.y) + 'px) rotate(2.5deg)';
    }
    document.addEventListener('dragover', moveGhost);

    boardEl.addEventListener('dragstart', function (event) {
        var node = event.target.closest('.ym-card');
        if (!node) return;
        dragId = node.dataset.id;
        dragNode = node;
        paused++;
        slot = el('div', 'ym-slot');
        slot.style.height = node.offsetHeight + 'px';
        event.dataTransfer.effectAllowed = 'move';
        event.dataTransfer.setData('text/plain', dragId);
        if (event.dataTransfer.setDragImage) event.dataTransfer.setDragImage(noPicture, 0, 0);

        var box = node.getBoundingClientRect();
        ghostAt = { x: event.clientX - box.left, y: event.clientY - box.top };
        ghost = node.cloneNode(true);
        ghost.classList.add('ym-ghost');
        ghost.removeAttribute('draggable');
        ghost.style.width = box.width + 'px';
        root.appendChild(ghost);
        moveGhost(event);
        setTimeout(function () {
            if (dragNode !== node || !node.parentNode) return;
            node.parentNode.insertBefore(slot, node);
            node.classList.add('is-dragging');
        }, 0);
    });

    /* The end of a drag, however it ends (dropped, let go outside, Esc). Runs
       once per drag, so the polling it paused always starts again. */
    function endDrag() {
        if (dragId === null) return;
        dragId = null;
        dragNode = null;
        if (slot && slot.parentNode) slot.parentNode.removeChild(slot);
        slot = null;
        if (ghost && ghost.parentNode) ghost.parentNode.removeChild(ghost);
        ghost = null;
        boardEl.querySelectorAll('.is-dragging').forEach(function (node) { node.classList.remove('is-dragging'); });
        boardEl.querySelectorAll('.is-over').forEach(function (col) { col.classList.remove('is-over'); });
        release();
    }
    document.addEventListener('dragend', endDrag);

    /* The cards of a list that are on the screen, the one in the air aside. */
    function others(col) {
        return Array.prototype.filter.call(col.querySelectorAll('.ym-card'), function (node) {
            return node !== dragNode && node !== ghost;
        });
    }

    boardEl.addEventListener('dragover', function (event) {
        var col = event.target.closest('.ym-col');
        if (!col || dragId === null) return;
        event.preventDefault();
        boardEl.querySelectorAll('.is-over').forEach(function (other) {
            if (other !== col) other.classList.remove('is-over');
        });
        col.classList.add('is-over');
        if (!slot) return;
        // The place comes from where the pointer is among the list's cards.
        // While searching, the cards on the screen are only some of the
        // list, so the card goes to the top.
        var rows = others(col);
        var before = null;
        if (filtering()) {
            before = rows[0] || null;
        } else {
            for (var i = 0; i < rows.length; i++) {
                var box = rows[i].getBoundingClientRect();
                if (event.clientY < box.top + box.height / 2) { before = rows[i]; break; }
            }
        }
        var stack = col.querySelector('.ym-stack');
        // (the folded card may stand between the place and the card after it)
        var next = slot.nextElementSibling;
        if (next === dragNode) next = next.nextElementSibling;
        if (slot.parentNode !== stack || next !== before) stack.insertBefore(slot, before);
    });

    boardEl.addEventListener('drop', function (event) {
        var col = event.target.closest('.ym-col');
        if (!col || dragId === null) return;
        event.preventDefault();
        var card = findCard(dragId);
        var list = findList(col.dataset.id);
        // The index is the number of cards above the dashed place.
        var index = 0;
        var rows = others(col);
        if (slot && slot.parentNode && col.contains(slot)) {
            for (var i = 0; i < rows.length; i++) {
                if (rows[i].compareDocumentPosition(slot) & Node.DOCUMENT_POSITION_FOLLOWING) index = i + 1;
            }
        } else {
            index = rows.length;
        }
        endDrag();
        if (!card || !list) return;
        moveCard(card, list, filtering() ? 0 : index);
    });

    /* Move at once on the page; the server has the last word (a trailer
       dropped on Ready Trucks is sent on to Ready Trailers). */
    function moveCard(card, list, index) {
        var moved = Object.assign({}, card, { list_id: list.id });
        placeCard(moved, index);
        call('POST', urlFor(cfg.urlCardMove, card.id), { list_id: list.id, index: index })
            .then(function (answer) {
                placeCard(answer.card, answer.redirected ? 0 : index);
                if (answer.redirected) {
                    toast(answer.card.vehicle === 'trailer'
                        ? 'Trailer sent to the Ready Trailers list'
                        : 'Truck sent to the Ready Trucks list');
                }
                sync();
            })
            .catch(recover);
    }

    function openMove(card) {
        moveLists.textContent = '';
        lists.forEach(function (list) {
            if (list.id === card.list_id) return;
            var choice = button('ym-btn', list.title);
            choice.addEventListener('click', function () {
                moveModal.close();
                moveCard(card, list, 0);
            });
            moveLists.appendChild(choice);
        });
        document.getElementById('ymMoveTitle').textContent = 'Move ' + (card.unit || 'card') + ' to';
        show(moveModal);
    }

    /* ------------------------------------------------------- card window */

    function setCompany(card) {
        var select = cardForm.company;
        var other = cardForm.company_other;
        other.value = '';
        if (card && card.company_id && select.querySelector('option[value="' + card.company_id + '"]')) {
            select.value = String(card.company_id);
        } else if (card && (card.company_other || card.company)) {
            select.value = 'other';
            other.value = card.company_other || card.company;
        } else {
            select.value = '';
        }
        other.hidden = select.value !== 'other';
    }

    function openCard(listId, card) {
        editing = card;
        picked = null;
        cardError.hidden = true;
        hideHits();

        var listSelect = cardForm.list_id;
        listSelect.textContent = '';
        lists.forEach(function (list) {
            var option = el('option', '', list.title);
            option.value = list.id;
            listSelect.appendChild(option);
        });
        listSelect.value = String(card ? card.list_id : listId);

        cardTitle.textContent = card ? 'Edit card' : 'New card';
        var target = findList(listId);
        cardForm.vehicle.value = card ? card.vehicle
            : (target && target.kind === 'ready_trailers' ? 'trailer' : 'truck');
        cardForm.unit.value = card ? card.unit : '';
        cardForm.driver.value = card ? card.driver : '';
        cardForm.issue.value = card ? card.issue : '';
        cardForm.urgent.checked = !!card && card.priority === 'urgent';
        setCompany(card);
        if (card && (card.truck_id || card.trailer_id)) {
            picked = { id: card.truck_id || card.trailer_id, unit: card.unit, vehicle: card.vehicle };
        }

        var caseNote = document.getElementById('ymCaseNote');
        caseNote.hidden = !(card && card.case);
        caseNote.textContent = card && card.case
            ? 'Tied to its case on Trucks > Maintenance: what is saved here is saved on the case too, '
              + 'and moving the card changes the case\u2019s status.'
            : '';

        trail.hidden = !card;
        trailRows.textContent = '';
        if (card) loadTrail(card.id);
        if (cardArchive) cardArchive.hidden = !card;

        show(cardModal);
        setTimeout(function () { cardForm.unit.focus(); }, 40);
    }

    document.getElementById('ymAddCard').addEventListener('click', function () {
        if (lists.length) openCard(lists[0].id, null);
    });

    cardForm.company.addEventListener('change', function () {
        var other = cardForm.company_other;
        other.hidden = cardForm.company.value !== 'other';
        if (!other.hidden) other.focus();
    });

    /* Units from the Trucks or the Trailers list as the person types. Picking
       one fills the company and the driver it has there; a unit that is on
       neither list is simply typed in. */
    var hitTimer = null;
    var hitAsk = 0;

    function hideHits() {
        unitHits.hidden = true;
        unitHits.textContent = '';
        cardForm.unit.setAttribute('aria-expanded', 'false');
    }

    function showHits(results) {
        unitHits.textContent = '';
        results.forEach(function (hit) {
            var choice = el('button');
            choice.type = 'button';
            choice.setAttribute('role', 'option');
            choice.appendChild(el('b', '', hit.unit));
            choice.appendChild(el('small', '', [hit.company, hit.driver].filter(Boolean).join(' · ')));
            choice.addEventListener('click', function () {
                // fresh: picked in this window, so the driver and company below came from it
                picked = { id: hit.id, unit: hit.unit, vehicle: cardForm.vehicle.value, fresh: true };
                cardForm.unit.value = hit.unit;
                cardForm.driver.value = hit.driver || '';
                setCompany({ company_id: hit.company_id, company_other: hit.company_id ? '' : hit.company });
                hideHits();
                cardForm.issue.focus();
            });
            unitHits.appendChild(choice);
        });
        unitHits.hidden = results.length === 0;
        cardForm.unit.setAttribute('aria-expanded', results.length ? 'true' : 'false');
    }

    function lookUp() {
        var term = cardForm.unit.value.trim();
        if (!term) { hideHits(); return; }
        var ask = ++hitAsk;
        call('GET', cfg.urlUnits + '?vehicle=' + encodeURIComponent(cardForm.vehicle.value)
            + '&q=' + encodeURIComponent(term))
            .then(function (answer) {
                // Only the answer to what is in the box now is shown.
                if (ask === hitAsk && cardModal.open) showHits(answer.results || []);
            })
            .catch(hideHits);
    }

    cardForm.unit.addEventListener('input', function () {
        clearTimeout(hitTimer);
        hitTimer = setTimeout(lookUp, 220);
    });
    cardForm.unit.addEventListener('keydown', function (event) {
        if (event.key === 'Escape' && !unitHits.hidden) {
            event.preventDefault();
            hideHits();
        }
    });
    /* Truck or Trailer changed: the number already in the box is looked up
       again, in the list now chosen, so its units show at once. A unit
       picked from the other list a moment ago takes away the driver and the
       company it had filled in. */
    cardForm.addEventListener('change', function (event) {
        if (event.target.name !== 'vehicle') return;
        if (picked && picked.fresh && picked.vehicle !== cardForm.vehicle.value) {
            cardForm.driver.value = '';
            setCompany(null);
        }
        picked = null;
        clearTimeout(hitTimer);
        hitAsk += 1;                     // an answer from the other list is not shown
        hideHits();
        if (cardForm.unit.value.trim()) lookUp();
    });
    cardModal.addEventListener('click', function (event) {
        if (!event.target.closest('.ym-unit-field')) hideHits();
    });

    /* The card's way at the bottom of its window, oldest first: who opened
       it and when, each list it went to; edits summed up in the last line. */
    function loadTrail(id) {
        call('GET', urlFor(cfg.urlCardActivity, id)).then(function (answer) {
            if (!editing || editing.id !== id) return;          // another card's window by now
            trailRows.textContent = '';
            (answer.rows || []).forEach(function (row) {
                var line = el('li', 'ym-trail-' + row.kind);
                line.appendChild(el('span', 'ym-trail-text', row.text));
                line.appendChild(el('small', '', [row.who, row.at].filter(Boolean).join(' \u00b7 ')));
                trailRows.appendChild(line);
            });
            trailRows.scrollTop = trailRows.scrollHeight;       // the latest step in sight
        }).catch(function () { trailRows.textContent = ''; });
    }

    cardSave.addEventListener('click', function () {
        var form = cardForm;
        var unit = form.unit.value.trim();
        var company = form.company.value;
        var payload = {
            vehicle: form.vehicle.value,
            unit: unit,
            driver: form.driver.value.trim(),
            issue: form.issue.value.trim(),
            priority: form.urgent.checked ? 'urgent' : 'normal',
            list_id: Number(form.list_id.value),
            company_id: company && company !== 'other' ? Number(company) : null,
            company_other: company === 'other' ? form.company_other.value.trim() : '',
            truck_id: null,
            trailer_id: null
        };
        // The link to the Trucks or Trailers list holds only while the box
        // still shows the unit that was picked.
        if (picked && picked.unit === unit && picked.vehicle === payload.vehicle) {
            payload[payload.vehicle === 'trailer' ? 'trailer_id' : 'truck_id'] = picked.id;
        }
        if (!payload.unit && !payload.issue) {
            fail(cardError, 'Enter a unit number or describe the issue.');
            form.unit.focus();
            return;
        }
        cardError.hidden = true;
        cardSave.disabled = true;

        var was = editing ? dropCardPeek(editing.id) : null;
        var url = editing ? urlFor(cfg.urlCardUpdate, editing.id) : cfg.urlCardCreate;
        call('POST', url, payload)
            .then(function (answer) {
                var stayed = was && was.listId === answer.card.list_id;
                // A new card goes to the end of its list, as the server puts
                // it, except in a Ready list, where the newest stand on top.
                var home = findList(answer.card.list_id);
                var last = !editing && home && !home.ready;
                placeCard(answer.card, stayed ? was.index : (last ? home.cards.length : 0));
                if (last) {
                    // the end of a long list may be below the fold: bring it in sight
                    var made = boardEl.querySelector('.ym-card[data-id="' + answer.card.id + '"]');
                    if (made) made.scrollIntoView({ block: 'nearest' });
                }
                stale = true;                   // closing the window asks for the board again
                cardModal.close();
                if (answer.card.list_id !== payload.list_id) {
                    toast('Sent to the list that matches this vehicle');
                }
            })
            .catch(function (error) { fail(cardError, error.message); })
            .then(function () { cardSave.disabled = false; });
    });

    /* Admins: the card leaves the board for the archive, from where it can be
       put back. Nothing is deleted. */
    if (cardArchive) {
        cardArchive.addEventListener('click', function () {
            if (!editing) return;
            var card = editing;
            cardArchive.disabled = true;
            call('POST', urlFor(cfg.urlCardArchive, card.id))
                .then(function () {
                    dropCard(card.id);
                    archivedCount += 1;
                    render();
                    stale = true;               // closing the window asks for the board again
                    cardModal.close();
                    toast('Archived. It can be put back from Archive.');
                })
                .catch(function (error) { fail(cardError, error.message); })
                .then(function () { cardArchive.disabled = false; });
        });
    }

    /* Where a card stands now, without moving it. */
    function dropCardPeek(id) {
        for (var i = 0; i < lists.length; i++) {
            for (var j = 0; j < lists[i].cards.length; j++) {
                if (String(lists[i].cards[j].id) === String(id)) return { listId: lists[i].id, index: j };
            }
        }
        return null;
    }

    /* ------------------------------------------------------- list window */

    var listSticker = '';       // the sticker picked in the window
    stickers.querySelectorAll('button').forEach(function (choice) {
        var drawn = picture(choice.dataset.sticker);
        if (drawn) choice.appendChild(drawn);
    });

    function markSticker() {
        stickers.querySelectorAll('button').forEach(function (choice) {
            var on = choice.dataset.sticker === listSticker;
            choice.classList.toggle('is-on', on);
            choice.setAttribute('aria-pressed', on ? 'true' : 'false');
        });
    }

    function listColor() {
        var on = listModal.querySelector('input[name="ymListColor"]:checked');
        return on ? on.value : '';
    }

    function openList(list) {
        editingList = list || null;
        listError.hidden = true;
        listTitle.textContent = list ? 'Edit list' : 'New list';
        listSave.textContent = list ? 'Save' : 'Create';
        listName.value = list ? list.title : '';
        listKind.value = list ? list.kind : 'active';
        listSticker = list ? (list.sticker || '') : '';
        var color = list ? (list.color || '') : '';
        listModal.querySelectorAll('input[name="ymListColor"]').forEach(function (choice) {
            choice.checked = choice.value === color;
        });
        markSticker();
        show(listModal);
        setTimeout(function () { listName.select(); }, 40);
    }

    document.getElementById('ymAddList').addEventListener('click', function () { openList(null); });
    /* Picking the sticker a list already has takes it off. */
    stickers.addEventListener('click', function (event) {
        var choice = event.target.closest('[data-sticker]');
        if (!choice) return;
        listSticker = listSticker === choice.dataset.sticker ? '' : choice.dataset.sticker;
        markSticker();
    });

    listSave.addEventListener('click', function () {
        var title = listName.value.trim();
        if (!title) {
            fail(listError, 'Enter a list name.');
            listName.focus();
            return;
        }
        listError.hidden = true;
        listSave.disabled = true;
        var url = editingList ? urlFor(cfg.urlListUpdate, editingList.id) : cfg.urlListCreate;
        call('POST', url, { title: title, kind: listKind.value, color: listColor(), sticker: listSticker })
            .then(function () {
                stale = true;                   // closing the window asks for the board again
                listModal.close();
                toast(editingList ? 'List updated' : 'List added');
            })
            .catch(function (error) { fail(listError, error.message); })
            .then(function () { listSave.disabled = false; });
    });

    if (!isSuper) return;

    /* ============================== from here on: superadmins only ======== */

    var confirmTitle = document.getElementById('ymConfirmTitle');
    var confirmText = document.getElementById('ymConfirmText');
    var confirmWord = document.getElementById('ymConfirmWord');
    var confirmInput = document.getElementById('ymConfirmInput');
    var confirmGo = document.getElementById('ymConfirmGo');
    var confirmRun = null;

    /* Typing the unit or the list's name is the only way through, so a
       mis-click never deletes anyone's work. */
    function askConfirm(options) {
        confirmRun = options.run;
        confirmTitle.textContent = options.title;
        confirmText.textContent = options.text;
        confirmWord.textContent = options.word;
        confirmInput.value = '';
        confirmGo.disabled = true;
        show(confirmModal);
        setTimeout(function () { confirmInput.focus(); }, 40);
    }
    confirmInput.addEventListener('input', function () {
        confirmGo.disabled = confirmInput.value.trim().toLowerCase()
            !== confirmWord.textContent.trim().toLowerCase();
    });
    confirmInput.addEventListener('keydown', function (event) {
        if (event.key === 'Enter' && !confirmGo.disabled) {
            event.preventDefault();
            confirmGo.click();
        }
    });
    confirmGo.addEventListener('click', function () {
        if (confirmGo.disabled || !confirmRun) return;
        var run = confirmRun;
        confirmRun = null;
        confirmModal.close();
        run();
    });

    /* A word a person can type: the name without stickers and odd signs. */
    function plain(text) {
        return text.replace(/[^\p{L}\p{N} \-\/&.]/gu, '').replace(/\s+/g, ' ').trim();
    }

    function deleteList(list) {
        if (!list) return;
        askConfirm({
            title: 'Delete list',
            text: 'This takes the list off the board. A list with cards on it is not deleted: move or archive them first.',
            word: plain(list.title) || 'DELETE',
            run: function () {
                call('POST', urlFor(cfg.urlListDelete, list.id))
                    .then(function () {
                        toast('List deleted');
                        sync();
                    })
                    .catch(recover);
            }
        });
    }
})();
