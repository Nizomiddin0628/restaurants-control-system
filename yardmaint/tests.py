"""
Yard Repair: who may do what, and the rules of the board.

    python manage.py test yardmaint --settings=core.tests.settings

The access rules are in access/boards.py (the 'yardmaint' entry): a viewer
only looks, staff do everything but delete, an admin does everything.
"""
import datetime
import io
import json

from django.core.cache import cache
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from access import boards
from access.boards import ADMIN, STAFF, VIEWER
from access.tests import department_of, departments, give, make_user
from core.models import Trailer, UserCompany
from trucks.models import Company, Vehicle

from . import board as rules
from .models import Activity, BoardList, Card
from .urls import urlpatterns

YARD = boards.get('yardmaint')
XHR = {'HTTP_X_REQUESTED_WITH': 'XMLHttpRequest'}
PAGES = ['board']


def url_of(pattern, pk=1):
    kwargs = {name: pk for name in pattern.pattern.converters}
    return reverse(f'yardmaint:{pattern.name}', kwargs=kwargs)


def client_for(user):
    c = Client()
    c.raise_request_exception = False
    c.force_login(user)
    return c


class _Base(TestCase):
    def setUp(self):
        cache.clear()
        self.outsider = make_user('none@t.test')
        self.viewer = give(make_user('viewer@t.test'), 'yardmaint', VIEWER)
        self.staff = give(make_user('staff@t.test'), 'yardmaint', STAFF)
        self.admin = give(make_user('admin@t.test'), 'yardmaint', ADMIN)
        self.superadmin = make_user('super@t.test', role='superadmin')
        # The five lists the migration starts the board with.
        self.in_yard, self.in_progress, self.ready_trucks, self.ready_trailers, self.on_hold = \
            BoardList.objects.order_by('position')
        self.munisa = Company.objects.create(name='MUNISA TRANS INC', is_managed=True)
        self.umt = Company.objects.create(name='UMT GLOBAL LOGISTICS LLC', is_managed=True)
        self.old = Company.objects.create(name='OLD CARRIER LLC', is_managed=False)
        self.truck = Vehicle.objects.create(unit_number='1042', company=self.munisa, driver_name='RAY OKAFOR',
                                            status=Vehicle.Status.ENROUTE)
        self.trailer = Trailer.objects.create(
            trailer_number='53118', trailer_type='van', status='available',
            user_company=UserCompany.objects.get_or_create(name='UMT')[0], driver_info='Ann Lee\n555-0100')
        self.card = self.make(unit='1042', issue='Brake chamber leaking')

    def make(self, board_list=None, **fields):
        fields.setdefault('position', rules.top_position((board_list or self.in_yard).id))
        return Card.objects.create(board_list=board_list or self.in_yard, created_by=self.staff, **fields)

    def post(self, user, name, pk=None, **data):
        url = reverse(f'yardmaint:{name}', args=[pk] if pk else [])
        return client_for(user).post(url, json.dumps(data), content_type='application/json', **XHR)

    def get(self, user, name, pk=None, **params):
        url = reverse(f'yardmaint:{name}', args=[pk] if pk else [])
        return client_for(user).get(url, params, **XHR)

    def new_card(self, user=None, **data):
        data.setdefault('list_id', self.in_yard.id)
        data.setdefault('unit', '2207')
        return self.post(user or self.staff, 'card_create', **data)


class EveryUrlTests(_Base):
    """Walks every address in yardmaint/urls.py, so a page added later is covered."""

    def test_signed_out_goes_to_login(self):
        c = Client()
        for p in urlpatterns:
            r = c.get(url_of(p, self.card.pk))
            self.assertEqual(r.status_code, 302, p.name)
            self.assertIn('/users/login', r['Location'], p.name)

    def test_signed_out_script_is_told_to_log_in(self):
        r = Client().post(reverse('yardmaint:card_create'), '{}', content_type='application/json', **XHR)
        self.assertEqual(r.status_code, 401)
        self.assertEqual(Card.objects.count(), 1)

    def test_no_line_is_refused_everywhere(self):
        c = client_for(self.outsider)
        for p in urlpatterns:
            self.assertEqual(c.get(url_of(p, self.card.pk)).status_code, 403, p.name)
            self.assertEqual(c.post(url_of(p, self.card.pk), **XHR).status_code, 403, p.name)
        r = c.get(reverse('yardmaint:board'))
        self.assertContains(r, 'no access to the Yard Repair board', status_code=403)

    def test_an_account_not_approved_yet_opens_nothing(self):
        waiting = give(make_user('wait@t.test', approved=False), 'yardmaint', ADMIN)
        self.assertEqual(self.get(waiting, 'state').status_code, 403)
        self.assertEqual(self.post(waiting, 'card_create', list_id=self.in_yard.id, unit='9').status_code, 403)

    def test_viewer_changes_nothing_anywhere(self):
        c = client_for(self.viewer)
        for p in urlpatterns:
            r = c.post(url_of(p, self.card.pk), '{}', content_type='application/json', **XHR)
            self.assertEqual(r.status_code, 403, p.name)
        self.assertIn('view only', self.post(self.viewer, 'card_create', list_id=self.in_yard.id, unit='9').json()['error'])
        self.card.refresh_from_db()
        self.assertEqual((Card.objects.count(), BoardList.objects.count(), Activity.objects.count()), (1, 5, 0))
        self.assertIsNone(self.card.deleted_at)

    def test_viewer_is_not_refused_when_opening(self):
        c = client_for(self.viewer)
        for p in urlpatterns:
            if p.name in YARD.admin_only or p.name in YARD.staff_only:
                continue
            self.assertNotEqual(c.get(url_of(p, self.card.pk), **XHR).status_code, 403, p.name)

    def test_viewer_does_not_use_the_unit_lookup(self):
        self.assertIn('unit_search', YARD.staff_only)
        self.assertEqual(self.get(self.viewer, 'unit_search', q='10').status_code, 403)
        self.assertEqual(self.get(self.staff, 'unit_search', q='10').status_code, 200)

    def test_staff_is_refused_only_on_delete(self):
        c = client_for(self.staff)
        for p in urlpatterns:
            for method in (c.get, c.post):
                r = method(url_of(p, self.card.pk), **XHR)
                if p.name in YARD.admin_only:
                    self.assertEqual(r.status_code, 403, p.name)
                    self.assertIn('Only a Yard Repair admin', r.json()['error'], p.name)
                else:
                    self.assertNotEqual(r.status_code, 403, p.name)
        self.card.refresh_from_db()
        self.assertIsNone(self.card.deleted_at)
        self.assertEqual(BoardList.objects.filter(is_archived=False).count(), 5)

    def test_admin_only_list_is_what_takes_something_off_the_board_or_puts_it_back(self):
        self.assertEqual(set(YARD.admin_only), {'card_archive', 'card_restore', 'list_delete'})
        # no address deletes a card any more
        self.assertNotIn('card_delete', {p.name for p in urlpatterns})

    def test_every_listed_name_is_a_real_address(self):
        names = {p.name for p in urlpatterns}
        for listed in (YARD.admin_only, YARD.staff_only, YARD.view_posts, YARD.public):
            self.assertLessEqual(set(listed), names)
        self.assertEqual(YARD.view_posts, frozenset())
        self.assertEqual(YARD.public, frozenset())

    def test_pages_open_for_each_level(self):
        for user in (self.viewer, self.staff, self.admin, self.superadmin):
            c = client_for(user)
            for name in PAGES:
                self.assertEqual(c.get(reverse(f'yardmaint:{name}')).status_code, 200, (user.email, name))

    def test_no_view_runs_unless_the_access_check_answered_for_this_board(self):
        """The net under the views: called past the middleware, each one refuses."""
        from django.test import RequestFactory
        factory = RequestFactory()
        for p in urlpatterns:
            for request in (factory.get(url_of(p, self.card.pk)),
                            factory.post(url_of(p, self.card.pk), '{}', content_type='application/json')):
                request.user = self.superadmin
                kwargs = {name: self.card.pk for name in p.pattern.converters}
                self.assertEqual(p.callback(request, **kwargs).status_code, 403, p.name)
        self.card.refresh_from_db()
        self.assertIsNone(self.card.deleted_at)

    def test_a_change_address_does_not_answer_a_get(self):
        for name in ('card_create', 'list_create'):
            self.assertEqual(self.get(self.staff, name).status_code, 405, name)
        self.assertEqual(self.get(self.admin, 'card_archive', self.card.pk).status_code, 405)
        self.card.refresh_from_db()
        self.assertIsNone(self.card.deleted_at)


