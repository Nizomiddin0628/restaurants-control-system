"""The rules of the Yard Repair board, kept apart from the views:
where a card goes, which clocks move with it, and what the page is sent.
"""
from datetime import timedelta

from django.core.cache import cache
from django.db.models import Count, F, Max, Q
from django.utils import timezone

from .models import Activity, BoardList, Card

# Columns always read left to right as work flows: active bays first, then
# the finished lanes, then anything parked.
GROUP_ORDER = {
    BoardList.KIND_ACTIVE: 1,
    BoardList.KIND_READY_TRUCKS: 2,
    BoardList.KIND_READY_TRAILERS: 3,
    BoardList.KIND_READY: 4,
    BoardList.KIND_ON_HOLD: 5,
}

# A Ready list keeps every finished card, so it only grows. The page is sent
# its newest READY_PAGE cards; "Show more" asks for READY_PAGE more each time,
# up to MOST. The list's count always says how many it really holds, and the
# search looks through all of them, on the server.
READY_PAGE = 30
MOST = 600

# A finished card stays in its Ready list this many days, then the board
# archives it by itself. The archive is looked through in its own window.
READY_DAYS = 14

# The lists a new database starts with (migration 0002).
DEFAULT_LISTS = [
    (BoardList.KIND_ACTIVE, 'In Yard'),
    (BoardList.KIND_ACTIVE, 'In Progress'),
    (BoardList.KIND_READY_TRUCKS, 'Ready Trucks'),
    (BoardList.KIND_READY_TRAILERS, 'Ready Trailers'),
    (BoardList.KIND_ON_HOLD, 'On Hold / Outside Shop'),
]


def short(moment):
    """A time on a card: 12/01 09:40 (US order, the site's own time zone)."""
    return timezone.localtime(moment).strftime('%m/%d %H:%M') if moment else ''


def full(moment):
    """A time in a card's trail and in Excel: 12/01/2026 09:40."""
    return timezone.localtime(moment).strftime('%m/%d/%Y %H:%M') if moment else ''


def person(user):
    if user is None:
        return ''
    return (user.get_full_name() or '').strip() or user.email


def live_lists():
    return BoardList.objects.filter(is_archived=False).order_by('position', 'id')


def version():
    """A cheap fingerprint of the board, for polling: two small counts.

    The newest change and the number of rows, of the cards and of the lists,
    catch every edit, move, create, delete and renamed list without sending
    the board every few seconds.
    """
    cards = Card.objects.on_board().aggregate(n=Count('id'), last=Max('updated_at'))
    lists = BoardList.objects.filter(is_archived=False).aggregate(n=Count('id'), last=Max('updated_at'))
    stamp = lambda moment: '%.6f' % moment.timestamp() if moment else '0'      # noqa: E731
    return f"{cards['n']}-{stamp(cards['last'])}-{lists['n']}-{stamp(lists['last'])}"


def card_dict(card):
    """One card as the page gets it. Kept in one place so the script never guesses."""
    return {
        'id': card.id,
        'list_id': card.board_list_id,
        'vehicle': card.vehicle,
        'unit': card.unit,
        'truck_id': card.truck_id,
        'trailer_id': card.trailer_id,
        'company': card.company_name,
        'company_id': card.company_id,
        'company_other': card.company_other,
        'driver': card.driver,
        'issue': card.issue,
        'priority': card.priority,
        'tone': card.tone,
        # Formatted here, so every browser shows the site's own time zone.
        'when': short(card.stamp),
        'since': int(card.stamp.timestamp()),
        'reopened': short(card.left_ready_at),
        'by': person(card.created_by),
        # The Maintenance case the card is tied to: its number, or ''.
        'case': card.case.display_case_number if card.case_id else '',
        # Changes with every save: the page redraws only cards whose rev moved.
        'rev': '%.6f' % card.updated_at.timestamp(),
    }


CHIPS = ('truck', 'trailer', 'urgent')


