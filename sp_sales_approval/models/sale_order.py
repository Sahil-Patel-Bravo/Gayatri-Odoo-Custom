# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
from odoo.exceptions import UserError

class SaleOrder(models.Model):
	_inherit = 'sale.order'

	limit_warning_msg = fields.Char("Warning Msg",compute="_compute_limit_warning_msg")
	approval_state = fields.Selection([("pending","Pending"),("approved","Approved"),("rejected","Rejected")],string="Approval State",copy=False)
	payment_type = fields.Selection(related="partner_id.payment_type")

	@api.depends('amount_total', 'payment_type', 'partner_id', 'partner_id.credit_limit_amount')
	def _compute_limit_warning_msg(self):
		"""Live warning shown when the order would breach the customer's limit.

		Non-stored on purpose: the exposure depends on *other* records (unpaid
		invoices / other confirmed orders) that @api.depends cannot track, so
		the value is recomputed on every read instead of being cached stale.
		"""
		for rec in self:
			if rec.payment_type == "advance":
				advance_amount = rec.partner_id.get_advance_amount()
				if rec.amount_total > advance_amount:
					rec.limit_warning_msg = "This Sales Order cannot be processed because the customer has not made an advance payment."
				else:
					rec.limit_warning_msg = ""
			elif not rec.partner_id:
				rec.limit_warning_msg = ""
			else:
				exposure = rec._get_credit_exposure()
				available = rec.partner_id.credit_limit_amount - exposure
				if rec.amount_total > available:
					rec.limit_warning_msg = (
						"This Sales Order cannot be processed because it exceeds the customer's available credit limit. "
						"Credit Limit: %s, Already Used (unpaid): %s, Available: %s. "
						"Kindly collect the pending invoice payment first."
					) % (rec.partner_id.credit_limit_amount, exposure, available)
				else:
					rec.limit_warning_msg = ""

	def _get_credit_exposure(self):
		"""Credit already consumed by this customer that is not yet settled.

		= residual of unpaid / partially paid posted customer invoices
		  + total of the customer's confirmed sale orders that have not been
		    invoiced yet (so they are not already represented by an invoice).

		The current order is excluded. As soon as an invoice is paid it drops
		out of this exposure, freeing the credit again.
		"""
		self.ensure_one()
		partner = self.partner_id
		if not partner:
			return 0.0
		invoices = self.env['account.move'].search([
			('partner_id', '=', partner.id),
			('move_type', '=', 'out_invoice'),
			('state', '=', 'posted'),
			('payment_state', 'in', ('not_paid', 'partial')),
		])
		exposure = sum(invoices.mapped('amount_residual'))
		orders = self.env['sale.order'].search([
			('partner_id', '=', partner.id),
			('id', '!=', self._origin.id or self.id),
			('state', '=', 'sale'),
			('invoice_ids', '=', False),
		])
		exposure += sum(orders.mapped('amount_total'))
		return exposure

	def action_check_previos_order(self):
		for rec in self:
			sale_orders = self.env['sale.order'].search([('partner_id','=',rec.partner_id.id),('id','!=',rec.id),('state','!=','cancel')])
			remain_sale_orders = sale_orders.filtered(lambda x:x.limit_warning_msg)
			invoice_ids = remain_sale_orders.invoice_ids.filtered(lambda x:x.status_in_payment != "paid" and x.state != "cancel")
			if invoice_ids and not self.env.user.has_group('base.group_system'):
				raise UserError(_("The credit limit for the previous Sale Order has already been increased, and the Invoice Payment is currently not Paid. Kindly prioritize paid it first \n Invoice Numbers : %s") % ','.join(invoice_ids.mapped("name")))

	def action_confirm(self):
		for rec in self:
			# limit_warning_msg is computed live, so it already reflects the
			# customer's cumulative exposure at this moment.
			rec.action_check_previos_order()
			if rec.limit_warning_msg and not rec.approval_state:
				raise UserError(_(rec.limit_warning_msg))
			elif rec.approval_state == "pending":
				raise UserError(_("Sales Approval Pending !"))
			elif rec.approval_state == "rejected":
				raise UserError(_("Sales Approval Rejected !"))
		res = super().action_confirm()
		return res

	def action_create_request(self):
		for rec in self:
			vals = {
				"request_type":rec.partner_id.payment_type,
				"sale_id":self.id,
				"amount":self.amount_total,
				"requested_user_id":self.env.user.id,
				"partner_id":self.partner_id.id,
			}
			credit_request_id = self.env['credit.request'].create(vals)
			credit_request_id.action_send_mail()
			rec.approval_state = "pending"