class PageTests(_Base):
    """A viewer's page draws nothing that changes something."""

    CHANGE = ['id="ymAddCard"', 'id="ymAddList"', 'id="ymCardModal"', 'id="ymListModal"', 'id="ymMoveModal"',
              'data-url-card-create', 'data-url-card-update', 'data-url-card-move',
              'data-url-list-create', 'data-url-list-update', 'data-url-units', 'data-csrf']
    DELETE = ['id="ymCardArchive"', 'data-url-card-archive', 'data-url-card-restore']
    SUPER = ['id="ymConfirmModal"', 'data-url-list-delete']

    def page(self, user):
        return client_for(user).get(reverse('yardmaint:board')).content.decode()

    def test_the_board_by_level(self):
        viewer, staff, admin = self.page(self.viewer), self.page(self.staff), self.page(self.admin)
        for mark in self.CHANGE + self.DELETE:
            self.assertNotIn(mark, viewer, mark)
        self.assertIn('data-can-change="0"', viewer)
        for mark in self.CHANGE:
            self.assertIn(mark, staff, mark)
            self.assertIn(mark, admin, mark)
        for mark in self.DELETE:
            self.assertNotIn(mark, staff, mark)
            self.assertIn(mark, admin, mark)
        self.assertIn('data-can-change="1"', staff)
        self.assertIn('data-is-admin="0"', staff)
        self.assertIn('data-is-admin="1"', admin)
        # deleting a list: of the admins, the superadmins only
        boss = self.page(self.superadmin)
        for mark in self.SUPER:
            self.assertNotIn(mark, viewer, mark)
            self.assertNotIn(mark, admin, mark)
            self.assertIn(mark, boss, mark)
        # the archive is read by everyone on the board, and anyone may put the board on a TV
        for page in (viewer, staff, admin):
            self.assertIn('id="ymArchive"', page)
            self.assertIn('id="ymArchiveModal"', page)
            for mark in ('id="ymTv"', 'id="ymTvExit"', 'id="ymTvBigger"', 'id="ymTvSmaller"',
                         'data-time-zone="America/Chicago"'):
                self.assertIn(mark, page, mark)

    def test_the_page_carries_the_board_and_no_code_of_its_own(self):
        html = self.page(self.viewer)
        self.assertIn('<script id="ymData" type="application/json">', html)
        self.assertIn('Brake chamber leaking', html)
        self.assertNotIn('<style', html)
        self.assertNotIn('onclick=', html)
        self.assertIn('yardmaint/js/board.js?v=', html)
        self.assertIn('yardmaint/css/yardmaint.css?v=', html)
        # the account's own theme, and the one sidebar
        self.assertIn('data-theme="light"', html)
        self.assertIn('<aside class="app-sidebar dept-sidebar" id="appSidebar">', html)

    def test_text_from_a_card_cannot_end_the_data_block(self):
        self.make(unit='X1', issue='</script><script>alert(1)</script>')
        html = self.page(self.viewer)
        self.assertNotIn('<script>alert(1)', html)

    def test_the_department_shows_by_the_line_alone_and_stands_after_trailer(self):
        self.assertEqual(departments(self.outsider), [])
        self.assertEqual(departments(self.viewer), ['yardmaint'])
        both = give(give(make_user('both@t.test'), 'trailer', VIEWER), 'yardmaint', VIEWER)
        give(both, 'yard', VIEWER)
        self.assertEqual(departments(both), ['trailer', 'yardmaint', 'yard'])
        # one page, so the department itself is the link (as Companies and Reefer)
        side = department_of(client_for(self.viewer).get(reverse('yardmaint:board')), 'yardmaint')
        self.assertIn('href="%s"' % reverse('yardmaint:board'), side)
        self.assertIn('Yard Repair', side)
        self.assertIn('aria-current="page"', side)

    def test_there_is_no_history_page_and_no_pick_up(self):
        """A finished card stays in its Ready list (2026-12-01): the board has
        no second page and no address that takes a card off it but the delete."""
        names = {p.name for p in urlpatterns}
        self.assertEqual(names & {'history', 'history_rows', 'history_export', 'card_pickup', 'card_reopen'}, set())
        self.assertEqual(client_for(self.admin).get('/yard-maintenance/history/').status_code, 302)   # the site's 404
        html = self.page(self.admin)
        for gone in ('History', 'history', 'Picked up', 'pickup'):
            self.assertNotIn(gone, html, gone)