def matching(cards, term='', chip=''):
    """The cards the search box and the filter chips ask for."""
    if chip in (Card.VEHICLE_TRUCK, Card.VEHICLE_TRAILER):
        cards = cards.filter(vehicle=chip)
    elif chip == 'urgent':
        cards = cards.filter(priority=Card.PRIORITY_URGENT)
    term = ' '.join((term or '').split())[:60]
    if term:
        # A card shows its company by the short label (OSC, UGG), which is
        # not part of the company's stored name, so the labels are matched too.
        labelled = [pk for pk, label in companies() if term.lower() in label.lower()]
        cards = cards.filter(Q(unit__icontains=term) | Q(driver__icontains=term) | Q(issue__icontains=term)
                             | Q(company_other__icontains=term) | Q(company__name__icontains=term)
                             | Q(company_id__in=labelled))
    return cards


def read_limits(text):
    """'12:60,13:90' -> {12: 60, 13: 90}: how many cards of which Ready list
    a screen asked for with "Show more". Anything else in it is ignored."""
    limits = {}
    for part in (text or '').split(',')[:20]:
        key, _, value = part.partition(':')
        if key.isdigit() and value.isdigit():
            limits[int(key)] = int(value)
    return limits


def payload(limits=None, term='', chip=''):
    """The board as a page gets it: its version and every list with its cards.

    A list that is not Ready sends all its cards (they are the work in hand,
    and few). A Ready list sends its newest READY_PAGE, or as many as the
    screen asked for in `limits`, and says whether it holds more. `total` is
    what the list really holds, whatever is searched for.
    """
    limits = limits or {}
    lists = list(live_lists())
    totals = dict(Card.objects.on_board().values_list('board_list_id').annotate(n=Count('id')))
    found = (matching(Card.objects.on_board(), term, chip)
             .select_related('board_list', 'company', 'created_by', 'case__parent_case')
             .order_by('position', '-created_at'))
    cards, more = {}, {}
    for card in found.filter(board_list__in=[row.id for row in lists if not row.is_ready]):
        cards.setdefault(card.board_list_id, []).append(card_dict(card))
    for row in lists:
        if not row.is_ready:
            continue
        want = min(max(limits.get(row.id, READY_PAGE), READY_PAGE), MOST)
        rows = list(found.filter(board_list=row.id)[:want + 1])
        more[row.id] = len(rows) > want
        cards[row.id] = [card_dict(card) for card in rows[:want]]
    return {
        'version': version(),
        'archived': Card.objects.filter(deleted_at__isnull=False).count(),
        'lists': [{'id': row.id, 'title': row.title, 'kind': row.kind, 'ready': row.is_ready,
                   'color': row.color, 'sticker': row.sticker,
                   'total': totals.get(row.id, 0), 'more': more.get(row.id, False),
                   'cards': cards.get(row.id, [])} for row in lists],
    }


# ---- the archive -----------------------------------------------------------

def archive_old_ready(now=None):
    """Archive the cards that have stood in a Ready list for READY_DAYS.
    Returns how many. Two writes whatever the number: the cards, their trail."""
    now = now or timezone.now()
    ids = list(Card.objects.on_board()
               .filter(board_list__kind__in=BoardList.READY_KINDS, completed_at__lt=now - timedelta(days=READY_DAYS))
               .values_list('id', flat=True)[:5000])
    for start in range(0, len(ids), 500):
        part = ids[start:start + 500]
        Card.objects.filter(id__in=part).update(deleted_at=now, deleted_by=None, updated_at=now)
        Activity.objects.bulk_create([Activity(card_id=pk, verb=Activity.ARCHIVED, detail={'days': READY_DAYS})
                                      for pk in part])
    return len(ids)


def tidy():
    """Called when the board is opened or asked for: the old Ready cards go
    to the archive, at most once in ten minutes for the whole site."""
    if cache.add('yardmaint:tidy', 1, 600):
        archive_old_ready()


