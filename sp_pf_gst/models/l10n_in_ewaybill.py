# -*- coding: utf-8 -*-

from odoo import models


class L10nInEwaybill(models.Model):
    _inherit = 'l10n.in.ewaybill'

    # P&F is booked on separate 'gst_charge' journal lines, which the standard
    # e-Waybill payload ignores (it only reads product lines). Under GST, P&F
    # is part of the taxable value, so add it to each item and to the totals.

    def _get_l10n_in_ewaybill_line_details(self, line, tax_details):
        line_details = super()._get_l10n_in_ewaybill_line_details(line, tax_details)
        if line.pf_gst_amount:
            round_value = self.env['account.move']._l10n_in_round_value
            line_details['taxableAmount'] = round_value(
                line_details['taxableAmount'] + line.pf_gst_amount
            )
        return line_details

    def _prepare_ewaybill_tax_details_json_payload(self):
        vals = super()._prepare_ewaybill_tax_details_json_payload()
        move = self.account_move_id
        if not move:
            return vals
        pf_base = move.currency_id.round(
            sum(move.invoice_line_ids.mapped('pf_gst_amount'))
        )
        if not pf_base:
            return vals

        round_value = self.env['account.move']._l10n_in_round_value
        pf_taxes = move._get_pf_tax_amounts_by_code()

        vals['totalValue'] = round_value(vals.get('totalValue', 0.0) + pf_base)
        for code, amount in pf_taxes.items():
            key = f'{code}Value'
            vals[key] = round_value(vals.get(key, 0.0) + amount)
        vals['totInvValue'] = round_value(
            vals.get('totInvValue', 0.0) + pf_base + sum(pf_taxes.values())
        )
        return vals