class CardTests(_Base):
    def test_a_new_card_goes_to_the_end_with_its_author_and_a_trail(self):
        r = self.new_card(unit='2207', issue='Oil change', company_id=self.umt.id, driver='M. Lopez', priority='urgent')
        self.assertEqual(r.status_code, 200, r.content)
        body = r.json()
        card = Card.objects.get(pk=body['card']['id'])
        self.assertEqual((card.board_list, card.created_by, card.company, card.priority),
                         (self.in_yard, self.staff, self.umt, 'urgent'))
        self.assertGreater(card.position, self.card.position)          # the end of In Yard, as on Trello
        self.assertEqual(body['card']['company'], 'UMT')
        self.assertEqual(body['card']['tone'], 'urgent')
        self.assertEqual(body['version'], rules.version())
        self.assertEqual(list(card.activities.values_list('verb', flat=True)), [Activity.CREATED])
        self.assertIsNotNone(card.started_at)

    def test_a_new_card_in_a_ready_list_goes_on_top(self):
        # a Ready list shows its newest first (the older ones behind "Show more")
        done = self.make(self.ready_trucks, unit='OLD')
        r = self.new_card(unit='2208', issue='Done today', list_id=self.ready_trucks.id)
        self.assertLess(Card.objects.get(pk=r.json()['card']['id']).position, done.position)

    def test_a_card_needs_a_unit_or_an_issue(self):
        r = self.new_card(unit='  ', issue='')
        self.assertEqual(r.status_code, 400)
        self.assertIn('unit number', r.json()['error'])
        self.assertEqual(self.new_card(unit='', issue='Check the lights').status_code, 200)

    def test_what_the_browser_sends_is_checked(self):
        self.assertEqual(self.new_card(vehicle='boat').status_code, 400)
        self.assertEqual(self.new_card(priority='now').status_code, 400)
        self.assertEqual(self.new_card(company_id=999999).status_code, 400)
        self.assertEqual(self.new_card(company_id=self.old.id).status_code, 400)      # not one of the site's companies
        r = self.new_card(list_id=999999)
        self.assertEqual(r.status_code, 404)
        self.assertFalse(r.json()['ok'])                                              # JSON, not the site's 404 redirect
        self.assertEqual(self.new_card(list_id='x').status_code, 404)
        self.assertEqual(Card.objects.count(), 1)
        r = client_for(self.staff).post(reverse('yardmaint:card_create'), 'not json',
                                        content_type='application/json', **XHR)
        self.assertEqual(r.status_code, 404)                                          # no list named

    def test_long_values_are_cut_to_what_the_table_holds(self):
        r = self.new_card(unit='9' * 90, driver='d' * 400, company_other='c' * 300, issue='i' * 9000)
        self.assertEqual(r.status_code, 200, r.content)
        card = Card.objects.get(pk=r.json()['card']['id'])
        self.assertEqual((len(card.unit), len(card.driver), len(card.company_other), len(card.issue)),
                         (40, 200, 120, 4000))

    def test_another_company_is_typed_by_hand(self):
        r = self.new_card(company_other='  Outside   Carrier ')
        card = Card.objects.get(pk=r.json()['card']['id'])
        self.assertEqual((card.company, card.company_other), (None, 'Outside Carrier'))
        self.assertEqual(r.json()['card']['company'], 'Outside Carrier')
        # picking one of the site's companies clears the typed name
        r = self.post(self.staff, 'card_update', card.pk, company_id=self.munisa.id, company_other='x')
        card.refresh_from_db()
        self.assertEqual((card.company, card.company_other), (self.munisa, ''))

    def test_the_link_to_the_truck_holds_while_the_unit_is_the_same(self):
        r = self.new_card(unit='1042', truck_id=self.truck.id)
        card = Card.objects.get(pk=r.json()['card']['id'])
        self.assertEqual(card.truck, self.truck)
        # a trailer id on a truck card, or a truck whose number is another one: no link
        r = self.new_card(unit='1042', trailer_id=self.trailer.id)
        self.assertIsNone(Card.objects.get(pk=r.json()['card']['id']).trailer)
        r = self.new_card(unit='7777', truck_id=self.truck.id)
        self.assertIsNone(Card.objects.get(pk=r.json()['card']['id']).truck)
        # the unit retyped later drops the link
        self.post(self.staff, 'card_update', card.pk, unit='1043')
        card.refresh_from_db()
        self.assertIsNone(card.truck)
        r = self.new_card(vehicle='trailer', unit='53118', trailer_id=self.trailer.id)
        self.assertEqual(Card.objects.get(pk=r.json()['card']['id']).trailer, self.trailer)

    def test_a_trailer_dropped_on_ready_trucks_goes_to_ready_trailers(self):
        trailer = self.make(vehicle='trailer', unit='53118')
        r = self.post(self.staff, 'card_move', trailer.pk, list_id=self.ready_trucks.id, index=0)
        body = r.json()
        self.assertTrue(body['redirected'])
        self.assertEqual(body['card']['list_id'], self.ready_trailers.id)
        self.assertEqual(body['card']['tone'], 'ready')
        trailer.refresh_from_db()
        self.assertIsNotNone(trailer.completed_at)
        # a truck stays where it was dropped
        r = self.post(self.staff, 'card_move', self.card.pk, list_id=self.ready_trucks.id, index=0)
        self.assertFalse(r.json()['redirected'])
        # a truck card turned into a trailer follows its lane on save
        r = self.post(self.staff, 'card_update', self.card.pk, vehicle='trailer')
        self.assertEqual(r.json()['card']['list_id'], self.ready_trailers.id)

    def test_the_clocks_follow_the_list(self):
        self.post(self.staff, 'card_move', self.card.pk, list_id=self.ready_trucks.id, index=0)
        self.card.refresh_from_db()
        done = self.card.completed_at
        self.assertIsNotNone(done)
        self.assertIsNone(self.card.left_ready_at)
        r = self.post(self.staff, 'card_move', self.card.pk, list_id=self.in_progress.id, index=0)
        self.card.refresh_from_db()
        self.assertIsNone(self.card.completed_at)
        self.assertIsNotNone(self.card.left_ready_at)
        self.assertTrue(r.json()['card']['reopened'])
        self.assertEqual(r.json()['card']['tone'], 'normal')
        self.post(self.staff, 'card_move', self.card.pk, list_id=self.on_hold.id, index=0)
        self.assertEqual(rules.card_dict(Card.objects.select_related('board_list').get(pk=self.card.pk))['tone'], 'hold')
        verbs = list(self.card.activities.values_list('verb', flat=True))
        self.assertEqual(verbs.count(Activity.MOVED), 3)

    def test_a_card_lands_where_it_was_dropped(self):
        a = self.make(self.in_progress, unit='A', position=1.0)
        b = self.make(self.in_progress, unit='B', position=2.0)
        c = self.make(self.in_progress, unit='C', position=3.0)
        order = lambda: list(Card.objects.on_board().filter(board_list=self.in_progress)      # noqa: E731
                             .order_by('position').values_list('unit', flat=True))
        self.post(self.staff, 'card_move', self.card.pk, list_id=self.in_progress.id, index=1)
        self.assertEqual(order(), ['A', '1042', 'B', 'C'])
        self.post(self.staff, 'card_move', c.pk, list_id=self.in_progress.id, index=0)
        self.assertEqual(order(), ['C', 'A', '1042', 'B'])
        self.post(self.staff, 'card_move', a.pk, list_id=self.in_progress.id, index=99)
        self.assertEqual(order(), ['C', '1042', 'B', 'A'])
        self.post(self.staff, 'card_move', b.pk, list_id=self.in_progress.id, index='x')     # nonsense: the end
        self.assertEqual(order(), ['C', '1042', 'A', 'B'])
        # sorting inside a list is not a move worth a line in the trail
        self.assertEqual(a.activities.count(), 0)

    def test_the_window_moves_a_card_to_another_list(self):
        r = self.post(self.staff, 'card_update', self.card.pk, list_id=self.in_progress.id, issue='New text')
        self.assertEqual(r.json()['card']['list_id'], self.in_progress.id)
        self.card.refresh_from_db()
        self.assertEqual(self.card.issue, 'New text')
        self.assertEqual(sorted(self.card.activities.values_list('verb', flat=True)),
                         [Activity.MOVED, Activity.UPDATED])
        # an edit that stays in its list does not look like a fresh move
        moved_at = self.card.moved_at
        self.post(self.staff, 'card_update', self.card.pk, driver='New Driver')
        self.card.refresh_from_db()
        self.assertEqual(self.card.moved_at, moved_at)

    def test_the_trail_reads_oldest_first_and_sums_up_the_edits(self):
        r = self.post(self.staff, 'card_create', list_id=self.in_yard.id, vehicle='truck', unit='T-9', issue='Brakes')
        card = Card.objects.get(pk=r.json()['card']['id'])
        self.post(self.staff, 'card_update', card.pk, issue='Brakes and lights')
        self.post(self.admin, 'card_move', card.pk, list_id=self.in_progress.id, index=0)
        self.post(self.staff, 'card_update', card.pk, issue='Brakes, lights')
        rows = self.get(self.viewer, 'card_activity', card.pk).json()['rows']
        self.assertEqual([row['text'] for row in rows],
                         ['Created in In Yard', 'Moved: In Yard \u2192 In Progress', 'Edited 2 times'])
        self.assertEqual(rows[0]['who'], rules.person(self.staff))                       # who opened it
        self.assertEqual(rows[1]['who'], rules.person(self.admin))
        self.assertTrue(rows[2]['at'].startswith('last '))
        self.assertNotIn('#', ' '.join(row['text'] for row in rows))
        # a save in the window that only moves the card is a move, not an edit
        self.post(self.staff, 'card_update', card.pk, issue='Brakes, lights', list_id=self.on_hold.id)
        rows = self.get(self.viewer, 'card_activity', card.pk).json()['rows']
        self.assertEqual([row['text'] for row in rows][-2:],
                         ['Moved: In Progress \u2192 On Hold / Outside Shop', 'Edited 2 times'])

    def test_the_trail_of_a_card(self):
        self.post(self.staff, 'card_move', self.card.pk, list_id=self.ready_trucks.id, index=0)
        rows = self.get(self.viewer, 'card_activity', self.card.pk).json()['rows']
        self.assertEqual(len(rows), 1)
        self.assertIn('In Yard', rows[0]['text'])
        self.assertIn('Ready Trucks', rows[0]['text'])
        self.assertEqual(rows[0]['who'], 'T U')
        self.assertRegex(rows[0]['at'], r'^\d\d/\d\d/\d{4} \d\d:\d\d$')            # US order

    def test_dates_are_us_order_in_the_sites_own_time_zone(self):
        moment = datetime.datetime(2026, 12, 1, 15, 40, tzinfo=datetime.timezone.utc)   # 09:40 in Chicago
        self.assertEqual(rules.short(moment), '12/01 09:40')
        self.assertEqual(rules.full(moment), '12/01/2026 09:40')
        self.assertEqual((rules.short(None), rules.full(None)), ('', ''))


