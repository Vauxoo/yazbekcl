import base64
import hashlib
import hmac
import logging
import os
from datetime import timedelta
from urllib.parse import unquote, urlsplit

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import urls

from odoo.addons.payment_getnet_webcheckout_cl import const


_logger = logging.getLogger(__name__)


class PaymentProvider(models.Model):
    _inherit = 'payment.provider'

    code = fields.Selection(
        selection_add=[(const.PROVIDER_CODE, 'Getnet / Santander Web Checkout')],
        ondelete={const.PROVIDER_CODE: 'set default'},
    )
    getnet_login = fields.Char(
        string='Getnet Login', required_if_provider=const.PROVIDER_CODE, copy=False,
        groups='base.group_system',
    )
    getnet_secret_key = fields.Char(
        string='Getnet Secret Key', required_if_provider=const.PROVIDER_CODE, copy=False,
        groups='base.group_system', password=True,
    )
    getnet_test_url = fields.Char(
        string='URL base de pruebas', default=const.TEST_API_BASE_URL,
        groups='base.group_system',
        help='Dirección base HTTPS del ambiente de pruebas, sin /api/session.',
    )
    getnet_production_url = fields.Char(
        string='URL base de producción', default=const.PRODUCTION_API_BASE_URL,
        groups='base.group_system',
        help='Dirección base HTTPS del ambiente de producción, sin /api/session.',
    )
    getnet_session_expiration_minutes = fields.Integer(
        string='Checkout session duration (minutes)', default=15, required_if_provider=const.PROVIDER_CODE,
        help='Getnet requires at least 5 minutes. The recommended value is 15 minutes.',
    )

    @api.constrains('state', 'getnet_login', 'getnet_secret_key', 'getnet_session_expiration_minutes')
    def _check_getnet_configuration(self):
        for provider in self.filtered(lambda p: p.code == const.PROVIDER_CODE and p.state != 'disabled'):
            if not provider.getnet_login or not provider.getnet_secret_key:
                raise ValidationError(_('Getnet Login and Secret Key are required before enabling Getnet.'))
            if provider.getnet_session_expiration_minutes < 6:
                raise ValidationError(_('Use at least 6 minutes to allow for network delay.'))

    @api.constrains('code', 'getnet_test_url', 'getnet_production_url')
    def _check_getnet_urls(self):
        for provider in self.filtered(lambda p: p.code == const.PROVIDER_CODE):
            for url in (provider.getnet_test_url, provider.getnet_production_url):
                if url:
                    provider._getnet_validate_base_url(url)

    def _getnet_validate_base_url(self, value):
        """Accept an HTTPS base URL without credentials, query or path traversal."""
        message = _('Introduce una URL base HTTPS válida, sin usuario, contraseña, parámetros ni fragmentos.')
        if not isinstance(value, str) or not value or any(ord(c) <= 32 or c == '\\' for c in value):
            raise ValidationError(message)
        try:
            parsed = urlsplit(value)
            hostname, port = parsed.hostname, parsed.port
        except ValueError as error:
            raise ValidationError(message) from error
        if (parsed.scheme != 'https' or not hostname or port == 0 or parsed.username is not None
                or parsed.password is not None or parsed.query or parsed.fragment
                or any(segment in ('.', '..') for segment in unquote(parsed.path).split('/'))):
            raise ValidationError(message)
        return value.rstrip('/')

    def _compute_feature_support_fields(self):
        super()._compute_feature_support_fields()
        self.filtered(lambda p: p.code == const.PROVIDER_CODE).update({
            'support_express_checkout': False,
            # In Odoo 19 this selection only accepts full_only/partial; False means unsupported.
            'support_manual_capture': False,
            'support_refund': 'none',
            'support_tokenization': False,
        })

    def _get_default_payment_method_codes(self):
        self.ensure_one()
        if self.code != const.PROVIDER_CODE:
            return super()._get_default_payment_method_codes()
        return const.DEFAULT_PAYMENT_METHOD_CODES

    def _getnet_ensure_accounting_payment_method(self):
        """Use Odoo's provider-specific inbound payment method and configured journal."""
        self.ensure_one()
        if not self.journal_id:
            raise ValidationError(_('Configura el diario bancario del proveedor Getnet antes de posprocesar pagos.'))
        self._setup_payment_method(const.PROVIDER_CODE)
        self._ensure_payment_method_line()
        lines = self.journal_id.inbound_payment_method_line_ids.filtered(
            lambda line: line.payment_provider_id == self
        )
        if len(lines) != 1:
            raise ValidationError(_('Se requiere una línea de pago entrante de Getnet en el diario configurado.'))
        return lines

    def _get_supported_currencies(self):
        currencies = super()._get_supported_currencies()
        if self.code == const.PROVIDER_CODE:
            currencies = currencies.filtered(lambda currency: currency.name in const.SUPPORTED_CURRENCIES)
        return currencies

    def _get_redirect_form_view(self, is_validation=False):
        self.ensure_one()
        if self.code != const.PROVIDER_CODE:
            return super()._get_redirect_form_view(is_validation=is_validation)
        return self.env.ref('payment_getnet_webcheckout_cl.redirect_form')

    def _getnet_api_base_url(self):
        self.ensure_one()
        if self.state == 'test':
            value = self.getnet_test_url or const.TEST_API_BASE_URL
        else:
            value = self.getnet_production_url or const.PRODUCTION_API_BASE_URL
        return self._getnet_validate_base_url(value)

    def _getnet_get_urls(self):
        self.ensure_one()
        base_url = self.get_base_url()
        return {
            'return_url': urls.urljoin(base_url, '/payment/getnet/return'),
            'cancel_url': urls.urljoin(base_url, '/payment/getnet/cancel'),
            'webhook_url': urls.urljoin(base_url, '/payment/getnet/webhook'),
        }

    def _getnet_build_auth(self):
        """Build a fresh WS-Security UsernameToken without ever persisting its transient values."""
        self.ensure_one()
        nonce_raw = os.urandom(32)
        seed = fields.Datetime.to_string(fields.Datetime.now() + timedelta(seconds=0))
        # Getnet accepts ISO 8601. Odoo's UTC string is made explicit to prevent time-zone ambiguity.
        seed = f"{seed.replace(' ', 'T')}+00:00"
        password_digest = hashlib.sha256(
            nonce_raw + seed.encode('utf-8') + self.getnet_secret_key.encode('utf-8')
        ).digest()
        return {
            'login': self.getnet_login,
            'tranKey': base64.b64encode(password_digest).decode('ascii'),
            'nonce': base64.b64encode(nonce_raw).decode('ascii'),
            'seed': seed,
        }

    def _getnet_verify_notification_signature(self, payload):
        """Validate the SHA-1 notification signature specified in manual 2.3."""
        self.ensure_one()
        status = payload.get('status') or {}
        received = payload.get('signature') or ''
        if (not isinstance(received, str) or len(received) != 40
                or any(c not in '0123456789abcdefABCDEF' for c in received)
                or not status.get('status') or not status.get('date')):
            return False
        signature_source = f"{payload.get('requestId')}{status['status']}{status['date']}{self.getnet_secret_key}"
        expected = hashlib.sha1(signature_source.encode('utf-8')).hexdigest()
        return hmac.compare_digest(received.lower(), expected.lower())

    def _build_request_url(self, endpoint, **kwargs):
        if self.code != const.PROVIDER_CODE:
            return super()._build_request_url(endpoint, **kwargs)
        return urls.urljoin(self._getnet_api_base_url(), endpoint.lstrip('/'))

    def _build_request_headers(self, *args, **kwargs):
        if self.code != const.PROVIDER_CODE:
            return super()._build_request_headers(*args, **kwargs)
        return {
            'Accept': 'application/json',
            'Content-Type': 'application/json',
            'User-Agent': 'Odoo-GetnetWebCheckout/1.0',
        }

    def _log_request(self, method, url, payload, *, reference=None):
        if self.code != const.PROVIDER_CODE:
            return super()._log_request(method, url, payload, reference=reference)
        # Odoo's generic logger formats nested payloads before its masking filter.
        # Getnet requests contain credentials, buyer details and the shopper's IP.
        return super()._log_request(method, url, None, reference=reference)

    def _log_response(self, response, *, reference=None):
        if self.code != const.PROVIDER_CODE:
            return super()._log_response(response, reference=reference)
        # The session query can include buyer details and checkout URLs.
        _logger.info('Getnet response: HTTP %s; transaction %s.', response.status_code, reference)

    def _parse_response_error(self, response):
        if self.code != const.PROVIDER_CODE:
            return super()._parse_response_error(response)
        try:
            body = response.json()
        except ValueError:
            return _('Getnet returned a non-JSON response (HTTP %s).', response.status_code)
        if not isinstance(body, dict):
            return _('Getnet returned an invalid response (HTTP %s).', response.status_code)
        status = body.get('status', {}) if isinstance(body, dict) else {}
        return status.get('message') or body.get('message') or _('Getnet rejected the request.')

