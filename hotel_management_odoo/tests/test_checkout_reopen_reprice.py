# -*- coding: utf-8 -*-
"""Checkout -> revert -> reopen -> edit -> checkout (RES/2026/0007).

Regression for two coupled bugs found on reservation 0007:

1. Stale lock: after checkout + invoice revert/delete + reopen,
   ``room.booking.line.locked`` stayed True (stored flag computed
   from non-stored ``invoice_status`` that ``action_reopen`` never
   refreshed), so reception could no longer edit the rent even
   though the booking was back in check-in with no invoice.
2. Stale repost: on the second checkout the existing folio line
   (pure-room night, no itemized bands) was reused at its
   first-posted price, so the new invoice billed the old total
   instead of the edited quote.
"""
from datetime import timedelta

from odoo import fields
from odoo.tests.common import TransactionCase, tagged


@tagged('hotel_reopen_reprice')
class TestCheckoutReopenReprice(TransactionCase):
    def _setup(self, name='ReopenR'):
        co = self.env.company
        rtype = self.env['hotel.room.type'].create(
            {'name': name, 'base_rate': 20000.0,
             'adult_capacity': 2, 'child_capacity': 3,
             'max_occupants': 5, 'charge_mode': 'per_room'})
        meal = self.env['hotel.meal.plan'].search(
            [('code', '=', 'BB')], limit=1)
        period = self.env['hotel.rate.period'].create(
            {'name': name + 'H', 'start_md': '01-01', 'end_md': '12-31',
             'sequence': 10, 'priority': 10, 'company_id': co.id})
        self.env['hotel.rate.plan'].create(
            {'name': name + 'BB', 'code': 'BB', 'company_id': co.id})
        self.env['hotel.rate.line'].create(
            {'company_id': co.id, 'period_id': period.id,
             'room_type_id': rtype.id, 'meal_plan_id': meal.id,
             'price': 20000.0, 'included_adults': 2,
             'included_children': 0, 'extra_adult_mode': 'fixed',
             'extra_adult_value': 3000.0})
        room = self.env['product.template'].create(
            {'name': name + '-101', 'is_room': True, 'num_person': 5,
             'list_price': 20000.0, 'room_type_id': rtype.id})
        return co, room

    def _booking(self, co, room):
        now = fields.Datetime.now()
        booking = self.env['room.booking'].create({
            'partner_id': self.env.company.partner_id.id,
            'company_id': co.id, 'meal_plan': 'BB',
            'checkin_date': now + timedelta(days=-1),
            'checkout_date': now})
        line = self.env['room.booking.line'].create({
            'booking_id': booking.id, 'room_id': room.id,
            'checkin_date': now + timedelta(days=-1),
            'checkout_date': now,
            'adults': 2, 'company_id': co.id})
        return booking, line

    def _checkout_reopen(self, booking):
        """First checkout, then revert + delete invoice, then reopen."""
        booking.action_reserve()
        booking.action_checkin()
        booking.action_checkout()
        posted = self.env['account.move'].search([
            ('hotel_booking_id', '=', booking.id),
            ('move_type', '=', 'out_invoice'),
            ('state', '=', 'posted')], limit=1)
        self.assertTrue(posted, "first checkout must post an invoice")
        posted.button_cancel()
        posted.unlink()
        booking.action_reopen()
        return booking

    def test_reopen_unlocks_booking_lines(self):
        """Reopened booking with no invoice must be editable again."""
        co, room = self._setup()
        booking, line = self._booking(co, room)
        booking.action_reserve()
        booking.action_checkin()
        booking.action_checkout()
        line.invalidate_recordset()
        self.assertTrue(line.locked, "checkout must lock the line")
        posted = self.env['account.move'].search([
            ('hotel_booking_id', '=', booking.id),
            ('move_type', '=', 'out_invoice'),
            ('state', '=', 'posted')], limit=1)
        posted.button_cancel()
        posted.unlink()
        booking.action_reopen()
        line.invalidate_recordset()
        self.assertEqual(booking.state, 'check_in')
        self.assertFalse(line.locked,
                         "reopen with no posted invoice must unlock lines")
        self.assertIn(booking.invoice_status, ('to_invoice', 'no_invoice'))
        line.write({'price_unit': 15000.0})
        self.assertEqual(line.price_unit, 15000.0)

    def test_second_checkout_bills_edited_rent(self):
        """Second checkout after reopen invoices the edited quote."""
        co, room = self._setup(name='ReopenS')
        booking, line = self._booking(co, room)
        self._checkout_reopen(booking)
        line.write({'price_unit': 15000.0})
        self.assertEqual(booking.amount_total, 15000.0)
        booking.action_checkout()
        folio = self.env['hotel.folio'].search(
            [('booking_id', '=', booking.id)], limit=1)
        room_lines = folio.line_ids.filtered(
            lambda l: l.product_id.id == room.product_variant_id.id)
        self.assertEqual(len(room_lines), 1,
                         "repost must reuse the folio line, not duplicate")
        self.assertEqual(room_lines[:1].price_unit, 15000.0,
                         "repost must reprice to the edited quote")
        posted = self.env['account.move'].search([
            ('hotel_booking_id', '=', booking.id),
            ('move_type', '=', 'out_invoice'),
            ('state', '=', 'posted')])
        self.assertEqual(len(posted), 1)
        self.assertEqual(posted[:1].amount_total, 15000.0)
        self.assertEqual(posted[:1].amount_total, booking.amount_total,
                         "second invoice must match the edited reservation")