class UnitSearchTests(_Base):
    def test_trucks_come_with_their_company_and_driver(self):
        Vehicle.objects.create(unit_number='1049', company=self.umt, status=Vehicle.Status.INACTIVE)
        Vehicle.objects.create(unit_number='1045', company=self.old, driver_name='PAT', status=Vehicle.Status.AVAILABLE)
        hits = self.get(self.staff, 'unit_search', q='104').json()['results']
        self.assertEqual([h['unit'] for h in hits], ['1042', '1045'])                # the inactive one is not offered
        self.assertEqual(hits[0], {'id': self.truck.id, 'unit': '1042', 'company_id': self.munisa.id,
                                   'company': 'Munisa', 'driver': 'RAY OKAFOR'})
        # a company that is not one of the site's own is offered as a typed name
        self.assertEqual((hits[1]['company_id'], hits[1]['company']), (None, 'OLD CARRIER LLC'))

    def test_trailers_come_from_the_trailers_list(self):
        Trailer.objects.create(trailer_number='53119', trailer_type='van', status='inactive')
        hits = self.get(self.staff, 'unit_search', q='531', vehicle='trailer').json()['results']
        self.assertEqual(hits, [{'id': self.trailer.id, 'unit': '53118', 'company_id': self.umt.id,
                                 'company': 'UMT', 'driver': 'Ann Lee 555-0100'}])

    def test_nothing_typed_asks_nothing(self):
        self.assertEqual(self.get(self.staff, 'unit_search', q=' ').json(), {'results': []})

    def test_a_name_from_another_board_finds_the_sites_company(self):
        self.assertEqual(rules.match_company('umt'), self.umt)
        self.assertEqual(rules.match_company('Munisa Trans'), self.munisa)
        self.assertEqual(rules.match_company('MUNISA TRANS INC'), self.munisa)
        self.assertIsNone(rules.match_company('Somebody Else'))
        self.assertIsNone(rules.match_company(''))


class ReadyListTests(_Base):
    """A finished card stays on the board. A Ready list sends its newest
    cards, says how many it holds, and gives more when asked."""

    def fill(self, count, board_list=None, **fields):
        row = board_list or self.ready_trucks
        Card.objects.bulk_create([
            Card(board_list=row, unit=f'R{n:03d}', position=float(n), completed_at=timezone.now(), **fields)
            for n in range(count)])

    def ready(self, body):
        return next(row for row in body['lists'] if row['id'] == self.ready_trucks.id)

    def test_a_card_moved_to_ready_stays_on_the_board(self):
        self.post(self.staff, 'card_move', self.card.pk, list_id=self.ready_trucks.id, index=0)
        row = self.ready(rules.payload())
        self.assertEqual(([c['unit'] for c in row['cards']], row['total'], row['more']), (['1042'], 1, False))
        self.assertTrue(row['ready'])
        # and it is still changed from there: edited, moved back
        self.assertEqual(self.post(self.staff, 'card_update', self.card.pk, issue='Done, tested').status_code, 200)
        self.assertEqual(self.post(self.staff, 'card_move', self.card.pk, list_id=self.in_yard.id, index=0).status_code, 200)

    def test_a_long_ready_list_sends_its_newest_thirty_and_its_real_count(self):
        self.fill(75)
        row = self.ready(self.get(self.viewer, 'state').json())
        self.assertEqual((len(row['cards']), row['total'], row['more']), (30, 75, True))
        self.assertEqual(row['cards'][0]['unit'], 'R000')                             # the top of the list first
        # a list that is not Ready sends all its cards
        self.fill(40, self.in_progress)
        body = self.get(self.viewer, 'state').json()
        progress = next(r for r in body['lists'] if r['id'] == self.in_progress.id)
        self.assertEqual((len(progress['cards']), progress['total'], progress['more']), (40, 40, False))

    def test_show_more_brings_the_next_ones(self):
        self.fill(75)
        more = f'{self.ready_trucks.id}:60'
        row = self.ready(self.get(self.viewer, 'state', more=more).json())
        self.assertEqual((len(row['cards']), row['more']), (60, True))
        row = self.ready(self.get(self.viewer, 'state', more=f'{self.ready_trucks.id}:90').json())
        self.assertEqual((len(row['cards']), row['more']), (75, False))
        # nonsense, a small number and a huge one are all safe
        for odd in ('x', f'{self.ready_trucks.id}:1', f'{self.ready_trucks.id}:x', '::,,', '9999:60'):
            self.assertEqual(len(self.ready(self.get(self.viewer, 'state', more=odd).json())['cards']), 30, odd)
        self.fill(700, self.ready_trailers)
        body = self.get(self.viewer, 'state', more=f'{self.ready_trailers.id}:100000').json()
        trailers = next(r for r in body['lists'] if r['id'] == self.ready_trailers.id)
        self.assertEqual((len(trailers['cards']), trailers['total'], trailers['more']), (rules.MOST, 700, True))
        self.assertEqual(rules.read_limits('12:60,13:90,bad,14:,:5'), {12: 60, 13: 90})

    def test_the_search_finds_a_card_the_page_is_not_showing(self):
        self.fill(75)
        Card.objects.filter(unit='R070').update(issue='Fifth wheel greased', driver='Kay Olsen',
                                               company=self.umt)
        for term in ('R070', 'fifth wheel', 'kay ols', '  FIFTH   wheel '):
            row = self.ready(self.get(self.viewer, 'state', q=term).json())
            self.assertEqual(([c['unit'] for c in row['cards']], row['total'], row['more']), (['R070'], 75, False), term)
        # by the company's short label, which is what the card shows
        body = self.get(self.viewer, 'state', q='umt').json()
        self.assertEqual([c['unit'] for c in self.ready(body)['cards']], ['R070'])
        self.assertEqual(body['lists'][0]['cards'], [])                               # 1042 is not UMT's
        self.assertEqual(body['lists'][0]['total'], 1)                                # the count is what the list holds
        # many matches: thirty, and "more"
        row = self.ready(self.get(self.viewer, 'state', q='R0').json())
        self.assertEqual((len(row['cards']), row['more']), (30, True))
        self.assertEqual(self.get(self.viewer, 'state', q='zzz no such').json()['lists'][0]['cards'], [])

    def test_the_chips(self):
        self.make(self.in_yard, unit='T9', vehicle='trailer')
        self.make(self.in_yard, unit='U9', priority='urgent')
        units = lambda **f: sorted(c['unit'] for c in self.get(self.viewer, 'state', **f).json()['lists'][0]['cards'])   # noqa: E731
        self.assertEqual(units(), ['1042', 'T9', 'U9'])
        self.assertEqual(units(chip='trailer'), ['T9'])
        self.assertEqual(units(chip='truck'), ['1042', 'U9'])
        self.assertEqual(units(chip='urgent'), ['U9'])
        self.assertEqual(units(chip='urgent', q='u9'), ['U9'])
        self.assertEqual(units(chip='urgent', q='t9'), [])
        self.assertEqual(units(chip='boat'), ['1042', 'T9', 'U9'])                    # an unknown chip filters nothing

    def test_a_drop_in_a_long_list_reads_two_rows_not_the_list(self):
        self.fill(300)
        with self.assertNumQueries(1):
            middle = rules.position_between(self.ready_trucks.id, 150)
        self.assertEqual(middle, 149.5)
        self.assertEqual(rules.position_between(self.ready_trucks.id, 0), -1.0)
        self.assertEqual(rules.position_between(self.ready_trucks.id, 5000), 300.0)   # past the end
        self.assertEqual(rules.position_between(self.ready_trucks.id, None), 300.0)
        self.assertEqual(rules.position_between(self.on_hold.id, 3), 1.0)             # an empty list

    def test_excel_gives_the_whole_list_not_only_what_the_page_shows(self):
        from openpyxl import load_workbook
        self.fill(75)
        r = self.get(self.viewer, 'list_export', self.ready_trucks.pk)
        self.assertEqual(load_workbook(io.BytesIO(r.content)).active.max_row, 76)     # the heading and 75 cards


