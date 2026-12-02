"""Repair the payment-method relation for databases that installed version 19.0.1.0.0."""

from odoo import SUPERUSER_ID, api, Command


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    card_method = env.ref('payment.payment_method_card', raise_if_not_found=False)
    getnet_providers = env['payment.provider'].search([('code', '=', 'getnet')])
    if card_method and getnet_providers:
        getnet_providers.write({'payment_method_ids': [Command.link(card_method.id)]})
        card_method.active = True

