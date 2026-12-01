# -*- coding: utf-8 -*-
#############################################################################
#
#    Cybrosys Technologies Pvt. Ltd.
#
#    Copyright (C) 2026-TODAY Cybrosys Technologies(<https://www.cybrosys.com>)
#    Author: Cybrosys Techno Solutions(<https://www.cybrosys.com>)
#
#    You can modify it under the terms of the GNU LESSER
#    GENERAL PUBLIC LICENSE (LGPL v3), Version 3.
#
#    This program is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#    GNU LESSER GENERAL PUBLIC LICENSE (LGPL v3) for more details.
#
#    You should have received a copy of the GNU LESSER GENERAL PUBLIC LICENSE
#    (LGPL v3) along with this program.
#    If not, see <http://www.gnu.org/licenses/>.
#
#############################################################################
from datetime import datetime, timedelta
from odoo import _, api, fields, models, tools
from odoo.addons.base.models.avatar_mixin import generate_text_avatar_svg
from odoo.exceptions import ValidationError

from .hotel_business_date import _nights


class RoomBooking(models.Model):
    """Model that handles the hotel room booking and all operations related
     to booking"""
    _name = "room.booking"
    _description = "Hotel Room Reservation"
    _order = "id desc"
    _inherit = ['mail.thread', 'mail.activity.mixin', 'avatar.mixin']

    name = fields.Char(string="Reservation", readonly=True, index=True,
                       default="New", help="Reservation reference")
    company_id = fields.Many2one('res.company', string="Company",
                                 help="Choose the Company",
                                 required=True, index=True,
                                 default=lambda self: self.env.company)
    partner_id = fields.Many2one('res.partner', string="Customer",
                                 help="Customers of hotel",
                                 required=True, index=True, tracking=1,
                                 domain="[('type', '!=', 'private'),"
                                        " ('company_id', 'in', "
                                        "(False, company_id))]")
    date_order = fields.Datetime(string="Order Date",
                                 required=True, copy=False,
                                 help="Creation date of draft/sent orders,"
                                      " Confirmation date of confirmed orders",
                                 default=fields.Datetime.now)
    is_checkin = fields.Boolean(default=False, string="Is Checkin",
                                help="sets to True if the room is occupied")
    maintenance_request_sent = fields.Boolean(default=False,
                                              string="Maintenance Request sent"
                                                     "or Not",
                                              help="sets to True if the "
                                                   "maintenance request send "
                                                   "once")
    checkin_date = fields.Datetime(string="Check In",
                                    help="Date of Checkin",
                                    default=fields.Datetime.now,
                                    tracking=True)
    checkout_date = fields.Datetime(
        string="Check Out", help="Date of Checkout", tracking=True,
        default=lambda self: fields.Datetime.now() + timedelta(
            hours=23, minutes=59, seconds=59))
    actual_checkout_date = fields.Datetime(
        string="Actual Check-Out",
        help="When the guest really left; the booked Check Out above "
             "is never mutated so history and audit stay intact.",
        readonly=True, copy=False)
    hotel_policy = fields.Selection([("prepaid", "On Booking"),
                                     ("manual", "On Check In"),
                                     ("picking", "On Checkout"),
                                     ],
                                    default="manual", string="Hotel Policy",
                                    help="Hotel policy for payment that "
                                         "either the guest has to pay at "
                                         "booking time, check-in "
                                         "or check-out time.", tracking=True)
    duration = fields.Integer(string="Duration in Days",
                               compute='_compute_duration', store=True,
                               readonly=True, tracking=True,
                               help="Nights between check-in and check-out.")
    invoice_button_visible = fields.Boolean(string='Invoice Button Display',
                                            help="Invoice button will be "
                                                 "visible if this button is "
                                                 "True")
    invoice_status = fields.Selection(
        selection=[('no_invoice', 'Nothing To Invoice'),
                   ('to_invoice', 'To Invoice'),
                   ('invoiced', 'Invoiced'),
                   ('paid', 'Paid')], string="Invoice Status",
        help="Status of the Invoice",
        compute='_compute_invoice_count',
        default='no_invoice', tracking=True)
    hotel_invoice_id = fields.Many2one("account.move",
                                       string="Invoice",
                                       help="Indicates the invoice",
                                       copy=False)
    need_service = fields.Boolean(default=False, string="Need Service",
                                  help="Check if a Service to be added with"
                                       " the Booking")
    need_fleet = fields.Boolean(default=False, string="Need Vehicle",
                                help="Check if a Fleet to be"
                                     " added with the Booking")
    need_food = fields.Boolean(default=False, string="Need Food",
                               help="Check if a Food to be added with"
                                    " the Booking")
    need_event = fields.Boolean(default=False, string="Need Event",
                                help="Check if a Event to be added with"
                                     " the Booking")
    service_line_ids = fields.One2many("service.booking.line",
                                       "booking_id",
                                       string="Service",
                                       help="Hotel services details provided to"
                                            "Customer and it will included in "
                                            "the main Invoice.")
    event_line_ids = fields.One2many("event.booking.line",
                                     'booking_id',
                                     string="Event",
                                     help="Hotel event reservation detail.")
    vehicle_line_ids = fields.One2many("fleet.booking.line",
                                       "booking_id",
                                       string="Vehicle",
                                       help="Hotel fleet reservation detail.")
    room_line_ids = fields.One2many("room.booking.line",
                                    "booking_id", string="Room",
                                    help="Hotel room reservation detail.")
    food_order_line_ids = fields.One2many("food.booking.line",
                                          "booking_id",
                                          string='Food',
                                          help="Food details provided"
                                               " to Customer and"
                                               " it will included in the "
                                               "main invoice.", )
    state = fields.Selection(selection=[('draft', 'Draft'),
                                             ('reserved', 'Reserved'),
                                             ('check_in', 'Check In'),
                                             ('check_out', 'Check Out'),
                                             ('cancel', 'Cancelled'),
                                             ('done', 'Done')], string='State',
                              help="State of the Booking. Server-side "
                                   "transitions only (action methods); direct "
                                   "writes are rejected.",
                              default='draft', tracking=True, readonly=True)
    @api.model
    def _default_origin(self):
        """Reception origin by code; first active origin as fallback.

        Table-safe: during module install/upgrade this default can be
        evaluated while the registry is still building tables, before
        ``room.booking.origin`` exists (column init runs before the
        origin model initializes). Return False then; the value is
        supplied on real record creation once the table exists.
        """
        if not tools.sql.table_exists(self.env.cr, 'room_booking_origin'):
            return False
        origin = self.env['room.booking.origin']._by_code('reception')
        return origin or self.env['room.booking.origin'].search(
            [('active', '=', True)], order='sequence, code', limit=1)

    booking_origin_id = fields.Many2one(
        'room.booking.origin',
        string="Origin",
        help="Where the booking came from. Website bookings need "
             "a confirmation/payment call.",
        required=True, default=_default_origin, index=True,
        ondelete='restrict', tracking=True, copy=False)
    booking_origin_code = fields.Char(
        related='booking_origin_id.code', store=True, index=True,
        string="Origin Code",
        help="Technical origin key (reception/website/phone). "
             "Stored so list/kanban visibility and search filters "
             "can compare the code without traversing the Many2one "
             "client-side.")
    invoice_address_id = fields.Many2one(
        comodel_name='res.partner', string="Invoice Address",
        compute='_compute_invoice_address_id', store=True, readonly=False,
        domain="['|', ('company_id', '=', False), "
               "('company_id', '=', company_id)]",
        help="Invoice recipient; defaults to the customer.")
    @api.depends('checkin_date', 'checkout_date')
    def _compute_duration(self):
        for rec in self:
            rec.duration = _nights(rec.checkin_date, rec.checkout_date)

    @api.model
    def _default_pricelist(self):
        """Company pricelist default (search only — never create inside
        a default: creation races under concurrency)."""
        pricelist = self.env['product.pricelist'].search(
            [('company_id', 'in', (False, self.env.company.id))], limit=1)
        return pricelist or False

    # hotel_pos_extension overrides _compute_has_pos_orders with real
    # POS logic; base stays False so the POS page hides without POS.
    has_pos_orders = fields.Boolean(
        compute='_compute_has_pos_orders', string='Has POS Orders',
        help='Indicates if there are POS orders linked to this booking')

    def _compute_has_pos_orders(self):
        for rec in self:
            rec.has_pos_orders = False

    @api.depends('partner_id.name', 'partner_id.avatar_128', 'image_128')
    def _compute_avatar_128(self):
        """Show the customer letter (partner avatar) on reservation cards."""
        for rec in self:
            if rec.image_128:
                rec.avatar_128 = rec.image_128
            elif rec.partner_id and rec.partner_id.avatar_128:
                rec.avatar_128 = rec.partner_id.avatar_128
            elif rec.partner_id and rec.partner_id.name:
                rec.avatar_128 = generate_text_avatar_svg(
                    rec.partner_id.name[:1].upper(), rec.partner_id.name)
            elif rec.name:
                rec.avatar_128 = generate_text_avatar_svg(
                    rec.name[:1].upper(), rec.name)
            else:
                rec.avatar_128 = False

    def _avatar_generate_svg(self):
        self.ensure_one()
        name = (self.partner_id.name if self.partner_id else None) or self.name
        if not name:
            return super()._avatar_generate_svg()
        return generate_text_avatar_svg(name[:1].upper(), name)

    @api.model
    def _company_pricelist(self, company):
        pricelist = self.env['product.pricelist'].search(
            [('company_id', 'in', (False, company.id))], limit=1)
        if not pricelist:
            pricelist = self.env['product.pricelist'].create({
                'name': 'Default %s' % (company.currency_id.name or ''),
                'currency_id': company.currency_id.id,
                'company_id': company.id,
            })
        return pricelist

    pricelist_id = fields.Many2one(comodel_name='product.pricelist',
                                   string="Pricelist",
                                   compute='_compute_pricelist_id',
                                   store=True, readonly=False,
                                   required=True, precompute=True,
                                   default=_default_pricelist,
                                   tracking=1,
                                   help="If you change the pricelist,"
                                        " only newly added lines"
                                        " will be affected.")
    currency_id = fields.Many2one(
        string="Currency", help="This is the Currency used",
        related='pricelist_id.currency_id',
        depends=['pricelist_id.currency_id'],
    )
    folio_count = fields.Integer(compute='_compute_invoice_count',
                                 string="Folio Count",
                                 help="Folios linked to this booking.")
    invoice_count = fields.Integer(compute='_compute_invoice_count',
                                   string="Invoice "
                                          "Count",
                                   help="The number of invoices created")
    payment_count = fields.Integer(compute='_compute_invoice_count',
                                   string="Payment Count",
                                   help="Payments linked to this booking "
                                        "or its folios.")
    deposit_total = fields.Monetary(compute='_compute_invoice_count',
                                   string="Deposits",
                                   help="Deposits (draft/applied) on this "
                                        "booking's folios.")
    deposit_count = fields.Integer(compute='_compute_invoice_count',
                                   string="Deposit Count",
                                   help="Deposit records on this booking's "
                                        "folios.")
    amount_due = fields.Monetary(compute='_compute_invoice_count',
                                 string="Amount Due",
                                 help="Residual of posted invoices linked "
                                      "to this booking or its folios.")
    amount_paid = fields.Monetary(compute='_compute_invoice_count',
                                  string="Paid",
                                  help="Total paid on posted invoices "
                                       "linked to this booking or its "
                                       "folios.")
    amount_invoiced = fields.Monetary(compute='_compute_invoice_count',
                                      string="Invoiced",
                                      help="Total of posted invoices "
                                           "linked to this booking or "
                                           "its folios.")
    amount_untaxed = fields.Monetary(string="Total Untaxed Amount",
                                     help="This indicates the total untaxed "
                                          "amount", store=True,
                                     compute='_compute_amount_untaxed',
                                     tracking=5)
    amount_tax = fields.Monetary(string="Taxes", help="Total Tax Amount",
                                 store=True, compute='_compute_amount_untaxed')
    amount_total = fields.Monetary(string="Total", store=True,
                                   help="The total Amount including Tax",
                                   compute='_compute_amount_untaxed',
                                   tracking=4)
    # Port fix 20.0: breakdown fields must be stored like the totals they share
    # _compute_amount_untaxed with (Odoo 20 rejects mixed store in one compute).
    amount_untaxed_room = fields.Monetary(string="Room Untaxed",
                                          help="Untaxed Amount for Room",
                                          compute='_compute_amount_untaxed',
                                          store=True, tracking=5)
    amount_untaxed_food = fields.Monetary(string="Food Untaxed",
                                          help="Untaxed Amount for Food",
                                          compute='_compute_amount_untaxed',
                                          store=True, tracking=5)
    amount_untaxed_event = fields.Monetary(string="Event Untaxed",
                                            help="Untaxed Amount for Event",
                                            compute='_compute_amount_untaxed',
                                            store=True, tracking=5)
    amount_untaxed_service = fields.Monetary(
        string="Service Untaxed", help="Untaxed Amount for Service",
        compute='_compute_amount_untaxed', store=True, tracking=5)
    amount_untaxed_fleet = fields.Monetary(string="Amount Untaxed",
                                            help="Untaxed amount for Fleet",
                                            compute='_compute_amount_untaxed',
                                            store=True, tracking=5)
    amount_taxed_room = fields.Monetary(string="Rom Tax", help="Tax for Room",
                                        compute='_compute_amount_untaxed',
                                        store=True, tracking=5)
    amount_taxed_food = fields.Monetary(string="Food Tax", help="Tax for Food",
                                        compute='_compute_amount_untaxed',
                                        store=True, tracking=5)
    amount_taxed_event = fields.Monetary(string="Event Tax",
                                          help="Tax for Event",
                                          compute='_compute_amount_untaxed',
                                          store=True, tracking=5)
    amount_taxed_service = fields.Monetary(string="Service Tax",
                                            compute='_compute_amount_untaxed',
                                            store=True,
                                            help="Tax for Service",
                                            tracking=5)
    amount_taxed_fleet = fields.Monetary(string="Fleet Tax",
                                          compute='_compute_amount_untaxed',
                                          store=True, tracking=5)
    amount_total_room = fields.Monetary(string="Total Amount for Room",
                                        compute='_compute_amount_untaxed',
                                        store=True,
                                        help="This is the Total Amount for "
                                             "Room", tracking=5)
    amount_total_food = fields.Monetary(string="Total Amount for Food",
                                        compute='_compute_amount_untaxed',
                                        store=True,
                                        help="This is the Total Amount for "
                                             "Food", tracking=5)
    amount_total_event = fields.Monetary(string="Total Amount for Event",
                                          compute='_compute_amount_untaxed',
                                          store=True,
                                          help="This is the Total Amount for "
                                               "Event", tracking=5)
    amount_total_service = fields.Monetary(
        string="Total Amount for Service",
        compute='_compute_amount_untaxed', store=True,
        help="This is the Total Amount for Service", tracking=5)
    amount_total_fleet = fields.Monetary(string="Total Amount for Fleet",
                                        compute='_compute_amount_untaxed',
                                        store=True,
                                        help="This is the Total Amount for "
                                             "Fleet", tracking=5)
    @api.model
    def _resolve_pricelist(self, partner, company):
        """Pricelist for a partner/company: partner property first,
        else a company-currency pricelist (created if missing)."""
        pricelist = partner.with_company(
            company).property_product_pricelist
        if not pricelist:
            pricelist = self._company_pricelist(company)
        return pricelist

    @api.model
    def _search_pricelist(self, partner, company):
        """Search-only variant for computes (no creation inside a
        computed field)."""
        pricelist = partner.with_company(
            company).property_product_pricelist
        if not pricelist:
            pricelist = self.env['product.pricelist'].search(
                [('company_id', 'in', (False, company.id))], limit=1)
        return pricelist

    @api.model_create_multi
    def create(self, vals_list):
        """Sequence Generation + pricelist fill (stored computed fields
        INSERT before computing, so a required computed field must be
        present in vals or the INSERT hits NOT NULL)."""
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'room.booking')
            if not vals.get('pricelist_id'):
                company = self.env['res.company'].browse(
                    vals.get('company_id')) or self.env.company
                if vals.get('partner_id'):
                    partner = self.env['res.partner'].browse(
                        vals['partner_id'])
                    if partner.exists():
                        vals['pricelist_id'] = self._resolve_pricelist(
                            partner, company).id
                if not vals.get('pricelist_id'):
                    vals['pricelist_id'] = self._company_pricelist(
                        company).id
        return super().create(vals_list)

    @api.depends('partner_id', 'company_id')
    def _compute_invoice_address_id(self):
        """Computes the invoice address from the customer, falling
        back to the customer itself (never False)."""
        for order in self:
            address = False
            if order.partner_id:
                address = order.partner_id.address_get(
                    ['invoice', 'contact']).get('invoice')
            order.invoice_address_id = address or order.partner_id

    def _get_folios(self, state=False):
        """Folios of these bookings, optionally filtered by state."""
        domain = [('booking_id', 'in', self.ids)]
        if state:
            domain.append(('state', '=', state))
        return self.env['hotel.folio'].search(domain)

    def _move_domain(self):
        """Domain covering moves/payments linked to this booking directly
        or via any of its folios (OR-fallback when no folios exist)."""
        self.ensure_one()
        folio_ids = self._get_folios().ids
        if folio_ids:
            return ['|', ('hotel_booking_id', '=', self.id),
                    ('hotel_folio_id', 'in', folio_ids)]
        return [('hotel_booking_id', '=', self.id)]

    def _ensure_folio(self):
        """Find-or-create the open folio for this booking (room scope).

        Copies partner, company and hotel_policy (policy_snapshot) so the
        statement banner stays frozen even if the booking policy changes.

        After a folio split the booking links two open folios (source +
        target share booking_id). Prefer the folio whose partner matches
        the booking so room nights keep posting to the original guest's
        folio; fall back to the oldest open folio for determinism
        (folio _order is id desc, so [:1] alone would pick the newest).
        """
        self.ensure_one()
        folios = self._get_folios('open')
        if folios:
            mine = folios.filtered(
                lambda f: f.partner_id.id == self.partner_id.id)
            folio = (mine.sorted('id')[:1] or folios.sorted('id')[:1])
            return folio
        folio = self.env['hotel.folio'].create({
            'partner_id': self.partner_id.id,
            'booking_id': self.id,
            'company_id': self.company_id.id,
            'policy_snapshot': self.hotel_policy or False,
        })
        self.message_post(
            body="Folio %s created (policy %s)."
            % (folio.id, folio.policy_snapshot or '-'))
        return folio

    def _payment_domain(self):
        """Alias of _move_domain (payments share the move link domain)."""
        return self._move_domain()

    def _compute_invoice_count(self):
        """Compute invoice/payment/deposit counts, amounts and status
        via booking + folio links.

        Deposits are cash already collected (Dr cash / Cr liability),
        so they count as paid and net the displayed due. The folio
        statement is the source of truth for the same netting; this
        mirrors it at booking level. Only cash actually received
        nets here: collect/apply reverse against a posted invoice at
        once and settle reverses the rest, so reversed deposits
        already shrink the residual. Uncollected promises never net.
        """
        for record in self:
            domain = record._move_domain()
            folios = record._get_folios()
            folio_ids = folios.ids
            # Count only (no content): the booking form renders for
            # reception, who has no direct journal access.
            Move = self.env['account.move'].sudo()
            record.folio_count = len(folio_ids)
            record.invoice_count = Move.search_count(domain)
            posted = Move.search(domain + [('move_type', '=', 'out_invoice'),
                                           ('state', '=', 'posted')])
            record.payment_count = self.env['account.payment'].sudo() \
                .search_count(domain)
            deposits = folios.mapped('deposit_ids').filtered(
                lambda d: d.payment_move_id and not d.move_id
                and d.state in ('draft', 'applied'))
            record.deposit_count = len(deposits)
            record.deposit_total = sum(deposits.mapped('amount'))
            invoice_paid = sum(
                m.amount_total - m.amount_residual for m in posted)
            invoice_due = sum(posted.mapped('amount_residual'))
            record.amount_paid = invoice_paid + record.deposit_total
            record.amount_due = max(0.0, invoice_due - record.deposit_total)
            record.amount_invoiced = sum(posted.mapped('amount_total'))
            if posted:
                if all(m.payment_state == 'paid' for m in posted):
                    record.invoice_status = 'paid'
                else:
                    record.invoice_status = 'invoiced'
            elif folio_ids and self.env['hotel.folio.line'].search_count(
                    [('folio_id', 'in', folio_ids)]):
                record.invoice_status = 'to_invoice'
            else:
                record.invoice_status = 'no_invoice'

    def get_bill_deposits_total(self):
        """Deposits collected toward this booking's printed bill.

        Includes applied deposits even after their liability reversal
        already netted the invoice, so the guest can trace the cash on
        the bill. Refunded, cancelled and forfeited deposits no longer
        stand against the bill and drop out. Display only: amount_paid
        already includes this cash, so never subtract it from Total.
        """
        self.ensure_one()
        return sum(
            d.amount for d in self._get_folios().mapped('deposit_ids')
            if d.payment_move_id and d.state in ('draft', 'applied'))

    def get_bill_balance_due(self):
        """Balance due as printed on the combined/folio bill.

        The printed Total is the quoted lines plus settled POS, not the
        residual of posted invoices. Before invoicing that residual is
        zero, so using it made the bill say "Balance Due 0" while the
        guest still owed the stay (or the stay minus deposits). Cash
        actually received is amount_paid (invoice payments plus
        collected deposits), so the printed due is Total - paid,
        floored at zero for overpayments.
        """
        self.ensure_one()
        return max(0.0, self.get_bill_summary_total() - self.amount_paid)

    @api.depends('partner_id', 'company_id')
    def _compute_pricelist_id(self):
        """Computes PriceList (search only; creation happens in
        create()/write() so computes stay side-effect free)."""
        for order in self:
            if order.pricelist_id:
                continue
            company = order.company_id or self.env.company
            pricelist = self._search_pricelist(order.partner_id, company) \
                if order.partner_id else self.env[
                    'product.pricelist'].search(
                        [('company_id', 'in', (False, company.id))],
                        limit=1)
            order.pricelist_id = pricelist or order.pricelist_id

    @api.depends('room_line_ids.price_subtotal', 'room_line_ids.price_tax',
                 'room_line_ids.price_total',
                 'food_order_line_ids.price_subtotal',
                 'food_order_line_ids.price_tax',
                 'food_order_line_ids.price_total',
                 'service_line_ids.price_subtotal',
                 'service_line_ids.price_tax', 'service_line_ids.price_total',
                 'vehicle_line_ids.price_subtotal',
                 'vehicle_line_ids.price_tax', 'vehicle_line_ids.price_total',
                 'event_line_ids.price_subtotal', 'event_line_ids.price_tax',
                 'event_line_ids.price_total',
                 )
    def _compute_amount_untaxed(self):
        """Pure totals over booking lines (no invoice queries, no
        side effects — safe inside @api.depends)."""
        for record in self:
            # Rooms
            record.amount_untaxed_room = sum(
                record.room_line_ids.mapped('price_subtotal'))
            record.amount_taxed_room = sum(
                record.room_line_ids.mapped('price_tax'))
            record.amount_total_room = sum(
                record.room_line_ids.mapped('price_total'))
            # Food
            record.amount_untaxed_food = sum(
                record.food_order_line_ids.mapped('price_subtotal'))
            record.amount_taxed_food = sum(
                record.food_order_line_ids.mapped('price_tax'))
            record.amount_total_food = sum(
                record.food_order_line_ids.mapped('price_total'))
            # Service
            record.amount_untaxed_service = sum(
                record.service_line_ids.mapped('price_subtotal'))
            record.amount_taxed_service = sum(
                record.service_line_ids.mapped('price_tax'))
            record.amount_total_service = sum(
                record.service_line_ids.mapped('price_total'))
            # Fleet
            record.amount_untaxed_fleet = sum(
                record.vehicle_line_ids.mapped('price_subtotal'))
            record.amount_taxed_fleet = sum(
                record.vehicle_line_ids.mapped('price_tax'))
            record.amount_total_fleet = sum(
                record.vehicle_line_ids.mapped('price_total'))
            # Event
            record.amount_untaxed_event = sum(
                record.event_line_ids.mapped('price_subtotal'))
            record.amount_taxed_event = sum(
                record.event_line_ids.mapped('price_tax'))
            record.amount_total_event = sum(
                record.event_line_ids.mapped('price_total'))

            record.amount_untaxed = (record.amount_untaxed_room
                                     + record.amount_untaxed_food
                                     + record.amount_untaxed_fleet
                                     + record.amount_untaxed_event
                                     + record.amount_untaxed_service)
            record.amount_tax = (record.amount_taxed_room
                                 + record.amount_taxed_food
                                 + record.amount_taxed_fleet
                                 + record.amount_taxed_event
                                 + record.amount_taxed_service)
            # Modules roll further charges in here (POS extension adds
            # settled outlet orders) so the headline Total always
            # matches the combined bill.
            extra_untaxed, extra_tax = record._additional_amounts()
            record.amount_untaxed += extra_untaxed
            record.amount_tax += extra_tax
            record.amount_total = record.amount_untaxed + record.amount_tax

    def _additional_amounts(self):
        """Extra (untaxed, tax) rolled into the booking headline totals.

        Base contributes nothing. hotel_pos_extension overrides this
        to add settled POS orders so Total matches the combined bill.
        Plain method (no compute): the caller compute declares the
        triggers; extenders re-declare _compute_amount_untaxed with
        their own depends.
        """
        self.ensure_one()
        return 0.0, 0.0

    def _clear_if_not_needed(self, flag, field_name):
        """Unlink cleared booking lines when their need-flag is off."""
        lines = self[field_name]
        if not flag and lines and self.state in (
                'draft', 'reserved', 'check_in'):
            self[field_name] = [(2, line.id, 0) for line in lines
                                if line.id]

    @api.onchange('need_food')
    def _onchange_need_food(self):
        """Unlink Food Booking Line if Need Food is false"""
        self._clear_if_not_needed(self.need_food, 'food_order_line_ids')

    @api.onchange('need_service')
    def _onchange_need_service(self):
        """Unlink Service Booking Line if Need Service is False"""
        self._clear_if_not_needed(self.need_service, 'service_line_ids')

    @api.onchange('need_fleet')
    def _onchange_need_fleet(self):
        """Unlink Fleet Booking Line if Need Fleet is False"""
        self._clear_if_not_needed(self.need_fleet, 'vehicle_line_ids')

    @api.onchange('need_event')
    def _onchange_need_event(self):
        """Unlink Event Booking Line if Need Event is False"""
        self._clear_if_not_needed(self.need_event, 'event_line_ids')

    @api.onchange('food_order_line_ids', 'room_line_ids',
                  'service_line_ids', 'vehicle_line_ids', 'event_line_ids')
    def _onchange_room_line_ids(self):
        """Reset the invoice flag when lines change."""
        self.invoice_button_visible = False

    _STATE_TRANSITIONS = {
        'draft': ('reserved', 'cancel'),
        'reserved': ('check_in', 'cancel'),
        'check_in': ('check_out',),
        'check_out': ('done', 'check_in'),
        'cancel': (),
        'done': (),
    }

    def _check_transition(self, target):
        for rec in self:
            allowed = self._STATE_TRANSITIONS.get(rec.state, ())
            if target not in allowed:
                raise ValidationError(
                    _("Cannot move booking %s from %s to %s.")
                    % (rec.name, rec.state, target))

    def write(self, vals):
        """State is server-authoritative: only action methods move it.
        Pricelist follows the customer unless explicitly set."""
        if 'state' in vals and not self.env.context.get(
                'hotel_allow_state_write'):
            raise ValidationError(
                _("State changes must go through Reserve / Check-In / "
                  "Check-Out / Done / Cancel actions."))
        if ('partner_id' in vals or 'company_id' in vals) \
                and 'pricelist_id' not in vals:
            for rec in self:
                partner = self.env['res.partner'].browse(
                    vals.get('partner_id', rec.partner_id.id))
                company = self.env['res.company'].browse(
                    vals.get('company_id', rec.company_id.id))
                if partner.exists() and company.exists():
                    vals = dict(
                        vals,
                        pricelist_id=self._resolve_pricelist(
                            partner, company).id)
                    break
        return super().write(vals)

    def _room_held_elsewhere(self, room, states=('reserved', 'check_in')):
        """True if another booking actively holds this room."""
        return bool(self.env['room.booking.line'].search([
            ('room_id', '=', room.id),
            ('booking_id.state', 'in', list(states)),
            ('booking_id', 'not in', self.ids),
        ], limit=1))

    def _release_rooms(self):
        """Free rooms no other active booking holds (status + flag kept
        in sync — single writer)."""
        rooms = self.mapped('room_line_ids.room_id')
        for room in rooms:
            if not self._room_held_elsewhere(room):
                # System side-effect of the booking flow (reception has
                # no direct room write): sudo only this status flip.
                room.sudo().write(
                    {'status': 'available', 'is_room_avail': True})

    def _hold_rooms(self, status):
        for room in self.mapped('room_line_ids.room_id'):
            # Same sudo-scoped status flip as _release_rooms.
            room.sudo().write({'status': status, 'is_room_avail': False})

    @api.model
    def _check_room_available(self, room, checkin, checkout,
                              ignore_booking=False):
        """Server-side availability: overlap + OOO + dirty. View domains
        are UX only; this is the enforcement point."""
        booking_domain = [
            ('room_id', '=', room.id),
            ('booking_id.state', 'in', ('reserved', 'check_in')),
            ('checkin_date', '<', checkout),
            ('checkout_date', '>', checkin),
        ]
        if ignore_booking:
            booking_domain.append(('booking_id', '!=', ignore_booking.id))
        clash = self.env['room.booking.line'].search(booking_domain,
                                                     limit=1)
        if clash:
            raise ValidationError(
                _("Room %s is already booked %s - %s (booking %s).")
                % (room.display_name, clash.checkin_date,
                   clash.checkout_date, clash.booking_id.name))
        ooo = self.env['maintenance.request'].search([
            ('type', '=', 'room'),
            ('state', 'not in', ('done', 'cancel')),
            ('room_maintenance_ids', 'in', room.id),
        ], limit=1)
        if ooo:
            raise ValidationError(
                _("Room %s is out of order (%s).")
                % (room.display_name, ooo.sequence or ooo.name))
        dirty = self.env['cleaning.request'].search([
            ('cleaning_type', '=', 'room'),
            ('room_id', '=', room.id),
            ('state', 'not in', ('done',)),
            '|', ('room_status', '=', False),
            ('room_status', 'not in', ('clean', 'inspected')),
        ], limit=1)
        if dirty:
            raise ValidationError(
                _("Room %s is dirty (%s); clean it first.")
                % (room.display_name, dirty.sequence))

    @api.constrains("room_line_ids")
    def _check_duplicate_folio_room_line(self):
        """
        This method is used to validate the room_lines.
        ------------------------------------------------
        @param self: object pointer
        @return: raise warning depending on the validation
        """
        for record in self:
            # Create a set of unique ids
            ids = set()
            for line in record.room_line_ids:
                if line.room_id.id in ids:
                    raise ValidationError(
                        (
                            """Room Entry Duplicates Found!, """
                            """You Cannot Book "%s" Room More Than Once!"""
                        )
                        % line.room_id.name
                    )
                ids.add(line.room_id.id)

    def action_reserve(self):
        """Button Reserve Function"""
        for record in self:
            record._check_transition('reserved')
            if not record.room_line_ids:
                raise ValidationError(("Please Enter Room Details"))
            if not record.checkin_date or not record.checkout_date \
                    or record.checkout_date <= record.checkin_date:
                raise ValidationError(
                    ("Check-out must be after check-in."))
            for line in record.room_line_ids:
                self._check_room_available(
                    line.room_id, line.checkin_date, line.checkout_date,
                    ignore_booking=record)
            record._hold_rooms('reserved')
            record.room_line_ids._compute_rate_snapshot()
            record.with_context(hotel_allow_state_write=True).write(
                {"state": "reserved"})
            record._ensure_folio()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'success',
                'message': "Rooms reserved Successfully!",
                'next': {'type': 'ir.actions.act_window_close'},
            }
        }

    def action_cancel(self):
        """
        @param self: object pointer
        """
        for record in self:
            record._check_transition('cancel')
            folios = record._get_folios()
            open_folios = folios.filtered(lambda f: f.state == 'open')
            if open_folios.mapped('deposit_ids').filtered(
                    lambda d: d.state in ('draft', 'applied')):
                raise ValidationError(
                    _("Cannot cancel booking %s: its folio holds "
                      "deposits; refund or settle them first.")
                    % record.name)
            domain = record._move_domain()
            posted = self.env['account.move'].search(
                domain).filtered(lambda m: m.state == 'posted')
            if posted:
                raise ValidationError(
                    _("Cannot cancel booking %s: posted invoices exist "
                      "(%s).") % (record.name, ', '.join(
                          posted.mapped(lambda m: m.name or 'Draft'))))
            for folio in open_folios:
                folio._assert_no_posted(
                    _("Cannot cancel booking %s: folio %s is not "
                      "voidable (posted invoices exist).")
                    % (record.name, folio.id))
                folio.action_void()
            record._release_rooms()
            record.with_context(hotel_allow_state_write=True).write(
                {"state": "cancel"})

    def action_cancel_no_show(self, hotel_date=None):
        """Cancel a stale reserved booking under the company policy.

        no_charge behaves exactly like action_cancel. Charging
        policies post first (fee) or consume (forfeit) money BEFORE
        any guard can abort, so a failed cancel never leaves a stray
        charge: posted invoices still block the cancel and the
        booking stays reserved for staff. Folios carrying charge
        lines stay open for settlement; only lineless folios void.
        """
        for record in self:
            policy = (record.company_id.no_show_policy or 'no_charge')
            if policy == 'no_charge':
                record.action_cancel()
                continue
            record._check_transition('cancel')
            posted = self.env['account.move'].search(
                record._move_domain()).filtered(
                    lambda m: m.state == 'posted')
            if posted:
                raise ValidationError(
                    _("Cannot cancel booking %s: posted invoices exist "
                      "(%s).") % (record.name, ', '.join(
                          posted.mapped(lambda m: m.name or 'Draft'))))
            folios = record._get_folios()
            open_folios = folios.filtered(lambda f: f.state == 'open')
            if open_folios.mapped('deposit_ids').filtered(
                    lambda d: d.state == 'applied'):
                raise ValidationError(
                    _("Cannot cancel booking %s: its folio holds "
                      "applied deposits; refund or settle them first.")
                    % record.name)
            if policy == 'forfeit_deposit':
                for folio in open_folios:
                    for deposit in folio.deposit_ids.filtered(
                            lambda d: d.state == 'draft'
                            and d.payment_move_id):
                        deposit.action_forfeit(
                            reason="no-show %s" % record.name)
                    for deposit in folio.deposit_ids.filtered(
                            lambda d: d.state == 'draft'
                            and not d.payment_move_id):
                        deposit.action_cancel_draft()
            elif policy == 'first_night':
                record._post_no_show_fee(
                    hotel_date or fields.Date.today())
            for folio in open_folios:
                if not folio.line_ids:
                    folio._assert_no_posted(
                        _("Cannot cancel booking %s: folio %s is not "
                          "voidable.") % (record.name, folio.id))
                    folio.action_void()
            record._release_rooms()
            record.with_context(hotel_allow_state_write=True).write(
                {"state": "cancel"})

    def _post_no_show_fee(self, day):
        """Post one night at the booking rate to the booking folio.

        Zero/negative engine nets mean unconfigured rates, not free
        rooms: fall back to the room-line rent so the house never
        writes off a no-show for nothing.
        """
        self.ensure_one()
        charge = self.env['hotel.charge.service']
        company = self.company_id
        day = fields.Date.to_date(day) if day else fields.Date.today()
        charge._check_open_day(day, company)
        folio = self._ensure_folio()
        rline = self.room_line_ids[:1]
        if not rline:
            raise ValidationError(
                _("No-show %s has no room lines to charge.")
                % self.name)
        product = (company.no_show_fee_product_id
                   or rline.room_id.product_variant_id)
        if not product:
            raise ValidationError(
                _("No-show %s: no fee product and room %s has no "
                  "product.") % (self.name,
                                 rline.room_id.display_name))
        plan = self.env['hotel.rate.plan']._plan_for_booking(self)
        if plan:
            anchor = rline.checkin_date.date() \
                if rline.checkin_date else day
            try:
                price = self.env['hotel.rate.engine'].price_detailed(
                    rline.room_id.id, anchor, plan.id,
                    adults=rline.adults or 0,
                    children=rline.children or 0,
                    board=rline.meal_plan or self.meal_plan or 'RO',
                    booking=self)['net']
            except ValidationError:
                price = 0.0
            if not price or price <= 0.0:
                price = rline.price_unit or 0.0
        else:
            price = rline.price_unit or 0.0
        line = charge.post_charge(
            folio.id, product.id, 1, price, 'to_guest',
            hotel_date=day, room_template_id=rline.room_id.id,
            booking_line_id=rline.id, source='no_show')
        folio.message_post(
            body="No-show fee posted: 1 night of %s for missed "
            "check-in %s." % (
                rline.room_id.display_name,
                rline.checkin_date.date()
                if rline.checkin_date else '?'))
        return line

    def action_maintenance_request(self):
        """
        Function that handles the maintenance request
        """
        rooms = self.mapped('room_line_ids.room_id')
        if not rooms:
            raise ValidationError(("Please Enter Room Details"))
        existing = self.env['maintenance.request'].search([
            ('type', '=', 'room'),
            ('state', 'not in', ('done', 'cancel')),
            ('room_maintenance_ids', 'in', rooms.ids),
        ], limit=1)
        if existing:
            raise ValidationError(
                _("An open maintenance request already covers these "
                  "rooms (%s).") % (existing.sequence or existing.name))
        self.env['maintenance.request'].with_company(
            self.company_id).sudo().create({
                'name': 'Maintenance Request - %s' % self.name,
                'date': fields.Date.today(),
                'state': 'draft',
                'type': 'room',
                'room_maintenance_ids': rooms.ids,
                'is_hotel': True,
            })
        self.maintenance_request_sent = True
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'success',
                'message': "Maintenance Request Sent Successfully",
                'next': {'type': 'ir.actions.act_window_close'},
            }
        }

    def action_done(self):
        """Button action_confirm function"""
        for record in self:
            record._check_transition('done')
            folio_ids = record._get_folios().ids
            # sudo(): reception has no journal access, so a plain search
            # would see zero moves and let an unpaid Done slip through.
            moves = self.env['account.move'].sudo().search(
                record._move_domain()
                + [('move_type', '=', 'out_invoice')])
            unpaid_moves = moves.filtered(
                lambda m: m.state == 'posted'
                and m.payment_state in ('not_paid', 'partial'))
            has_ledger = bool(self.env['hotel.city.ledger'].sudo().search(
                [('folio_id', 'in', folio_ids), ('state', '=', 'open')],
                limit=1)) if folio_ids else False
            if unpaid_moves and not has_ledger:
                invoice_names = ', '.join(
                    unpaid_moves.mapped(lambda m: m.name or 'Draft'))
                raise ValidationError(
                    ('Your Invoice (%s) is Due for Payment.')
                    % invoice_names)
            record._release_rooms()
            record.with_context(hotel_allow_state_write=True).write(
                {"state": "done", "is_checkin": False})
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'success',
                'message': "Booking Checked Out Successfully!",
                'next': {'type': 'ir.actions.act_window_close'},
            }
        }

    def action_checkout(self):
        """Check out billing the full stay (default).

        Auto-posts every missing night in the booked range, charges
        pending ancillaries, frees rooms, stamps the actual checkout
        time, auto-posts the folio invoice. Future folio lines are
        kept: the invoice covers the whole booked stay. The booked
        line dates are never mutated. A folio with no uninvoiced
        charges posts nothing (no empty invoice) but checkout still
        proceeds; the cashier voids the folio separately."""
        return self._do_checkout(clear_future=False)

    def action_checkout_consumed_only(self):
        """Check out billing consumed nights only (early checkout).

        Cog-menu variant: posts only nights up to the current business
        day, then clears uninvoiced future folio lines. Past charges
        stay for invoicing. Same invoice/state flow as the default.
        """
        return self._do_checkout(clear_future=True)

    def _do_checkout(self, clear_future=False):
        for record in self:
            record._check_transition('check_out')
            record._auto_post_stay_nights(only_consumed=clear_future)
            record._charge_pending_ancillaries(quiet=True)
            if clear_future:
                record._clear_future_folio_lines()
            record._release_rooms()
            record.with_context(hotel_allow_state_write=True).write({
                "state": "check_out",
                "actual_checkout_date": fields.Datetime.now(),
            })
            record._ensure_folio()
            posted_any = False
            for folio in record._get_folios('open'):
                # Same canonical pending definition as the folio
                # invoice path: post when there is anything new to
                # bill OR an unposted draft waiting (a preview draft
                # must still post, never silently skip). Only a folio
                # with neither is truly empty.
                if not folio._pending_lines() and not folio._open_draft():
                    continue
                posted_move = folio.action_post_invoice()
                record.message_post(
                    body="Checkout posted %s for folio %s."
                    % (posted_move.name or posted_move.id, folio.name))
                posted_any = True
            if not posted_any:
                record.message_post(
                    body="Checkout with no uninvoiced charges; "
                         "no invoice posted.")
            # invoice_status is non-stored so the stored room-line
            # locked flag won't recompute on its own; flush it here.
            # First post is the only False->True transition. Settle
            # pending recomputes first (while lines are unlocked) so a
            # later flush never trips _check_locked, then invalidate the
            # possibly-cached pre-post status before flushing the lock.
            record.flush_recordset()
            record.invalidate_recordset(['invoice_status'])
            record.room_line_ids._compute_locked()

    def action_reopen(self):
        """Back out of an accidental checkout (check_out -> check_in).

        Allowed only while nothing is posted: any posted linked move
        (invoice, entry, deposit reversal) means money moved and the
        fix is a credit note, not a state flip. Draft auto-invoices
        are cancelled, not blocking. Rooms are re-held with a fresh
        availability check since checkout released them.
        """
        self.ensure_one()
        self._check_transition('check_in')
        folio_ids = self._get_folios().ids
        domain = self._move_domain()
        moves = self.env['account.move'].sudo().search(domain)
        posted = moves.filtered(lambda m: m.state == 'posted')
        if posted:
            raise ValidationError(
                _("Cannot reopen %s: %s already posted; "
                  "credit or reverse it first.")
                % (self.name, ', '.join(
                    posted.mapped(lambda m: m.name or 'Draft'))))
        for draft in moves.filtered(lambda m: m.state == 'draft'):
            draft.button_cancel()
        collected = self.env['hotel.deposit'].search([
            ('folio_id', 'in', folio_ids or [0]),
            ('payment_move_id', '!=', False),
            ('state', '!=', 'refunded'),
        ])
        if collected:
            raise ValidationError(
                _("Cannot reopen %s: deposits already collected; "
                  "refund them first.") % self.name)
        for rline in self.room_line_ids:
            self._check_room_available(
                rline.room_id, rline.checkin_date,
                rline.checkout_date, ignore_booking=self)
        self._hold_rooms('occupied')
        self.with_context(hotel_allow_state_write=True).write({
            'state': 'check_in', 'is_checkin': True,
            'actual_checkout_date': False,
        })
        # invoice_status is non-stored so the stored room-line
        # locked flag won't recompute on its own (same staleness
        # _do_checkout flushes against). Recompute here, otherwise
        # the lines stay locked after a reopen with no posted
        # invoice and reception can no longer edit rates.
        self.flush_recordset()
        self.invalidate_recordset(['invoice_status'])
        self.room_line_ids._compute_locked()
        self.message_post(body="Checkout reversed; back to Check-In.")
        return True

    def _auto_post_stay_nights(self, only_consumed=False):
        """Post room nights missing from the folio.

        Full-stay default (only_consumed=False) posts every night in
        the booked range so the invoice always covers the stay even
        when room charges were never manually posted. The consumed-only variant
        (early checkout) caps each line at the current business day so
        future nights are never posted in the first place.
        post_stay_nights dedups on (folio, product, hotel date, room),
        so audit-posted nights are skipped and re-runs are safe. Rate
        failures raise while still check_in (rooms held, nothing
        stranded).
        """
        self.ensure_one()
        folio = self._ensure_folio()
        plan = self.env['hotel.rate.plan']._plan_for_booking(self)
        if not plan:
            self.message_post(body="Checkout auto-post skipped: no rate plan.")
            return self.env['hotel.folio.line'].browse()
        today = self.env['hotel.business.date']._current_day(
            self.company_id) if only_consumed else False
        lines = self.env['hotel.folio.line'].browse()
        engine = self.env['hotel.rate.engine']
        for rline in self.room_line_ids:
            if not rline.room_id or not rline.checkin_date \
                    or not rline.checkout_date:
                continue
            date_from = rline.checkin_date.date()
            date_to = rline.checkout_date.date()
            if today and date_to > today:
                if today <= date_from:
                    continue
                date_to = today
            try:
                posted = engine.post_stay_nights(
                    folio.id, rline.room_id.id,
                    fields.Date.to_string(date_from),
                    fields.Date.to_string(date_to),
                    plan.id, adults=rline.adults or 0,
                    children=rline.children or 0,
                    board=rline.meal_plan or self.meal_plan or 'RO',
                    # Negotiated locked rent (receptionist quote) wins
                    # over the engine rate; unset lines fall back to
                    # engine pricing as before.
                    locked_unit_price=rline.price_unit or None)
            except ValidationError as e:
                raise ValidationError(
                    _("Checkout blocked for %s: %s has no rate "
                      "for the stay; price it before checkout. "
                      "Detail: %s")
                    % (self.name, rline.room_id.display_name,
                       str(e))) from e
            lines |= posted
        if lines:
            self.message_post(
                body="Checkout auto-posted %d night line(s)."
                % len(lines))
        return lines

    def _clear_future_folio_lines(self):
        """Delete open-folio lines past today not yet invoiced.

        Early-checkout cleanup: future charges (hotel_date > today)
        with no invoiced qty and no lock are removed; consumed nights
        stay for invoicing. Each affected folio gets a chatter note.
        """
        self.ensure_one()
        today = self.env['hotel.business.date']._current_day(
            self.company_id)
        folios = self._get_folios('open')
        for folio in folios:
            lines = self.env['hotel.folio.line'].search([
                ('folio_id', '=', folio.id),
                ('hotel_date', '>', today),
                ('invoiced_qty', '=', 0),
                ('locked', '=', False),
            ])
            if not lines:
                continue
            dates = sorted({str(line.hotel_date) for line in lines})
            count = len(lines)
            lines.unlink()
            folio.message_post(
                body="Early checkout cleared %d future uninvoiced "
                     "line(s) (%s)." % (count, ', '.join(dates)))

    def action_invoice(self):
        """Retired parallel path: folio unification owns invoicing.

        Kept as a stub for compat; raises with a redirect message instead
        of double-billing. Use the booking folio's draft/post/settle flow.
        """
        self.ensure_one()
        folio = self._get_folios()[:1]
        hint = ("folio %s" % folio.id) if folio else "reserve first"
        raise ValidationError(
            _("Booking invoices retired; use %s "
              "action_generate_draft_invoice / action_post_invoice / "
              "action_settle (no double-billing).") % hint)

    def action_view_folio(self):
        """Open this booking's folios (single -> form, multi -> list)."""
        self.ensure_one()
        folios = self._get_folios()
        if len(folios) == 1:
            return {
                'type': 'ir.actions.act_window',
                'name': 'Folio',
                'res_model': 'hotel.folio',
                'view_mode': 'form',
                'res_id': folios.id,
                'context': {'create': False}
            }
        return {
            'type': 'ir.actions.act_window',
            'name': 'Folios',
            'res_model': 'hotel.folio',
            'view_mode': 'list,form',
            'domain': [('id', 'in', folios.ids)],
            'context': {'create': False}
        }

    def _charge_pending_ancillaries(self, quiet=False):
        """Post unposted service/food/fleet/event lines to the open folio.

        Idempotent: only lines with folio_line_id == False are posted.
        Returns the posted count. Chatters unless quiet (checkout
        calls quiet so a no-ancillary stay leaves no noise); the
        manual button announces including the nothing-new case.
        """
        self.ensure_one()
        folio = self._ensure_folio()
        today = fields.Date.today()
        charger = self.env['hotel.charge.service']
        pending = []
        for field_name, source in (
                ('service_line_ids', 'service'),
                ('food_order_line_ids', 'food'),
                ('vehicle_line_ids', 'fleet'),
                ('event_line_ids', 'event')):
            for line in self[field_name].filtered(
                    lambda l: not l.folio_line_id):
                pending.append((line, source))
        count = 0
        for line, source in pending:
            product = line._charge_product()
            folio_line = charger.post_charge(
                folio.id, product.id, line.uom_qty or 1.0,
                line.price_unit, 'to_guest',
                hotel_date=today, source=source)
            if line.tax_ids:
                folio_line.write(
                    {'tax_ids': [(6, 0, line.tax_ids.ids)]})
            line.write({'folio_line_id': folio_line.id})
            count += 1
        if count and not quiet:
            self.message_post(
                body="Charged %d ancillary line(s) to folio %s."
                % (count, folio.id))
        return count

    def action_charge_ancillaries(self):
        """Manual mid-stay charge; checkout sweeps leftovers itself."""
        self.ensure_one()
        if self.state != 'check_in':
            raise ValidationError(
                _("Ancillaries can only be charged in Check-In state "
                  "(booking %s is %s).") % (self.name, self.state))
        if self.company_id.id != self.env.company.id:
            raise ValidationError(
                _("Booking %s belongs to %s; charge from that company.")
                % (self.name, self.company_id.display_name))
        count = self._charge_pending_ancillaries()
        folio = self._ensure_folio()
        if not count:
            self.message_post(
                body="Charge Ancillaries: nothing new to post "
                     "to folio %s." % folio.id)
        return {
            'type': 'ir.actions.act_window',
            'name': 'Folio',
            'res_model': 'hotel.folio',
            'view_mode': 'form',
            'res_id': folio.id,
        }

    def action_view_invoices(self):
        """Method for Returning invoice View (booking + folio invoices)."""
        self.ensure_one()
        domain = self._move_domain()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Invoices',
            'view_mode': 'list,form',
            'res_model': 'account.move',
            'domain': domain,
            'context': {'create': False}
        }

    def action_view_payments(self):
        """Open payments linked to this booking directly or via folios."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Payments',
            'view_mode': 'list,form',
            'res_model': 'account.payment',
            'domain': self._payment_domain(),
            'context': {'create': False}
        }

    def action_register_payment(self):
        """Booking-level Register Payment: pay all dues invoices at once.

        Collects posted unpaid out_invoices across the booking's open
        AND settled folios (settle posts the invoice without collecting
        cash, so dues normally live on settled folios after checkout).
        Void folios are ignored. A booking with no folios at all still
        reports "Reserve first"; a booking whose folios simply have no
        dues reports "No unpaid...". All dues moves go into a single
        account.payment.register wizard so one payment settles every
        invoice linked to the stay, including split-bill targets that
        share this booking (core batches the wizard per partner, so
        mixed-partner dues yield one payment each, never crossed).
        """
        self.ensure_one()
        folios = self._get_folios()
        if not folios:
            raise ValidationError("Reserve first: no folio for booking %s."
                                  % self.name)
        payable = folios.filtered(lambda f: f.state in ('open', 'settled'))
        moves = payable._unpaid_invoice_moves()
        if not moves:
            states = ', '.join(sorted(set(payable.mapped('state'))))
            raise ValidationError(
                "No unpaid posted invoice for booking %s (folios: %s)."
                % (self.name, states or 'none'))
        return {
            'type': 'ir.actions.act_window',
            'name': 'Register Payment',
            'res_model': 'account.payment.register',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'active_model': 'account.move',
                'active_ids': moves.ids,
                'default_hotel_booking_id': self.id,
            },
        }

    def action_take_deposit(self, amount=None):
        """Take a deposit at reservation point onwards.

        Allowed from reserved / check_in / check_out so the guest can
        pay immediately after reservation or later in the stay. The
        folio is auto-created when missing (reserve normally creates
        it; direct folio flows may not have one yet).

        amount given (tests, server actions, future web hook): create
        the hotel.deposit and collect it at once as an inbound
        payment (Dr cash / Cr liability), returning the deposit
        record.
        amount omitted (header button): open the one-click Take
        Deposit dialog (amount + journal) so reception finishes in
        a single Confirm.

        HOOK (booking web / payments): public /book and the future
        M-Pesa integration must call this method (or replicate it)
        once the provider confirms payment — e.g. in
        public_booking_service.create_booking after bk creation, and
        in payment_mpesa confirm handlers. Keep the web thin: validate
        provider-side, then delegate here for folio/deposit/write.
        """
        self.ensure_one()
        if self.state not in ('reserved', 'check_in', 'check_out'):
            raise ValidationError(
                "Take a deposit from a reserved, checked-in or "
                "checked-out booking (state %s)." % self.state)
        folio = self._ensure_folio()
        if amount is None or amount is False:
            return {
                'type': 'ir.actions.act_window',
                'name': 'Take Deposit',
                'res_model': 'hotel.deposit.wizard',
                'view_mode': 'form',
                'target': 'new',
                'context': {
                    'default_folio_id': folio.id,
                    'default_amount': folio.amount_due or 0.0,
                },
            }
        if amount <= 0:
            raise ValidationError("Deposit amount must be positive.")
        deposit = self.env['hotel.deposit'].create({
            'folio_id': folio.id,
            'amount': amount,
        })
        deposit.action_collect()
        self.message_post(
            body="Deposit taken: %.2f (folio %s)."
            % (amount, folio.name or folio.id))
        return deposit

    def action_apply_deposit(self):
        """Delegate to folio(s): stamp liability, flip drafts applied."""
        self.ensure_one()
        folios = self._get_folios().filtered(lambda f: f.state == 'open')
        if not folios:
            raise ValidationError("No open folio for booking %s."
                                  % self.name)
        for folio in folios:
            folio.action_apply_deposit()
        return True

    def action_view_deposits(self):
        """Open deposits linked to this booking's folios."""
        self.ensure_one()
        deposits = self._get_folios().mapped('deposit_ids')
        return {
            'type': 'ir.actions.act_window',
            'name': 'Deposits',
            'res_model': 'hotel.deposit',
            'view_mode': 'list,form',
            'domain': [('id', 'in', deposits.ids)],
            'context': {'create': False},
        }

    def action_checkin(self):
        """
        @param self: object pointer
        """
        for record in self:
            record._check_transition('check_in')
            if not record.room_line_ids:
                raise ValidationError(("Please Enter Room Details"))
            record.partner_id.check_documents_valid()
            for line in record.room_line_ids:
                self._check_room_available(
                    line.room_id, line.checkin_date, line.checkout_date,
                    ignore_booking=record)
            record._hold_rooms('occupied')
            record.room_line_ids._compute_rate_snapshot()
            record.with_context(hotel_allow_state_write=True).write(
                {"state": "check_in", "is_checkin": True})
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'success',
                'message': "Booking Checked In Successfully!",
                'next': {'type': 'ir.actions.act_window_close'},
            }
        }

    @api.model
    def get_details(self):
        """Dashboard counters. Company-scoped, domain-filtered, currency
        converted — no full-table scans."""
        company = self.env.company
        today_date = fields.Date.context_today(self)
        Room = self.env['product.template'].with_company(company)
        Booking = self.env['room.booking'].with_company(company)
        Move = self.env['account.move'].with_company(company)
        total_room = Room.search_count([('is_room', '=', True)])
        available_room = Room.search_count(
            [('is_room', '=', True), ('status', '=', 'available')])
        check_in = Booking.search_count([('state', '=', 'check_in')])
        reservation = Booking.search_count([('state', '=', 'reserved')])
        check_out = self.env['room.booking.line'].search_count([
            ('booking_id.state', '=', 'check_in'),
            ('booking_id.company_id', '=', company.id),
            ('checkout_date', '>=', fields.Datetime.to_string(
                datetime.combine(today_date,
                                 datetime.min.time()))),
            ('checkout_date', '<', fields.Datetime.to_string(
                datetime.combine(today_date + timedelta(days=1),
                                 datetime.min.time()))),
        ])
        staff = self.env['res.users'].search_count([
            ('company_ids', 'in', company.id),
            ('group_ids', 'in', [
                self.env.ref(
                    'hotel_management_odoo.hotel_group_admin').id,
                self.env.ref(
                    'hotel_management_odoo.cleaning_team_group_head').id,
                self.env.ref(
                    'hotel_management_odoo.cleaning_team_group_user').id,
                self.env.ref(
                    'hotel_management_odoo.hotel_group_reception').id,
                self.env.ref(
                    'hotel_management_odoo.maintenance_team_group_leader'
                ).id,
                self.env.ref(
                    'hotel_management_odoo.maintenance_team_group_user'
                ).id])])
        # Revenue aggregates only (no journal content): the dashboard
        # renders for reception, who has no direct journal access.
        revenues = Move.sudo().search_read(
            [('hotel_booking_id', '!=', False),
             ('state', '=', 'posted')],
            ['amount_total', 'currency_id', 'payment_state', 'date'])
        target_currency = company.currency_id
        total_revenue = today_revenue = pending_payment = 0.0
        for move in revenues:
            amount = target_currency._convert(
                move['amount_total'],
                self.env['res.currency'].browse(move['currency_id'][0])
                if move.get('currency_id') else target_currency,
                company, move['date'] or fields.Date.today())
            if move['payment_state'] == 'paid':
                total_revenue += amount
                if move['date'] and fields.Date.to_string(
                        move['date']) == fields.Date.to_string(today_date):
                    today_revenue += amount
            elif move['payment_state'] == 'not_paid':
                pending_payment += amount
        return {
            'total_room': total_room,
            'available_room': available_room,
            'staff': staff,
            'check_in': check_in,
            'reservation': reservation,
            'check_out': check_out,
            'total_revenue': round(total_revenue, 2),
            'today_revenue': round(today_revenue, 2),
            'pending_payment': round(pending_payment, 2),
            'currency_symbol': target_currency.symbol,
            'currency_position': target_currency.position,
        }

    def action_compute_bill(self):
        """Open the Compute Bill wizard"""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Compute Bill',
            'res_model': 'compute.bill',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_booking_id': self.id}
        }

    def _print_bill(self, bill_type):
        """One-click bill print (no dialog): build the wizard row the
        report template reads, then fire the report."""
        self.ensure_one()
        wizard = self.env['compute.bill'].create({
            'booking_id': self.id,
            'bill_type': bill_type,
        })
        return self.env.ref(
            'hotel_management_odoo.action_report_combined_bill'
        ).report_action(wizard)

    def action_print_combined_bill(self):
        """Header PRINT BILL: combined bill / folio statement."""
        return self._print_bill('combined')

    def action_print_isolate_bill(self):
        """Cog-menu Isolate Bill: folio page + separate POS page."""
        return self._print_bill('isolate')