class ArchiveTests(_Base):
    """Nothing is deleted: an admin archives a card and puts it back."""

    def test_an_admin_archives_a_card_and_its_row_is_kept(self):
        self.assertEqual(self.post(self.staff, 'card_archive', self.card.pk).status_code, 403)
        self.assertEqual(self.post(self.viewer, 'card_archive', self.card.pk).status_code, 403)
        self.assertEqual(self.post(self.admin, 'card_archive', self.card.pk).status_code, 200)
        self.card.refresh_from_db()
        self.assertEqual(self.card.deleted_by, self.admin)
        self.assertEqual(rules.payload()['lists'][0]['cards'], [])
        self.assertEqual(rules.payload()['archived'], 1)
        # the row and its trail are kept
        self.assertEqual(list(self.card.activities.values_list('verb', flat=True)), [Activity.ARCHIVED])
        self.assertEqual(self.post(self.admin, 'card_archive', self.card.pk).status_code, 404)
        # an archived card is not changed any more; its trail still opens
        self.assertEqual(self.post(self.staff, 'card_update', self.card.pk, issue='x').status_code, 404)
        self.assertEqual(self.post(self.staff, 'card_move', self.card.pk, list_id=self.in_yard.id).status_code, 404)
        rows = self.get(self.viewer, 'card_activity', self.card.pk).json()['rows']
        self.assertEqual(rows[0]['text'], 'Archived')
        self.assertTrue(Card.objects.filter(pk=self.card.pk).exists())

    def test_the_superadmin_and_the_owner_archive_without_a_line(self):
        self.assertEqual(self.post(self.superadmin, 'card_archive', self.card.pk).status_code, 200)

    def test_everyone_on_the_board_reads_the_archive(self):
        self.post(self.admin, 'card_archive', self.card.pk)
        for user in (self.viewer, self.staff, self.admin):
            body = self.get(user, 'archive', part='deleted').json()
            self.assertEqual((body['total'], body['more']), (1, False))
            self.assertEqual(body['counts'], {'trucks': 0, 'trailers': 0, 'deleted': 1})
            row = body['rows'][0]
            self.assertEqual((row['unit'], row['list'], row['archived_by']), ('1042', 'In Yard', 'T U'))
        self.assertEqual(self.get(self.outsider, 'archive').status_code, 403)

    def test_the_archive_is_searched_on_the_server(self):
        other = Card.objects.create(board_list=self.in_yard, unit='777', issue='oil change', deleted_at=timezone.now())
        self.post(self.admin, 'card_archive', self.card.pk)
        found = client_for(self.viewer).get(reverse('yardmaint:archive'), {'q': 'oil', 'part': 'deleted'}).json()
        self.assertEqual([row['id'] for row in found['rows']], [other.pk])
        self.assertEqual(found['total'], 2)                      # what the archive holds, whatever is searched

    def test_the_archive_has_three_parts(self):
        now = timezone.now()
        long_ago = now - datetime.timedelta(days=20)
        Card.objects.create(board_list=self.ready_trucks, unit='T1', vehicle='truck', completed_at=long_ago)
        Card.objects.create(board_list=self.ready_trucks, unit='T2', vehicle='truck', completed_at=long_ago)
        Card.objects.create(board_list=self.ready_trailers, unit='R1', vehicle='trailer', completed_at=long_ago)
        rules.archive_old_ready()                                  # the board's own: finished jobs
        self.post(self.admin, 'card_archive', self.card.pk)         # a person's: under Deleted
        units = lambda part: sorted(row['unit'] for row in                                    # noqa: E731
                                    self.get(self.viewer, 'archive', part=part).json()['rows'])
        self.assertEqual(units('trucks'), ['T1', 'T2'])
        self.assertEqual(units('trailers'), ['R1'])
        self.assertEqual(units('deleted'), ['1042'])
        body = self.get(self.viewer, 'archive').json()              # no part named: the first
        self.assertEqual((body['part'], body['counts']), ('trucks', {'trucks': 2, 'trailers': 1, 'deleted': 1}))
        self.assertTrue(body['rows'][0]['ready'])
        # the numbers follow the search, so a person sees which part holds what was looked for
        found = client_for(self.viewer).get(reverse('yardmaint:archive'), {'q': 'R1'}).json()
        self.assertEqual(found['counts'], {'trucks': 0, 'trailers': 1, 'deleted': 0})
        self.assertEqual(self.get(self.viewer, 'archive', part='nonsense').json()['part'], 'trucks')

    def test_the_card_window_offers_the_fleets_own_companies_only(self):
        Company.objects.create(name='SOMEBODY ELSE INC', is_managed=True, is_active=True)
        Company.objects.get_or_create(name='UMT BROKERAGE', defaults={'is_managed': True, 'is_active': True})
        Company.objects.get_or_create(name='UMT GLOBAL GROUP LLC', defaults={'is_managed': True, 'is_active': True})
        labels = [label for _pk, label in rules.form_companies()]
        self.assertEqual(labels, ['Munisa', 'UMT', 'UGG'])          # each label once, in the fleet's order
        self.assertIn('SOMEBODY ELSE INC', [label for _pk, label in rules.companies()])     # still searched by

    def test_only_an_admin_puts_a_card_back(self):
        self.post(self.admin, 'card_archive', self.card.pk)
        self.assertEqual(self.post(self.staff, 'card_restore', self.card.pk).status_code, 403)
        newer = Card.objects.create(board_list=self.in_yard, unit='2')
        r = self.post(self.admin, 'card_restore', self.card.pk)
        self.assertEqual(r.status_code, 200)
        self.card.refresh_from_db()
        self.assertIsNone(self.card.deleted_at)
        self.assertIsNone(self.card.deleted_by)
        # at the top of the list it left
        self.assertEqual([c['id'] for c in rules.payload()['lists'][0]['cards']], [self.card.pk, newer.pk])
        self.assertEqual(self.card.activities.first().verb, Activity.RESTORED)
        self.assertEqual(self.post(self.admin, 'card_restore', self.card.pk).status_code, 404)     # not archived

    def test_a_card_whose_list_is_gone_comes_back_to_the_first_list(self):
        self.card.board_list = self.on_hold
        self.card.deleted_at = timezone.now()
        self.card.save()
        self.on_hold.is_archived = True
        self.on_hold.save()
        self.assertEqual(self.post(self.admin, 'card_restore', self.card.pk).json()['card']['list_id'], self.in_yard.id)

    def test_two_weeks_in_ready_and_the_board_archives_the_card_by_itself(self):
        now = timezone.now()
        days = lambda n: now - datetime.timedelta(days=n)                                    # noqa: E731
        old = Card.objects.create(board_list=self.ready_trucks, unit='old', completed_at=days(15))
        fresh = Card.objects.create(board_list=self.ready_trucks, unit='fresh', completed_at=days(13))
        working = Card.objects.create(board_list=self.in_progress, unit='working')
        Card.objects.filter(pk=working.pk).update(created_at=days(90))
        held = Card.objects.create(board_list=self.on_hold, unit='held', moved_at=days(90))
        self.assertEqual(rules.archive_old_ready(), 1)
        old.refresh_from_db()
        self.assertIsNotNone(old.deleted_at)
        self.assertIsNone(old.deleted_by)                                                    # nobody: by itself
        for card in (fresh, working, held, self.card):
            card.refresh_from_db()
            self.assertIsNone(card.deleted_at, card.unit)
        row = self.get(self.viewer, 'archive').json()['rows'][0]
        self.assertEqual((row['unit'], row['archived_by']), ('old', 'by itself'))
        self.assertEqual(self.get(self.viewer, 'card_activity', old.pk).json()['rows'][0]['text'],
                         'Archived by itself: 14 days in Ready')
        self.assertEqual(rules.archive_old_ready(), 0)

    def test_opening_the_board_tidies_it_at_most_once_in_a_while(self):
        cache.delete('yardmaint:tidy')
        old = Card.objects.create(board_list=self.ready_trucks, unit='old',
                                  completed_at=timezone.now() - datetime.timedelta(days=30))
        self.assertEqual(self.get(self.viewer, 'board').status_code, 200)
        old.refresh_from_db()
        self.assertIsNotNone(old.deleted_at)
        # a second old card waits for the next round: the tidying is not done on every request
        late = Card.objects.create(board_list=self.ready_trucks, unit='late',
                                   completed_at=timezone.now() - datetime.timedelta(days=30))
        self.get(self.viewer, 'state')
        late.refresh_from_db()
        self.assertIsNone(late.deleted_at)

    def test_a_card_put_back_into_ready_counts_its_two_weeks_again(self):
        old = Card.objects.create(board_list=self.ready_trucks, unit='old',
                                  completed_at=timezone.now() - datetime.timedelta(days=40))
        rules.archive_old_ready()
        self.assertEqual(self.post(self.admin, 'card_restore', old.pk).status_code, 200)
        self.assertEqual(rules.archive_old_ready(), 0)
        old.refresh_from_db()
        self.assertIsNone(old.deleted_at)


