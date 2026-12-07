"""Complete the provider metadata for databases upgraded from earlier module versions."""

from odoo import SUPERUSER_ID, api, Command


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    getnet_module = env.ref('base.module_payment_getnet_webcheckout_cl', raise_if_not_found=False)
    card_method = env.ref('payment.payment_method_card', raise_if_not_found=False)
    getnet_providers = env['payment.provider'].search([('code', '=', 'getnet')])
    if getnet_providers:
        values = {}
        if getnet_module:
            values['module_id'] = getnet_module.id
        if card_method:
            values['payment_method_ids'] = [Command.link(card_method.id)]
            card_method.active = True
        if values:
            getnet_providers.write(values)

