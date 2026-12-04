"""Keep web cart tariffs consistent through checkout."""

import logging

from odoo import _, models
from odoo.exceptions import ValidationError
from odoo.http import request
from odoo.tools import float_compare
from odoo.addons.website_sale.models.website import (
    CART_SESSION_CACHE_KEY,
    PRICELIST_SESSION_CACHE_KEY,
    PRICELIST_SELECTED_SESSION_CACHE_KEY,
)

_logger = logging.getLogger(__name__)
_SPECIAL_NAMES = {"descuento 14%", "descuento 14% (clp)"}


class _PriceProbeComplete(Exception):
    """Roll back the final price check even when all prices match."""


class SaleOrder(models.Model):
    _inherit = "sale.order"

    def _yazbek_has_protected_payment(self):
        self.ensure_one()
        return bool(self.amount_paid or self.transaction_ids.filtered(
            lambda tx: tx.state in ("draft", "pending", "authorized", "done")
        ))

    def _yazbek_cart_can_be_repriced(self):
        self.ensure_one()
        return (
            self.website_id
            and self.state == "draft"
            and not self.env.cr.readonly
            and not self._yazbek_has_protected_payment()
        )

    def _yazbek_cart_tariff(self):
        self.ensure_one()
        website = self.website_id
        lines = self.order_line.filtered(
            lambda line: not line.display_type and line.product_id
            and not line.is_delivery and not getattr(line, "is_reward_line", False)
            and line.product_uom_qty > 0
        )
        quantity = sum(
            line.product_uom_id._compute_quantity(
                line.product_uom_qty, line.product_id.uom_id, round=False
            ) if line.product_uom_id else line.product_uom_qty
            for line in lines
        )
        website = website.sudo().with_company(self.company_id)
        if not quantity:
            return self.env["product.pricelist"], quantity
        available = website.pricelist_ids | website.get_pricelist_available(show_visible=True)
        eligible = available.filtered(
            lambda rule: rule.active
            and rule.currency_id == website.company_id.currency_id
            and (not rule.company_id or rule.company_id == self.company_id)
            and (not rule.website_id or rule.website_id == website)
        )
        name = "mayoreo" if quantity >= 12 else "menudeo"
        target = eligible.filtered(
            lambda rule: rule.name.strip().casefold() in (name, f"{name} (clp)", f"{name} (mxn)")
        ).sorted(lambda rule: (rule.website_id != website, rule.company_id != self.company_id))[:1]
        partner_list = self.partner_id.with_company(self.company_id).property_product_pricelist
        for special in (self.pricelist_id, partner_list):
            if special in eligible and (special.name or "").strip().casefold() in _SPECIAL_NAMES:
                return special, quantity
        return target, quantity

    def _yazbek_sync_cart_pricelist(self, origin, *, recompute=True):
        self.ensure_one()
        if self.env.context.get("yazbek_sync_in_progress") or not self._yazbek_cart_can_be_repriced():
            return False
        target, quantity = self._yazbek_cart_tariff()
        if not target:
            return False

        changed = self.pricelist_id != target
        if changed:
            previous = self.pricelist_id
            guarded = self.with_context(yazbek_sync_in_progress=True)
            guarded.pricelist_id = target
            if recompute:
                guarded._recompute_prices()
            _logger.info(
                "Yazbek tarifa corregida: pedido=%s sitio=%s piezas=%s anterior=%s correcta=%s método=%s",
                self.name, self.website_id.display_name, quantity,
                previous.display_name, target.display_name, origin,
            )

        # Reading request.cart here can reenter _update_address during login.
        if (
            request and request.website == self.website_id
            and request.session.get(CART_SESSION_CACHE_KEY) in (None, False, self.id)
        ):
            request.session[PRICELIST_SESSION_CACHE_KEY] = target.id
            request.session[PRICELIST_SELECTED_SESSION_CACHE_KEY] = target.id
            request.pricelist = target.sudo()
        return True

    def _verify_cart_after_update(self):
        for order in self:
            order._yazbek_sync_cart_pricelist("_verify_cart_after_update")
        return super()._verify_cart_after_update()

    def _verify_cart(self):
        result = super()._verify_cart()
        self._yazbek_sync_cart_pricelist("_verify_cart")
        return result

    def _update_address(self, partner_id, fnames=None):
        self.ensure_one()
        if self.website_id and not self._yazbek_cart_can_be_repriced():
            return
        result = super()._update_address(partner_id, fnames=fnames)
        self._yazbek_sync_cart_pricelist("_update_address")
        return result

    def _recompute_cart(self):
        self.ensure_one()
        if self.website_id and not self._yazbek_cart_can_be_repriced():
            return
        self._yazbek_sync_cart_pricelist("_recompute_cart", recompute=False)
        return super()._recompute_cart()

    def _check_cart_is_ready_to_be_paid(self):
        result = super()._check_cart_is_ready_to_be_paid()
        if not self.website_id or self.state != "draft":
            return result
        if self._yazbek_has_protected_payment():
            raise ValidationError(_("Ya existe un pago asociado al carrito. Actualiza la pantalla de pago."))

        target, quantity = self._yazbek_cart_tariff()
        if not target:
            return result
        message = _("Los precios del carrito cambiaron. Actualiza la pantalla de pago antes de continuar.")
        if self.pricelist_id != target:
            _logger.warning(
                "Yazbek pago bloqueado: pedido=%s sitio=%s piezas=%s anterior=%s correcta=%s método=%s",
                self.name, self.website_id.display_name, quantity,
                self.pricelist_id.display_name, target.display_name, "_check_cart_is_ready_to_be_paid",
            )
            raise ValidationError(message)

        # The standard payment controller has already locked the order here.
        # Probe the same price computation as checkout without persisting writes
        # or modifying the HTTP session. Reloading checkout applies corrections.
        if self.env.cr.readonly:
            raise ValidationError(message)
        lines = self.order_line.filtered(lambda line: not line.display_type and not line.is_delivery)
        original = [(line.price_unit, line.discount) for line in lines]
        total = self.amount_total
        unit_digits = self.env["decimal.precision"].precision_get("Product Price")
        try:
            with self.env.cr.savepoint():
                self.with_context(yazbek_sync_in_progress=True)._recompute_prices()
                changed = self.currency_id.compare_amounts(total, self.amount_total) or any(
                    float_compare(price, line.price_unit, precision_digits=unit_digits)
                    or float_compare(discount, line.discount, precision_digits=6)
                    for line, (price, discount) in zip(lines, original)
                )
                raise _PriceProbeComplete
        except _PriceProbeComplete:
            pass
        if changed:
            _logger.warning(
                "Yazbek pago bloqueado por importes: pedido=%s sitio=%s piezas=%s tarifa=%s método=%s",
                self.name, self.website_id.display_name, quantity, target.display_name,
                "_check_cart_is_ready_to_be_paid",
            )
            raise ValidationError(message)
        return result