class ListTests(_Base):
    def titles(self):
        return [row['title'] for row in rules.payload()['lists']]

    def test_staff_add_and_rename_a_list_and_it_stands_in_its_group(self):
        r = self.post(self.staff, 'list_create', title='  Tire  shop ', kind='active')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.titles(), ['In Yard', 'In Progress', 'Tire shop', 'Ready Trucks', 'Ready Trailers',
                                         'On Hold / Outside Shop'])
        self.assertEqual(r.json(), {'ok': True, 'version': rules.version()})
        new = BoardList.objects.get(title='Tire shop')
        r = self.post(self.staff, 'list_update', new.pk, title='Tires', kind='on_hold')
        self.assertEqual(self.titles()[-1], 'Tires')
        self.assertEqual(self.post(self.staff, 'list_create', title=' ').status_code, 400)
        self.assertEqual(self.post(self.staff, 'list_create', title='X', kind='magic').status_code, 400)
        self.assertEqual(self.post(self.staff, 'list_update', new.pk, title='X', kind='magic').status_code, 400)
        # a new name alone keeps the behaviour
        self.post(self.staff, 'list_update', new.pk, title='Tyres')
        new.refresh_from_db()
        self.assertEqual((new.title, new.kind), ('Tyres', 'on_hold'))

    def test_a_list_that_turns_ready_marks_its_cards_done(self):
        self.post(self.staff, 'list_update', self.in_yard.pk, title='In Yard', kind='ready')
        self.card.refresh_from_db()
        self.assertIsNotNone(self.card.completed_at)
        self.assertIsNone(self.card.moved_at)                                         # nobody moved anything
        self.post(self.staff, 'list_update', self.in_yard.pk, title='In Yard', kind='active')
        self.card.refresh_from_db()
        self.assertIsNone(self.card.completed_at)

    def test_only_a_superadmin_deletes_a_list_and_only_an_empty_one(self):
        self.assertEqual(self.post(self.staff, 'list_delete', self.on_hold.pk).status_code, 403)
        # the board's own admin does not either (he decided, 12/01)
        r = self.post(self.admin, 'list_delete', self.on_hold.pk)
        self.assertEqual(r.status_code, 403)
        self.assertIn('superadmin', r.json()['error'])
        self.admin = self.superadmin
        r = self.post(self.admin, 'list_delete', self.in_yard.pk)
        self.assertEqual(r.status_code, 400)
        self.assertIn('1 card', r.json()['error'])
        self.assertEqual(self.post(self.admin, 'list_delete', self.on_hold.pk).status_code, 200)
        self.assertNotIn('On Hold / Outside Shop', self.titles())
        self.assertTrue(BoardList.objects.get(pk=self.on_hold.pk).is_archived)        # kept, hidden
        self.assertEqual(self.post(self.admin, 'list_delete', self.on_hold.pk).status_code, 404)
        self.assertEqual(self.post(self.staff, 'card_move', self.card.pk, list_id=self.on_hold.id).status_code, 404)

    def test_the_last_list_stays(self):
        self.post(self.admin, 'card_archive', self.card.pk)
        self.admin = self.superadmin
        for row in (self.in_progress, self.ready_trucks, self.ready_trailers, self.on_hold):
            self.assertEqual(self.post(self.admin, 'list_delete', row.pk).status_code, 200)
        r = self.post(self.admin, 'list_delete', self.in_yard.pk)
        self.assertEqual(r.status_code, 400)
        self.assertIn('at least one', r.json()['error'])

    def test_the_board_starts_with_its_five_lists(self):
        self.assertEqual([(row.title, row.kind) for row in BoardList.objects.order_by('position')],
                         [(title, kind) for kind, title in rules.DEFAULT_LISTS])


class StateTests(_Base):
    def test_nothing_changed_is_a_few_bytes(self):
        version = rules.version()
        body = self.get(self.viewer, 'state', v=version).json()
        self.assertEqual(body, {'changed': False, 'version': version})
        full = self.get(self.viewer, 'state', v='old').json()
        self.assertTrue(full['changed'])
        self.assertEqual(full['version'], version)
        self.assertEqual(full['lists'][0]['cards'][0]['unit'], '1042')
        self.assertEqual(sorted(full['lists'][0]), ['cards', 'color', 'id', 'kind', 'more', 'ready', 'sticker', 'title', 'total'])
        # without a version (a search, "Show more", after a change) the board always comes
        self.assertTrue(self.get(self.viewer, 'state').json()['changed'])

    def test_every_kind_of_change_moves_the_version(self):
        last = [rules.version()]

        def moved(what):
            now = rules.version()
            self.assertNotEqual(now, last[0], what)
            last[0] = now
            self.assertEqual(rules.payload()['version'], now, what)

        r = self.new_card(unit='N1')
        moved('a new card')
        new = r.json()['card']['id']
        self.post(self.staff, 'card_update', new, issue='text')
        moved('an edit')
        self.post(self.staff, 'card_move', new, list_id=self.ready_trucks.id, index=0)
        moved('a move')
        self.post(self.admin, 'card_archive', new)
        moved('a delete')
        self.post(self.staff, 'list_update', self.on_hold.pk, title='Parked')
        moved('a renamed list')
        self.post(self.staff, 'list_create', title='New')
        moved('a new list')
        self.post(self.superadmin, 'list_delete', BoardList.objects.get(title='New').pk)
        moved('a deleted list')

    def test_a_poll_costs_two_queries_and_the_board_the_same_few_however_big(self):
        with self.assertNumQueries(2):
            rules.version()
        # lists, counts, the open lists' cards, one per Ready list (2), the version (2), the archive's count
        with self.assertNumQueries(8):
            rules.payload()
        Card.objects.bulk_create([Card(board_list=row, unit=str(n), company=self.munisa, position=float(n))
                                  for n in range(200) for row in (self.in_progress, self.ready_trucks)])
        with self.assertNumQueries(8):
            body = rules.payload()
        self.assertEqual(sum(len(row['cards']) for row in body['lists']), 1 + 200 + 30)


class ExcelTests(_Base):
    def sheet(self, response):
        from openpyxl import load_workbook
        self.assertEqual(response.status_code, 200)
        self.assertIn('spreadsheetml', response['Content-Type'])
        self.assertRegex(response['Content-Disposition'], r'filename="[a-z0-9-]+-\d\d-\d\d-\d{4}\.xlsx"')
        return [list(row) for row in load_workbook(io.BytesIO(response.content)).active.iter_rows(values_only=True)]

    def test_a_list_downloads_for_any_level(self):
        self.make(self.ready_trucks, unit='=1+1', issue='Done', company=self.munisa, completed_at=timezone.now())
        rows = self.sheet(self.get(self.viewer, 'list_export', self.ready_trucks.pk))
        self.assertEqual(rows[0], ['Unit', 'Vehicle', 'Company', 'Driver', 'Issue', 'Created', 'Ready'])
        # a unit typed like a formula is written as text
        self.assertEqual(rows[1][:3], ["'=1+1", 'Truck', 'Munisa'])
        self.assertRegex(rows[1][6], r'^\d\d/\d\d/\d{4} \d\d:\d\d$')


