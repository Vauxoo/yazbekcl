"""Ensure Odoo can discover Getnet from the shared Card payment method.

The checkout looks up providers from ``payment.method.provider_ids``.  Writing
the link from both sides makes upgrades from the first releases deterministic,
including databases where the original relation was created before the module
metadata was complete.
"""

from odoo import SUPERUSER_ID, api, Command


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    card_method = env.ref('payment.payment_method_card', raise_if_not_found=False)
    getnet_providers = env['payment.provider'].search([('code', '=', 'getnet')])
    if card_method and getnet_providers:
        provider_ids = getnet_providers.ids
        getnet_providers.write({
            'payment_method_ids': [Command.link(card_method.id)],
        })
        card_method.write({
            'active': True,
            'provider_ids': [Command.link(provider_id) for provider_id in provider_ids],
        })