# The parts of the Archive window. A card the board archived by itself after
# its two weeks in Ready is a finished job, kept under its kind; a card a
# person took off the board (or whose case left the yard) is under Deleted.
ARCHIVE_PARTS = ('trucks', 'trailers', 'deleted')
_FINISHED = Q(deleted_by__isnull=True, completed_at__isnull=False)
_PART = {
    'trucks': _FINISHED & Q(vehicle=Card.VEHICLE_TRUCK),
    'trailers': _FINISHED & Q(vehicle=Card.VEHICLE_TRAILER),
    'deleted': ~_FINISHED,
}


def archived(term='', limit=READY_PAGE, part='trucks'):
    """The Archive window: one of its parts, the last archived first and,
    among cards archived together, the last finished first. `counts` says
    how many cards each part holds (of those the search finds)."""
    part = part if part in ARCHIVE_PARTS else ARCHIVE_PARTS[0]
    limit = min(max(int(limit or READY_PAGE), READY_PAGE), MOST)
    found = matching(Card.objects.filter(deleted_at__isnull=False), term)
    counts = found.aggregate(**{name: Count('id', filter=test) for name, test in _PART.items()})
    rows = list(found.filter(_PART[part])
                .select_related('board_list', 'company', 'created_by', 'deleted_by', 'case__parent_case')
                .order_by('-deleted_at', F('completed_at').desc(nulls_last=True), '-id')[:limit + 1])
    out = []
    for card in rows[:limit]:
        row = card_dict(card)
        row.update(list=card.board_list.title, ready=full(card.completed_at), made=full(card.created_at),
                   archived=full(card.deleted_at), archived_by=person(card.deleted_by) or 'by itself')
        out.append(row)
    return {'rows': out, 'more': len(rows) > limit, 'part': part, 'counts': counts,
            'total': Card.objects.filter(deleted_at__isnull=False).count()}


def arrival_list():
    """Where new work arrives: the first working list ("In Yard"), or the
    first list of all on a board that has no working list left."""
    rows = list(live_lists())
    for row in rows:
        if row.kind == BoardList.KIND_ACTIVE:
            return row
    return rows[0] if rows else None


def working_list():
    """Where work is being done: the working list after the arrival one
    ("In Progress"), or the arrival list itself on a board with only one."""
    active = [row for row in live_lists() if row.kind == BoardList.KIND_ACTIVE]
    if len(active) > 1:
        return active[1]
    return arrival_list()


def ready_list(vehicle):
    """The Ready list a finished truck or trailer belongs to, or None."""
    for row in live_lists():
        if row.is_ready:
            return route_list(row, vehicle)
    return None


def reorder_lists():
    """Re-space every column so its kind decides the group it stands in. The
    order inside a group is kept, so renaming or adding a list never shuffles
    the columns a mechanic already knows."""
    rows = sorted(live_lists(), key=lambda r: (GROUP_ORDER.get(r.kind, 9), r.position, r.id))
    for index, row in enumerate(rows, start=1):
        if row.position != index:
            row.position = index
            row.save(update_fields=['position', 'updated_at'])


def route_list(target, vehicle):
    """The Ready column that matches the card's vehicle.

    A trailer dropped on Ready Trucks would stand in the wrong column, so the
    server corrects the destination instead of trusting the browser. A plain
    Ready lane takes whatever it is given.
    """
    if not target.routes_by_vehicle:
        return target
    wanted = (BoardList.KIND_READY_TRAILERS if vehicle == Card.VEHICLE_TRAILER
              else BoardList.KIND_READY_TRUCKS)
    if target.kind == wanted:
        return target
    return live_lists().filter(kind=wanted).first() or target


