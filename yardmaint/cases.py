"""The tie between a card and a Trucks > Maintenance case (trucks.MaintenanceRecord).

    Maintenance -> the board
        A case whose Shop Name is "Yard" opens its card here, in the list
        that matches the case's status. Saving the case again copies its
        unit, vehicle, company, driver, issue and Urgent mark onto the card.
        A case whose shop is changed to another one takes its card off.

    the board -> Maintenance
        Editing a tied card writes the same fields back to the case. Moving
        it changes the case's status (status_for):
            the arrival list ("In Yard")        -> Pending
            another working list ("In Progress") -> Shop
            a Ready list                         -> Waiting docs, with a note
                                                    on the case asking staff
                                                    to check it
            an On hold list                      -> no change
        A Closed case is never changed from the board.

    a new card -> a new case
        A card added on the board opens its own case in Maintenance, at the
        Yard (open_case), so the work is seen on that board too, where the
        case is marked TRELLO. Cards brought from the old Trello board and
        cards put back from the archive open none.

The two directions call each other's save, so each one runs with `_busy`
set and the other returns at once: nothing goes round in a circle.
"""
import contextvars
import logging
from contextlib import contextmanager

from django.utils import timezone

from . import board as rules
from .models import Activity, BoardList, Card

log = logging.getLogger(__name__)

YARD = 'yard'
READY_NOTE = ('Yard Repair: the unit is Ready in the yard. '
              'Check this case and set its status.')

_busy = contextvars.ContextVar('yardmaint_case_sync', default=False)


@contextmanager
def _syncing():
    token = _busy.set(True)
    try:
        yield
    finally:
        _busy.reset(token)


def is_yard(case):
    """The case's shop is the company's own yard."""
    return ' '.join((case.shop_name or '').split()).lower() == YARD


def _vehicle(case):
    return Card.VEHICLE_TRAILER if case.equipment_type == 'trailer' else Card.VEHICLE_TRUCK


def _unit_link(vehicle, unit):
    """(truck, trailer): the unit on the Trucks or the Trailers list, when
    exactly one there has this number."""
    from core.models import Trailer
    from trucks.models import Vehicle
    if not unit:
        return None, None
    if vehicle == Card.VEHICLE_TRAILER:
        found = list(Trailer.objects.filter(trailer_number__iexact=unit)[:2])
        return None, (found[0] if len(found) == 1 else None)
    found = list(Vehicle.objects.filter(unit_number__iexact=unit)
                 .exclude(status=Vehicle.Status.INACTIVE)[:2])
    return (found[0] if len(found) == 1 else None), None


def _copy_to_card(card, case):
    """Put the case's fields on the card. Returns True when something changed."""
    vehicle = _vehicle(case)
    unit = ' '.join((case.unit_raw or '').split())[:40]
    truck, trailer = _unit_link(vehicle, unit)
    wanted = {
        'vehicle': vehicle,
        'unit': unit,
        'truck': truck,
        'trailer': trailer,
        'company': case.company,
        'company_other': '' if case.company_id else ' '.join((case.company_raw or '').split())[:120],
        'driver': ' '.join((case.driver or '').split())[:200],
        'issue': (case.issue or '').strip()[:4000],
        'priority': Card.PRIORITY_URGENT if case.priority == 'urgent' else Card.PRIORITY_NORMAL,
    }
    changed = False
    for field, value in wanted.items():
        if getattr(card, field) != value:
            setattr(card, field, value)
            changed = True
    return changed


def _first_list(case):
    """The list a case's new card opens in, by the case's status."""
    vehicle = _vehicle(case)
    if case.status in ('ready', 'waiting_docs'):
        return ready_or_arrival(vehicle)
    if case.status == 'shop':
        return rules.working_list()
    return rules.arrival_list()


def ready_or_arrival(vehicle):
    return rules.ready_list(vehicle) or rules.arrival_list()


