# -*- coding: utf-8 -*-

import logging

from odoo import api, SUPERUSER_ID

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Recompute the stored amount fields on invoices/bills that carry P&F.

    Before 19.0.1.2 the P&F amount was always *added* to the *_signed fields,
    which is wrong for vendor bills and customer credit notes (their signed
    amounts are negative), so the list view showed wrong Tax Excluded / Tax.
    """
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    moves = env['account.move.line'].search([
        ('pf_gst_amount', '!=', 0),
        ('move_id.move_type', '!=', 'entry'),
    ]).move_id
    if not moves:
        return
    Move = env['account.move']
    for fname in (
        'amount_untaxed_signed',
        'amount_untaxed_in_currency_signed',
        'amount_tax_signed',
        'amount_total_signed',
    ):
        env.add_to_compute(Move._fields[fname], moves)
    env.flush_all()
    _logger.info("sp_pf_gst: recomputed signed amounts on %d moves", len(moves))