def apply_timestamps(card, destination, touch=True):
    """Keep the card's clocks in step with the column it now stands in.

    `touch` is False when a save only edits fields or the column changed its
    kind, so correcting a typo never makes a card look freshly moved.
    """
    now = timezone.now()
    was_ready = card.completed_at is not None
    if destination.is_ready:
        if card.completed_at is None:
            card.completed_at = now
        # Back in a Ready column: the reopened mark has served its purpose.
        card.left_ready_at = None
    else:
        if was_ready:
            card.left_ready_at = now
        card.completed_at = None
    if destination.kind == BoardList.KIND_ACTIVE and card.started_at is None:
        card.started_at = now
    if touch:
        card.moved_at = now


def top_position(list_id):
    """The position that puts a card above everything in the column."""
    first = Card.objects.on_board().filter(board_list_id=list_id).order_by('position').first()
    return (first.position - 1.0) if first else 1.0


def new_position(board_list):
    """Where a new card goes: the end of its list, as on Trello. A Ready
    list is the exception: it shows its newest on top (and the older ones
    behind "Show more"), so a card finished just now goes there."""
    if board_list.is_ready:
        return top_position(board_list.id)
    last = (Card.objects.on_board().filter(board_list_id=board_list.id)
            .order_by('-position').values_list('position', flat=True).first())
    return 1.0 if last is None else last + 1.0


def position_between(list_id, index, exclude_id=None):
    """The slot for dropping a card at `index` in a column: the average of its
    two neighbours, so only the moved row is written. Reads those two rows
    only, however long a Ready list has grown."""
    rows = Card.objects.on_board().filter(board_list_id=list_id)
    if exclude_id:
        rows = rows.exclude(pk=exclude_id)
    places = rows.order_by('position', '-created_at').values_list('position', flat=True)
    if index is not None and index <= 0:
        first = places.first()
        return 1.0 if first is None else first - 1.0
    pair = [] if index is None else list(places[index - 1:index + 1])
    if len(pair) == 2:
        return (pair[0] + pair[1]) / 2.0
    # past the last card (or no index given): the end of the list
    last = rows.order_by('-position', 'created_at').values_list('position', flat=True).first()
    return 1.0 if last is None else last + 1.0


def log(card, user, verb, **detail):
    Activity.objects.create(card=card, actor=user if getattr(user, 'is_authenticated', False) else None,
                            verb=verb, detail=detail)


def companies():
    """Every company of the site (Trucks > Companies) as (id, short name), in
    the order the Trucks board uses: what a card's company is searched by."""
    from trucks.models import Company
    from trucks.normalize import company_short_name, company_sort_key
    rows = sorted(Company.objects.filter(is_managed=True, is_active=True),
                  key=lambda row: company_sort_key(row.name))
    return [(row.id, company_short_name(row.name)) for row in rows]


def form_companies():
    """The companies the card window offers: the fleet's own nine, the ones
    with a short label (Munisa ... UGG), each label once. Any other company
    is typed in under "Other"."""
    from trucks.normalize import COMPANY_SHORT_NAMES
    from trucks.models import Company
    from trucks.normalize import company_sort_key
    rows = sorted(Company.objects.filter(is_managed=True, is_active=True, name__in=list(COMPANY_SHORT_NAMES)),
                  key=lambda row: (company_sort_key(row.name), row.id))
    seen, out = set(), []
    for row in rows:
        label = COMPANY_SHORT_NAMES[row.name]
        if label not in seen:
            seen.add(label)
            out.append((row.id, label))
    return out


def match_company(name):
    """The site company a name written on another board means, or None:
    by its full name or by its short label, letter case aside. Failing
    both, by the first words of its full name, when only one company
    starts so ("UMT" alone is the label UMT, never UMT Brokerage)."""
    from trucks.models import Company
    from trucks.normalize import company_short_name
    wanted = ' '.join((name or '').lower().split())
    if not wanted:
        return None
    rows = list(Company.objects.filter(is_managed=True, is_active=True).order_by('id'))
    starts = []
    for row in rows:
        full_name = ' '.join(row.name.lower().split())
        if wanted in (full_name, company_short_name(row.name).lower()):
            return row
        if full_name.startswith(wanted + ' '):
            starts.append(row)
    return starts[0] if len(starts) == 1 else None