class CaseLinkTests(_Base):
    """A Trucks > Maintenance case whose shop is "Yard" has its card on the
    board, and the two follow each other (yardmaint/cases.py)."""

    def setUp(self):
        super().setUp()
        from trucks.models import MaintenanceNote, MaintenanceRecord
        self.Case, self.Note = MaintenanceRecord, MaintenanceNote
        self.maint = give(make_user('maint@t.test'), 'trucks', STAFF)

    def save_case(self, pk=None, user=None, **data):
        """Save a case the way the Maintenance window does."""
        body = {'unit_raw': '1042', 'equipment_type': 'truck', 'driver': 'RAY OKAFOR',
                'company_raw': 'MUNISA TRANS INC', 'owner_raw': '', 'issue': 'Brakes to check',
                'status': 'pending', 'shop_name': 'Yard', 'shop_address': '', 'shop_phone': '', 'priority': ''}
        body.update(data)
        url = reverse('trucks:record_api', args=[pk]) if pk else reverse('trucks:record_create')
        r = client_for(user or self.maint).post(url, json.dumps(body), content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        return self.Case.objects.get(pk=r.json()['id'])

    def card_of(self, case):
        return Card.objects.select_related('board_list').filter(case=case).order_by('-id').first()

    def test_a_case_at_the_yard_opens_its_card(self):
        case = self.save_case(priority='urgent')
        card = self.card_of(case)
        self.assertIsNotNone(card)
        self.assertEqual((card.board_list, card.unit, card.vehicle, card.company, card.driver, card.issue, card.priority),
                         (self.in_yard, '1042', 'truck', self.munisa, 'RAY OKAFOR', 'Brakes to check', 'urgent'))
        self.assertEqual((card.truck, card.created_by), (self.truck, self.maint))    # tied to the Trucks list's 1042
        self.assertEqual(rules.card_dict(card)['case'], case.display_case_number)
        row = self.get(self.viewer, 'card_activity', card.pk).json()['rows'][0]
        self.assertEqual(row['text'], 'Created in In Yard from Trucks > Maintenance')    # no case number
        self.assertEqual(row['who'], rules.person(self.maint))
        # the board's page carries it
        on_page = next(row for row in self.get(self.viewer, 'state').json()['lists'][0]['cards']
                       if row['id'] == card.id)
        self.assertEqual((on_page['id'], on_page['case'], on_page['tone']), (card.id, str(case.case_number), 'urgent'))

    def test_yard_is_read_whatever_the_letters_and_spaces(self):
        for n, name in enumerate(('yard', ' YARD ', 'Yard')):
            self.assertIsNotNone(self.card_of(self.save_case(shop_name=name, unit_raw=f'Y{n}')), name)
        for n, name in enumerate(('', 'Tri-State Truck Center Inc', 'Yard 2', 'Shipyard')):
            self.assertIsNone(self.card_of(self.save_case(shop_name=name, unit_raw=f'N{n}')), name)

    def test_the_card_opens_in_the_list_that_matches_the_cases_status(self):
        for status, vehicle, expected in (('pending', 'truck', self.in_yard), ('shop', 'truck', self.in_progress),
                                          ('ready', 'truck', self.ready_trucks), ('ready', 'trailer', self.ready_trailers),
                                          ('waiting_docs', 'truck', self.ready_trucks)):
            case = self.save_case(status=status, equipment_type=vehicle, unit_raw=f'{status}-{vehicle}')
            self.assertEqual(self.card_of(case).board_list, expected, (status, vehicle))
        # a case that is already closed is history: no card
        closed = self.save_case(status='closed', price='100', unit_raw='old')
        self.assertIsNone(self.card_of(closed))

    def test_saving_the_case_again_updates_the_card_and_opens_no_second_one(self):
        case = self.save_case()
        card = self.card_of(case)
        self.save_case(case.pk, issue='Brakes replaced, test drive', priority='urgent', driver='ANN LEE',
                       company_raw='UMT GLOBAL LOGISTICS LLC')
        self.assertEqual(Card.objects.filter(case=case).count(), 1)
        card.refresh_from_db()
        self.assertEqual((card.issue, card.priority, card.driver, card.company),
                         ('Brakes replaced, test drive', 'urgent', 'ANN LEE', self.umt))
        self.assertEqual(card.board_list, self.in_yard)                                # a save does not move it
        # Urgent taken off on the case takes it off the card
        self.save_case(case.pk, priority='')
        card.refresh_from_db()
        self.assertEqual(card.priority, 'normal')
        # a company that is not one of the site's is shown as typed
        self.save_case(case.pk, company_raw='Outside Carrier LLC')
        card.refresh_from_db()
        self.assertEqual((card.company, card.company_other), (None, 'Outside Carrier LLC'))
        # a save that changes nothing does not touch the card (no needless redraw on every screen)
        stamp = Card.objects.get(pk=card.pk).updated_at
        self.save_case(case.pk, company_raw='Outside Carrier LLC', notes='only a note changed')
        self.assertEqual(Card.objects.get(pk=card.pk).updated_at, stamp)

    def test_moving_the_card_changes_the_cases_status(self):
        case = self.save_case()
        card = self.card_of(case)
        status = lambda: self.Case.objects.get(pk=case.pk).status                      # noqa: E731

        self.post(self.staff, 'card_move', card.pk, list_id=self.in_progress.id, index=0)
        self.assertEqual(status(), 'shop')
        self.post(self.staff, 'card_move', card.pk, list_id=self.on_hold.id, index=0)
        self.assertEqual(status(), 'shop')                                             # On hold leaves it
        self.post(self.staff, 'card_move', card.pk, list_id=self.in_yard.id, index=0)
        self.assertEqual(status(), 'pending')
        self.assertEqual(self.Note.objects.filter(record=case).count(), 0)

        # Ready: Waiting docs, and a note asking staff to check the case
        self.post(self.staff, 'card_move', card.pk, list_id=self.ready_trucks.id, index=0)
        self.assertEqual(status(), 'waiting_docs')
        note = self.Note.objects.get(record=case)
        self.assertIn('Check this case', note.text)
        self.assertEqual((note.column, note.author), ('general', 'T U'))
        # sorting inside Ready writes no second note
        self.post(self.staff, 'card_move', card.pk, list_id=self.ready_trucks.id, index=0)
        self.assertEqual(self.Note.objects.filter(record=case).count(), 1)
        # the case's own trail of the status holds
        self.assertIsNotNone(self.Case.objects.get(pk=case.pk).status_changed_at)

    def test_staff_setting_another_status_on_maintenance_is_left_alone(self):
        """Staff often put another status than the board's on the case: the
        card does not move for it, and does not put its own status back."""
        case = self.save_case()
        card = self.card_of(case)
        self.post(self.staff, 'card_move', card.pk, list_id=self.ready_trucks.id, index=0)
        self.save_case(case.pk, status='ready')
        card.refresh_from_db()
        self.assertEqual(card.board_list, self.ready_trucks)
        self.assertEqual(self.Case.objects.get(pk=case.pk).status, 'ready')
        # an edit of the card (not a move) keeps staff's status too
        self.post(self.staff, 'card_update', card.pk, issue='Done and washed')
        fresh = self.Case.objects.get(pk=case.pk)
        self.assertEqual((fresh.status, fresh.issue), ('ready', 'Done and washed'))

    def test_a_closed_case_is_never_changed_from_the_board(self):
        case = self.save_case()
        card = self.card_of(case)
        self.save_case(case.pk, status='closed', price='250')
        self.post(self.staff, 'card_move', card.pk, list_id=self.in_progress.id, index=0)
        self.assertEqual(self.Case.objects.get(pk=case.pk).status, 'closed')
        self.assertEqual(self.Note.objects.filter(record=case).count(), 0)

    def test_editing_the_card_on_the_board_changes_the_case(self):
        case = self.save_case()
        card = self.card_of(case)
        r = self.post(self.staff, 'card_update', card.pk, unit='1043', driver='New Driver', issue='New issue',
                      priority='urgent', company_id=self.umt.id, vehicle='trailer')
        self.assertEqual(r.status_code, 200, r.content)
        fresh = self.Case.objects.get(pk=case.pk)
        self.assertEqual((fresh.unit_raw, fresh.driver, fresh.issue, fresh.priority, fresh.company, fresh.company_raw,
                          fresh.equipment_type),
                         ('1043', 'New Driver', 'New issue', 'urgent', self.umt, 'UMT GLOBAL LOGISTICS LLC', 'trailer'))
        self.assertEqual(fresh.status, 'pending')                                      # not moved: status kept
        self.assertEqual(Card.objects.filter(case=case).count(), 1)                    # nothing went round in a circle
        # Urgent off on the card takes it off the case; "Follow" is Maintenance's own and stays
        self.post(self.staff, 'card_update', card.pk, priority='normal', company_other='Outside LLC', vehicle='truck')
        fresh = self.Case.objects.get(pk=case.pk)
        self.assertEqual((fresh.priority, fresh.company, fresh.company_raw, fresh.equipment_type),
                         ('', None, 'Outside LLC', 'truck'))
        self.save_case(case.pk, priority='follow', company_raw='Outside LLC')
        self.post(self.staff, 'card_update', card.pk, issue='Again')
        self.assertEqual(self.Case.objects.get(pk=case.pk).priority, 'follow')

    def test_the_window_moving_a_tied_card_changes_the_status_too(self):
        case = self.save_case()
        card = self.card_of(case)
        self.post(self.staff, 'card_update', card.pk, list_id=self.in_progress.id)
        self.assertEqual(self.Case.objects.get(pk=case.pk).status, 'shop')

    def test_a_case_that_goes_to_another_shop_takes_its_card_off(self):
        case = self.save_case()
        card = self.card_of(case)
        self.save_case(case.pk, shop_name='Tri-State Truck Center Inc')
        card.refresh_from_db()
        self.assertIsNotNone(card.deleted_at)
        self.assertIsNone(card.case)
        self.assertEqual(rules.payload()['lists'][0]['total'], 1)                       # only the base card is left
        # Yard picked again opens a new card
        self.save_case(case.pk, shop_name='Yard')
        again = self.card_of(case)
        self.assertNotEqual(again.pk, card.pk)
        self.assertIsNone(again.deleted_at)

    def test_a_card_an_admin_deleted_is_not_opened_again_by_its_case(self):
        case = self.save_case()
        card = self.card_of(case)
        self.assertEqual(self.post(self.admin, 'card_archive', card.pk).status_code, 200)
        self.save_case(case.pk, issue='Edited later on Maintenance')
        self.assertEqual(Card.objects.filter(case=case).count(), 1)
        self.assertIsNotNone(self.card_of(case).deleted_at)
        self.assertEqual(self.Case.objects.get(pk=case.pk).issue, 'Edited later on Maintenance')   # the case itself is fine

    def test_a_deleted_case_leaves_its_card_as_a_card_of_the_board(self):
        case = self.save_case()
        card = self.card_of(case)
        case.delete()
        card.refresh_from_db()
        self.assertIsNone(card.case)
        self.assertIsNone(card.deleted_at)
        self.assertEqual(self.post(self.staff, 'card_move', card.pk, list_id=self.in_progress.id, index=0).status_code, 200)

    # ---- a card added on the board opens its own case (cases.open_case)

    def test_a_card_added_on_the_board_opens_its_case_at_the_yard(self):
        before = self.Case.objects.count()
        r = self.post(self.staff, 'card_create', vehicle='truck', unit='2207', issue='Oil change',
                      driver='Ann Lee', company_other='Acme Lines', list_id=self.in_yard.id, priority='urgent')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(self.Case.objects.count(), before + 1)
        card = Card.objects.get(pk=r.json()['card']['id'])
        case = card.case
        self.assertTrue(card.opened_case)
        self.assertEqual(r.json()['card']['case'], case.display_case_number)        # the card shows the number at once
        self.assertEqual((case.unit_raw, case.issue, case.driver, case.company_raw, case.equipment_type),
                         ('2207', 'Oil change', 'Ann Lee', 'Acme Lines', 'truck'))
        self.assertEqual((case.shop_name, case.status, case.priority), ('Yard', 'pending', 'urgent'))
        self.assertTrue(case.shop_address and case.shop_phone)                       # the yard's own
        self.assertEqual(case.created_by, 'T U')                                    # who added the card
        self.assertEqual(case.drop_date, timezone.localdate())
        # the case did not open a second card for itself
        self.assertEqual(Card.objects.filter(case=case).count(), 1)

    def test_the_new_case_has_the_status_of_the_cards_list_and_then_follows_it(self):
        r = self.post(self.staff, 'card_create', vehicle='trailer', unit='R55', issue='Lights',
                      list_id=self.in_progress.id)
        card = Card.objects.get(pk=r.json()['card']['id'])
        self.assertEqual((card.case.status, card.case.equipment_type), ('shop', 'trailer'))
        self.post(self.staff, 'card_move', card.pk, list_id=self.ready_trailers.id, index=0)
        self.assertEqual(self.Case.objects.get(pk=card.case_id).status, 'waiting_docs')
        self.post(self.staff, 'card_update', card.pk, vehicle='trailer', unit='R55', issue='Lights and a hub seal')
        self.assertEqual(self.Case.objects.get(pk=card.case_id).issue, 'Lights and a hub seal')

    def test_only_a_card_added_by_hand_opens_a_case(self):
        before = self.Case.objects.count()
        # put back from the archive: the card that was there
        self.post(self.admin, 'card_archive', self.card.pk)
        self.post(self.admin, 'card_restore', self.card.pk)
        # a viewer adds nothing, so opens nothing
        self.assertEqual(self.post(self.viewer, 'card_create', unit='9', list_id=self.in_yard.id).status_code, 403)
        self.assertEqual(self.Case.objects.count(), before)
        self.assertFalse(Card.objects.get(pk=self.card.pk).opened_case)

    def test_maintenance_marks_a_case_opened_from_the_board(self):
        typed = self.save_case(unit_raw='3001', issue='Typed on Maintenance')        # its card: not "opened here"
        r = self.post(self.staff, 'card_create', vehicle='truck', unit='3002', issue='Added on the board',
                      list_id=self.in_yard.id)
        opened = Card.objects.get(pk=r.json()['card']['id']).case
        page = client_for(self.maint).get(reverse('trucks:record_list'))
        self.assertEqual(page.status_code, 200)
        marks = {row.pk: row.from_board for row in page.context['records']}
        self.assertEqual((marks[typed.pk], marks[opened.pk]), (False, True))
        self.assertEqual(page.content.decode().count('case-trello'), 1)
        self.assertContains(page, '>TRELLO<')

    def test_a_case_that_cannot_be_opened_leaves_the_card_standing(self):
        from unittest import mock
        with mock.patch('yardmaint.cases.open_case', side_effect=RuntimeError('no')), \
                self.assertLogs('yardmaint.views', level='ERROR'):
            r = self.post(self.staff, 'card_create', vehicle='truck', unit='4004', list_id=self.in_yard.id)
        self.assertEqual(r.status_code, 200)
        card = Card.objects.get(unit='4004')
        self.assertIsNone(card.case_id)
        self.assertEqual(r.json()['card']['case'], '')

    def test_a_viewer_of_the_board_cannot_change_a_case_through_a_card(self):
        case = self.save_case()
        card = self.card_of(case)
        self.assertEqual(self.post(self.viewer, 'card_move', card.pk, list_id=self.ready_trucks.id).status_code, 403)
        self.assertEqual(self.post(self.viewer, 'card_update', card.pk, issue='x').status_code, 403)
        fresh = self.Case.objects.get(pk=case.pk)
        self.assertEqual((fresh.status, fresh.issue), ('pending', 'Brakes to check'))

    def test_a_failure_on_the_boards_side_never_stops_the_cases_save(self):
        from unittest import mock
        with mock.patch('yardmaint.cases.case_saved', side_effect=RuntimeError('board is down')), \
                self.assertLogs('yardmaint.apps', 'ERROR'):
            case = self.save_case(issue='Saved all the same')
        self.assertEqual(case.issue, 'Saved all the same')
        self.assertIsNone(self.card_of(case))
        # and the other way: the card's change stands when the case cannot follow
        case = self.save_case(unit_raw='77')
        card = self.card_of(case)
        with mock.patch('yardmaint.cases.card_saved', side_effect=RuntimeError('trucks is down')), \
                self.assertLogs('yardmaint.views', 'ERROR'):
            r = self.post(self.staff, 'card_move', card.pk, list_id=self.in_progress.id, index=0)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.card_of(case).board_list, self.in_progress)

    def test_the_board_shows_no_case_number_and_no_case_link(self):
        # Staff were misled by the number (12/04/2026): the board names no case.
        board = lambda user: client_for(user).get(reverse('yardmaint:board')).content.decode()   # noqa: E731
        both = give(give(make_user('both2@t.test'), 'yardmaint', STAFF), 'trucks', VIEWER)
        for user in (self.staff, both):
            self.assertNotIn('data-url-cases', board(user))


class TemplateTests(_Base):
    def test_no_comment_of_the_template_is_printed_on_the_page(self):
        page = client_for(self.superadmin).get(reverse('yardmaint:board')).content.decode()
        self.assertNotIn('{#', page)
        self.assertNotIn('#}', page)
        self.assertNotIn('{% ', page)
