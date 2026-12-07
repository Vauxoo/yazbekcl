from odoo.http import request
from odoo.addons.website_sale.controllers.main import WebsiteSale


class YazbekWebsiteSale(WebsiteSale):

    def _apply_pricelist(self, pricelist=None):
        if request.env.cr.readonly:
            return
        if order := request.cart:
            if not order._yazbek_cart_can_be_repriced():
                return
            if order._yazbek_sync_cart_pricelist("_apply_pricelist"):
                return
        return super()._apply_pricelist(pricelist=pricelist)
