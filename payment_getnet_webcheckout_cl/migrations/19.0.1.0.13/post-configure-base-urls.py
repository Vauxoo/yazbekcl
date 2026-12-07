"""Populate missing defaults without overwriting administrator-configured URLs."""
from odoo import SUPERUSER_ID, api

from odoo.addons.payment_getnet_webcheckout_cl import const


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    for provider in env['payment.provider'].search([('code', '=', const.PROVIDER_CODE)]):
        values = {}
        if not provider.getnet_test_url:
            values['getnet_test_url'] = const.TEST_API_BASE_URL
        if not provider.getnet_production_url:
            values['getnet_production_url'] = const.PRODUCTION_API_BASE_URL
        if values:
            provider.write(values)
