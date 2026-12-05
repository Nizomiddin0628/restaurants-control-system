"""Yard Repair: the board's page and the small JSON addresses its
script calls.

Access is not checked here. access.middleware.BoardAccessMiddleware answers
every address of this app by the account's Board access line: a viewer opens
(GET), staff also change (POST), and only an admin reaches the addresses
listed as admin_only in access/boards.py (the deletes).
"""
import json
import logging
from functools import wraps
from io import BytesIO

from django.conf import settings
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_POST, require_safe

from access import guard

from . import board as rules
from . import cases
from .models import Activity, BoardList, Card

BOARD = 'yardmaint'


def checked(view):
    """A safety net under every view here: it runs only when the access
    middleware has answered for this board (it marks the request). Should the
    board ever drop out of access/boards.py, or the middleware out of the
    settings, these addresses close instead of opening to everyone."""
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if getattr(request, 'board_checked', None) != BOARD:
            return JsonResponse({'ok': False, 'error': 'Access to Yard Repair is not set up.'}, status=403)
        return view(request, *args, **kwargs)
    return wrapped


def _body(request):
    try:
        data = json.loads(request.body or '{}')
    except (ValueError, UnicodeDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _text(data, key, limit):
    return ' '.join(str(data.get(key) or '').split())[:limit]


def _refuse(message, status=400):
    return JsonResponse({'ok': False, 'error': message}, status=status)


def _gone(what='card'):
    """A card or a list that is not there (any more). Answered here, as JSON:
    the site's own 404 page is a redirect, which a page's script cannot read."""
    return _refuse(f'This {what} is no longer here. The board has been refreshed.'
                   if what == 'card' else 'This list is no longer on the board.', 404)


def _tell_case(card, user, moved):
    """A card tied to a Trucks > Maintenance case was changed: the case
    follows (cases.py). A failure there is logged and undone on its own; the
    card's change stands."""
    if card.case_id is None:
        return
    try:
        with transaction.atomic():
            cases.card_saved(card, user, moved)
    except Exception:                                    # noqa: BLE001
        logging.getLogger(__name__).exception('Maintenance case %s of card %s', card.case_id, card.pk)


def _open_case(card, user):
    """A card just added opens its case in Trucks > Maintenance (cases.py).
    A failure there is logged and undone on its own; the card stands."""
    try:
        with transaction.atomic():
            cases.open_case(card, user)
    except Exception:                                    # noqa: BLE001
        card.case = None
        card.opened_case = False
        logging.getLogger(__name__).exception('A Maintenance case for the new card %s', card.pk)


def _answer(card=None, **extra):
    body = {'ok': True, 'version': rules.version()}
    if card is not None:
        body['card'] = rules.card_dict(card)
    body.update(extra)
    return JsonResponse(body)


def _live_list(pk):
    try:
        return BoardList.objects.filter(is_archived=False, pk=int(pk)).first()
    except (TypeError, ValueError):
        return None


def _fill(card, data):
    """Put the form's fields on a card. Returns an error text, or None.

    Every value is checked against what the board knows; nothing the browser
    sends is trusted as it comes.
    """
    from core.models import Trailer
    from trucks.models import Company, Vehicle

    if 'vehicle' in data:
        if data['vehicle'] not in Card.VEHICLES:
            return 'Pick Truck or Trailer.'
        card.vehicle = data['vehicle']
    if 'priority' in data:
        if data['priority'] not in Card.PRIORITIES:
            return 'Unknown priority.'
        card.priority = data['priority']
    if 'unit' in data:
        card.unit = _text(data, 'unit', 40)
    if 'driver' in data:
        card.driver = _text(data, 'driver', 200)
    if 'issue' in data:
        card.issue = str(data.get('issue') or '').strip()[:4000]

    # The unit picked from the Trucks or Trailers list. A card keeps the link
    # only while it still names that unit of that kind.
    if 'truck_id' in data or 'trailer_id' in data or 'vehicle' in data or 'unit' in data:
        truck = trailer = None
        try:
            if card.vehicle == Card.VEHICLE_TRUCK and data.get('truck_id'):
                truck = Vehicle.objects.filter(pk=int(data['truck_id'])).first()
            if card.vehicle == Card.VEHICLE_TRAILER and data.get('trailer_id'):
                trailer = Trailer.objects.filter(pk=int(data['trailer_id'])).first()
        except (TypeError, ValueError):
            return 'Unknown unit.'
        same = lambda a, b: (a or '').strip().lower() == (b or '').strip().lower()     # noqa: E731
        card.truck = truck if truck and same(truck.unit_number, card.unit) else None
        card.trailer = trailer if trailer and same(trailer.trailer_number, card.unit) else None

    if 'company_id' in data or 'company_other' in data:
        company = None
        if data.get('company_id'):
            try:
                company = Company.objects.filter(pk=int(data['company_id']), is_managed=True).first()
            except (TypeError, ValueError):
                company = None
            if company is None:
                return 'Unknown company.'
        card.company = company
        card.company_other = '' if company else _text(data, 'company_other', 120)

    if not card.unit and not card.issue:
        return 'Enter a unit number or describe the issue.'
    return None


# ------------------------------------------------------------------ pages


@checked
@require_safe
def board(request):
    user = request.user
    rules.tidy()
    return render(request, 'yardmaint/board.html', {
        'payload': rules.payload(),
        'is_super': guard.has_full_access(user),
        'time_zone': settings.TIME_ZONE,            # the clock of the TV view
        'colors': BoardList.COLORS,
        'stickers': BoardList.STICKERS,
        'companies': rules.form_companies(),
        'vehicle_choices': Card.VEHICLE_CHOICES,
        'kind_choices': BoardList.KIND_CHOICES,
        'can_change': guard.can_change(user, BOARD),
        'is_admin': guard.is_admin(user, BOARD),
    })


@checked
@require_safe
def state(request):
    """The board, for the page's script. With `v` (polling) the answer is a
    few bytes when nothing changed. `q` and `chip` are the search box and the
    filter chips; `more` is how many cards of which Ready list the screen
    asked for (rules.read_limits)."""
    rules.tidy()
    current = rules.version()
    if request.GET.get('v') == current:
        return JsonResponse({'changed': False, 'version': current})
    chip = request.GET.get('chip') or ''
    return JsonResponse(dict(
        rules.payload(limits=rules.read_limits(request.GET.get('more')),
                      term=request.GET.get('q') or '', chip=chip if chip in rules.CHIPS else ''),
        changed=True))


@checked
@require_safe
def unit_search(request):
    """Units for the card form's Unit box, from the Trucks list or the
    Trailers list, with the company and the driver each one has there."""
    from core.models import Trailer
    from trucks.models import Vehicle
    from trucks.normalize import company_short_name

    term = (request.GET.get('q') or '').strip()[:40]
    if not term:
        return JsonResponse({'results': []})
    results = []
    if request.GET.get('vehicle') == Card.VEHICLE_TRAILER:
        rows = (Trailer.objects.select_related('user_company')
                .filter(trailer_number__icontains=term)
                .exclude(status__in=('inactive', 'total')).order_by('trailer_number')[:8])
        for row in rows:
            name = row.user_company.name if row.user_company_id else ''
            company = rules.match_company(name)
            results.append({
                'id': row.id, 'unit': row.trailer_number,
                'company_id': company.id if company else None,
                'company': company_short_name(company.name) if company else name,
                'driver': ' '.join((row.driver_info or '').split())[:80],
            })
    else:
        rows = (Vehicle.objects.select_related('company')
                .filter(unit_number__icontains=term)
                .exclude(status=Vehicle.Status.INACTIVE).order_by('unit_number')[:8])
        for row in rows:
            managed = bool(row.company_id and row.company.is_managed)
            results.append({
                'id': row.id, 'unit': row.unit_number,
                'company_id': row.company_id if managed else None,
                'company': company_short_name(row.company.name) if row.company_id else '',
                'driver': row.driver_name,
            })
    return JsonResponse({'results': results})


# ------------------------------------------------------------------ cards


@checked
@require_POST
@transaction.atomic
def card_create(request):
    data = _body(request)
    target = _live_list(data.get('list_id'))
    if target is None:
        return _gone('list')
    card = Card(board_list=target, created_by=request.user)
    error = _fill(card, data)
    if error:
        return _refuse(error)
    destination = rules.route_list(target, card.vehicle)
    card.board_list = destination
    card.position = rules.new_position(destination)
    rules.apply_timestamps(card, destination)
    card.save()
    rules.log(card, request.user, Activity.CREATED, list=destination.title)
    _open_case(card, request.user)
    return _answer(card)


# What a card's window changes; a save that changes none of it is no edit.
EDIT_FIELDS = ('vehicle', 'unit', 'truck_id', 'trailer_id', 'company_id', 'company_other', 'driver', 'issue',
               'priority')


@checked
@require_POST
@transaction.atomic
def card_update(request, pk):
    card = Card.objects.on_board().select_related('board_list', 'company', 'case__parent_case').filter(pk=pk).first()
    if card is None:
        return _gone()
    data = _body(request)
    before = [getattr(card, name) for name in EDIT_FIELDS]
    error = _fill(card, data)
    if error:
        return _refuse(error)
    # A save that only moves the card is a move, not an edit, in its timeline.
    edited = before != [getattr(card, name) for name in EDIT_FIELDS]

    previous = card.board_list
    target = previous
    if data.get('list_id') and str(data['list_id']) != str(previous.id):
        target = _live_list(data['list_id'])
        if target is None:
            return _gone('list')
    # A truck turned into a trailer while in Ready Trucks would be stranded,
    # so the destination is corrected on every save too.
    destination = rules.route_list(target, card.vehicle)
    moved = destination.id != previous.id
    if moved:
        card.board_list = destination
        card.position = rules.top_position(destination.id)
        rules.apply_timestamps(card, destination)
    card.save()
    if edited:
        rules.log(card, request.user, Activity.UPDATED)
    if moved:
        rules.log(card, request.user, Activity.MOVED, **{'from': previous.title, 'to': destination.title})
    _tell_case(card, request.user, moved)
    return _answer(card)


@checked
@require_POST
@transaction.atomic
def card_move(request, pk):
    card = Card.objects.on_board().select_related('board_list', 'company', 'case__parent_case').filter(pk=pk).first()
    if card is None:
        return _gone()
    data = _body(request)
    target = _live_list(data.get('list_id'))
    if target is None:
        return _gone('list')
    destination = rules.route_list(target, card.vehicle)
    redirected = destination.id != target.id
    try:
        index = 0 if redirected else (None if data.get('index') is None else int(data['index']))
    except (TypeError, ValueError):
        index = None

    previous = card.board_list
    card.board_list = destination
    card.position = rules.position_between(destination.id, index, exclude_id=card.id)
    moved = destination.id != previous.id
    if moved:
        rules.apply_timestamps(card, destination)
        rules.log(card, request.user, Activity.MOVED, **{'from': previous.title, 'to': destination.title})
    card.save()
    if moved:
        _tell_case(card, request.user, True)
    return _answer(card, redirected=redirected)


@checked
@require_POST
@transaction.atomic
def card_archive(request, pk):
    """Admin only (access/boards.py). The card leaves the board for the
    archive; its row and its trail are kept, and it can be put back."""
    card = Card.objects.filter(deleted_at__isnull=True, pk=pk).first()
    if card is None:
        return _gone()
    card.deleted_at = timezone.now()
    card.deleted_by = request.user
    card.save(update_fields=['deleted_at', 'deleted_by', 'updated_at'])
    rules.log(card, request.user, Activity.ARCHIVED)
    return _answer()


@checked
@require_POST
@transaction.atomic
def card_restore(request, pk):
    """Admin only (access/boards.py). An archived card goes back on the
    board: to the top of the list it left (the first list, if that list is
    gone), still routed by its vehicle."""
    card = Card.objects.select_related('board_list').filter(deleted_at__isnull=False, pk=pk).first()
    if card is None:
        return _gone()
    home = card.board_list if not card.board_list.is_archived else rules.arrival_list()
    if home is None:
        return _gone('list')
    target = rules.route_list(home, card.vehicle)
    card.board_list = target
    card.position = rules.top_position(target.id)
    card.deleted_at = None
    card.deleted_by = None
    if target.is_ready:
        # its two weeks in Ready count again from now, or it would be
        # archived straight back
        card.completed_at = timezone.now()
        card.left_ready_at = None
    else:
        card.completed_at = None
    card.save()
    rules.log(card, request.user, Activity.RESTORED, list=target.title)
    return _answer(card)


@checked
@require_safe
def archive(request):
    """The Archive window's rows, for anyone who opens the board."""
    try:
        limit = int(request.GET.get('n') or 0)
    except ValueError:
        limit = 0
    return JsonResponse(dict(rules.archived(request.GET.get('q') or '', limit, request.GET.get('part') or ''),
                             ok=True))


VERB_TEXT = {
    Activity.CREATED: 'Created',
    Activity.UPDATED: 'Edited',
    Activity.MOVED: 'Moved',
    Activity.DELETED: 'Archived',
    Activity.ARCHIVED: 'Archived',
    Activity.RESTORED: 'Put back on the board',
}


@checked
@require_safe
def card_activity(request, pk):
    """A card's way across the board, oldest first, for the bottom of its
    window: who opened it and when, each list it went to, archiving and
    putting back. Edits are summed up in one last line (how many, the latest
    one), so they do not hide the way. No case number: the board names none."""
    card = Card.objects.filter(pk=pk).first()          # an archived card's trail opens too
    if card is None:
        return _gone()
    items = list(card.activities.select_related('actor').order_by('-created_at', '-id')[:200])
    items.reverse()
    rows, edits = [], []
    for item in items:
        detail = item.detail or {}
        who, at = rules.person(item.actor), item.created_at
        if item.verb == Activity.UPDATED and not detail.get('trello'):
            edits.append(item)
            continue
        text = VERB_TEXT.get(item.verb, item.verb)
        if detail.get('trello'):
            # the trail of a card brought from the old Trello board (import_trello)
            who = who or 'Trello'
            if item.verb == Activity.CREATED:
                text = f"Brought from Trello into {detail.get('list', '')}"
                at = card.created_at                   # the day it was made on Trello
            else:
                text = {Activity.MOVED: f"Moved on Trello: {detail.get('from', '')} → {detail.get('to', '')}",
                        Activity.DELETED: 'Taken off the board: no longer on Trello'}.get(item.verb, 'Changed on Trello')
        elif item.verb == Activity.MOVED and detail.get('to'):
            text = f"Moved: {detail.get('from', '')} → {detail['to']}"
        elif item.verb == Activity.CREATED and detail.get('list'):
            text = f"Created in {detail['list']}"
            if detail.get('case'):
                text += ' from Trucks > Maintenance'
        elif item.verb == Activity.DELETED and detail.get('why'):
            text = f"Taken off the board: {detail['why']}"
        elif item.verb == Activity.ARCHIVED and detail.get('days'):
            text = f"Archived by itself: {detail['days']} days in Ready"
        elif item.verb == Activity.RESTORED and detail.get('list'):
            text = f"Put back into {detail['list']}"
        rows.append({'kind': item.verb, 'text': text, 'who': who, 'at': rules.full(at)})
    if edits:
        last = edits[-1]
        rows.append({'kind': 'edits',
                     'text': 'Edited once' if len(edits) == 1 else f'Edited {len(edits)} times',
                     'who': rules.person(last.actor),
                     'at': ('last ' if len(edits) > 1 else '') + rules.full(last.created_at)})
    return JsonResponse({'ok': True, 'rows': rows})


# ------------------------------------------------------------------ lists


def _list_fields(data):
    title = _text(data, 'title', 80)
    if not title:
        return None, None, 'Enter a list name.'
    kind = data.get('kind') or BoardList.KIND_ACTIVE
    if kind not in BoardList.KINDS:
        return None, None, 'Unknown behaviour.'
    return title, kind, None


def _list_looks(row, data):
    """The colour and the sticker of a list: only the board's own, or none."""
    if 'color' in data:
        row.color = data['color'] if data['color'] in BoardList.COLORS else ''
    if 'sticker' in data:
        row.sticker = data['sticker'] if data['sticker'] in BoardList.STICKERS else ''


@checked
@require_POST
@transaction.atomic
def list_create(request):
    title, kind, error = _list_fields(_body(request))
    if error:
        return _refuse(error)
    data = _body(request)
    last = rules.live_lists().last()
    row = BoardList(title=title, kind=kind, position=(last.position + 1.0) if last else 1.0)
    _list_looks(row, data)
    row.save()
    rules.reorder_lists()
    return _answer()


@checked
@require_POST
@transaction.atomic
def list_update(request, pk):
    row = _live_list(pk)
    if row is None:
        return _gone('list')
    data = _body(request)
    data.setdefault('kind', row.kind)
    title, kind, error = _list_fields(data)
    if error:
        return _refuse(error)
    kind_changed = kind != row.kind
    row.title, row.kind = title, kind
    _list_looks(row, data)
    if kind_changed:
        # It joins its new group at the end, after the lists already there.
        row.position = rules.live_lists().last().position + 1.0
    row.save(update_fields=['title', 'kind', 'color', 'sticker', 'position', 'updated_at'])
    if kind_changed:
        # The column changed meaning under its cards, so their clocks follow.
        # moved_at is left alone: nobody moved anything.
        for card in Card.objects.on_board().filter(board_list=row):
            rules.apply_timestamps(card, row, touch=False)
            card.save(update_fields=['completed_at', 'left_ready_at', 'started_at', 'updated_at'])
        rules.reorder_lists()
    return _answer()


@checked
@require_POST
@transaction.atomic
def list_delete(request, pk):
    """A superadmin only: admin only in access/boards.py, and of the admins
    only the site's superadmins (he decided, 12/01)."""
    if not guard.has_full_access(request.user):
        return _refuse('Only a superadmin deletes a list.', 403)
    row = _live_list(pk)
    if row is None:
        return _gone('list')
    # Deleting a column would hide its cards with it, so it must be empty first.
    left = Card.objects.on_board().filter(board_list=row).count()
    if left:
        return _refuse(f'Move or archive its {left} card(s) first.')
    if rules.live_lists().count() <= 1:
        return _refuse('Keep at least one list.')
    row.is_archived = True
    row.save(update_fields=['is_archived', 'updated_at'])
    return _answer()


# ------------------------------------------------------------------ Excel


def _workbook(title, headers, rows, widths, wrap_column):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    book = Workbook()
    sheet = book.active
    sheet.title = (''.join(ch for ch in title if ch not in '[]:*?/\\')[:31]).strip() or 'Export'
    sheet.append(headers)
    fill = PatternFill('solid', fgColor='1F3A5F')
    for column in range(1, len(headers) + 1):
        cell = sheet.cell(row=1, column=column)
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = fill
        cell.alignment = Alignment(vertical='center')
    sheet.freeze_panes = 'A2'
    for row in rows:
        # A cell that starts like a formula is written as plain text.
        sheet.append([("'" + value) if isinstance(value, str) and value[:1] in '=+-@' else value
                      for value in row])
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    for cell in sheet[get_column_letter(wrap_column)][1:]:
        cell.alignment = Alignment(wrap_text=True, vertical='top')
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _download(content, name):
    slug = ''.join(ch if ch.isalnum() else '-' for ch in name).strip('-').lower() or 'list'
    response = HttpResponse(
        content, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = f'attachment; filename="{slug}-{timezone.localdate():%m-%d-%Y}.xlsx"'
    return response


@checked
@require_safe
def list_export(request, pk):
    """One column of the board as an .xlsx workbook: all its cards, not
    only the ones the page is showing."""
    row = _live_list(pk)
    if row is None:
        return _gone('list')
    cards = (Card.objects.on_board().filter(board_list=row)
             .select_related('company').order_by('position', '-created_at')[:5000])
    rows = [[c.unit, c.get_vehicle_display(), c.company_name, c.driver, c.issue,
             rules.full(c.created_at), rules.full(c.completed_at)] for c in cards]
    content = _workbook(row.title, ['Unit', 'Vehicle', 'Company', 'Driver', 'Issue', 'Created', 'Ready'],
                        rows, [14, 10, 14, 22, 62, 18, 18], 5)
    return _download(content, row.title)