def case_saved(case, user=None):
    """A Maintenance case was saved (post_save, yardmaint/apps.py)."""
    if _busy.get():
        return
    # The newest card of this case, a deleted one included: a card an admin
    # deleted on the board is not opened again by the next save of its case.
    card = Card.objects.filter(case=case).select_related('board_list').order_by('-id').first()

    if not is_yard(case):
        if card is not None and card.deleted_at is None:
            # The unit goes to another shop: the card leaves the board and
            # lets go of the case, so "Yard" picked again opens a new one.
            card.deleted_at = timezone.now()
            card.deleted_by = user if getattr(user, 'is_authenticated', False) else None
            card.case = None
            card.save(update_fields=['deleted_at', 'deleted_by', 'case', 'updated_at'])
            rules.log(card, user, Activity.DELETED, case=case.display_case_number,
                      why='the case went to another shop')
        return

    with _syncing():
        if card is None:
            if case.status == 'closed':
                return
            target = _first_list(case)
            if target is None:
                return
            card = Card(case=case, created_by=user if getattr(user, 'is_authenticated', False) else None)
            _copy_to_card(card, case)
            destination = rules.route_list(target, card.vehicle)
            card.board_list = destination
            card.position = rules.new_position(destination)
            rules.apply_timestamps(card, destination)
            card.save()
            rules.log(card, user, Activity.CREATED, list=destination.title, case=case.display_case_number)
        elif card.deleted_at is None and _copy_to_card(card, case):
            # A trailer that was typed in as a truck moves to its own Ready lane.
            destination = rules.route_list(card.board_list, card.vehicle)
            if destination.id != card.board_list_id:
                card.board_list = destination
                card.position = rules.top_position(destination.id)
                rules.apply_timestamps(card, destination)
            card.save()
            rules.log(card, user, Activity.UPDATED, case=case.display_case_number)


def status_for(board_list):
    """The status a case takes when its card stands in this list; None = leave it."""
    if board_list.is_ready:
        return 'waiting_docs'
    if board_list.kind != BoardList.KIND_ACTIVE:
        return None
    arrival = rules.arrival_list()
    return 'pending' if arrival is not None and arrival.id == board_list.id else 'shop'


def _copy_to_case(case, card):
    """Put the card's fields on the case."""
    from trucks.models import Company

    case.unit_raw = card.unit
    case.driver = card.driver
    case.issue = card.issue
    # A case knows a third kind (car) that the board does not: it is kept
    # unless the card says trailer.
    if card.vehicle == Card.VEHICLE_TRAILER:
        case.equipment_type = 'trailer'
    elif case.equipment_type in ('trailer', ''):
        case.equipment_type = 'truck'
    if card.company_id:
        case.company = card.company
        case.company_raw = card.company.name
    else:
        case.company_raw = card.company_other
        case.company = (Company.objects.filter(name__iexact=card.company_other).first()
                        if card.company_other else None)
    # "Follow" is Maintenance's own mark and stays; only Urgent travels.
    if card.priority == Card.PRIORITY_URGENT:
        case.priority = 'urgent'
    elif case.priority == 'urgent':
        case.priority = ''


def open_case(card, user):
    """A card just added on the board opens its case in Trucks > Maintenance:
    at the Yard, with the status its list means. Returns the case, or None
    for a card that has one already."""
    if card.case_id is not None or card.deleted_at is not None or _busy.get():
        return None
    from trucks.models import MaintenanceRecord
    from trucks.views.shops import YARD as YARD_NAME, YARD_ADDRESS, YARD_PHONE

    case = MaintenanceRecord(
        shop_name=YARD_NAME, shop_address=YARD_ADDRESS, shop_phone=YARD_PHONE,
        status=status_for(card.board_list) or 'pending',
        drop_date=timezone.localdate(),             # the unit is in the yard today
        # as text, like every case: the name of who opened it at the time
        created_by=(rules.person(user) or 'Yard Repair')[:100],
    )
    _copy_to_case(case, card)
    with _syncing():                                 # the case must not open a second card
        case.save()
    card.case = case
    card.opened_case = True
    card.save(update_fields=['case', 'opened_case', 'updated_at'])
    return case


def card_saved(card, user, moved):
    """A tied card was edited or moved on the board: the case follows."""
    if card.case_id is None or _busy.get():
        return
    from trucks.models import MaintenanceNote, MaintenanceRecord

    case = MaintenanceRecord.objects.filter(pk=card.case_id).first()
    if case is None:
        return
    _copy_to_case(case, card)

    became_ready = False
    if moved and case.status != 'closed':
        status = status_for(card.board_list)
        if status and status != case.status:
            became_ready = status == 'waiting_docs'
            case.status = status

    with _syncing():
        case.save()
        if became_ready:
            MaintenanceNote.objects.create(record=case, column='general', text=READY_NOTE,
                                           author=rules.person(user) or 'Yard Repair')
