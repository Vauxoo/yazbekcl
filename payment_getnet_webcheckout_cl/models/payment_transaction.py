from datetime import timedelta
import uuid
from urllib.parse import urlencode

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.http import request
from odoo.addons.payment.logging import get_payment_logger
from odoo.addons.payment_getnet_webcheckout_cl import const


_logger = get_payment_logger(__name__, const.SENSITIVE_KEYS)


class PaymentTransaction(models.Model):
    _inherit = 'payment.transaction'

    getnet_request_id = fields.Char(string='Getnet Request ID', copy=False, readonly=True, index=True)
    getnet_internal_reference = fields.Char(string='Getnet Internal Reference', copy=False, readonly=True)
    getnet_receipt = fields.Char(string='Getnet Receipt', copy=False, readonly=True)
    getnet_reference = fields.Char(string='Getnet Merchant Reference', copy=False, readonly=True, index=True)
    getnet_process_url = fields.Char(string='Getnet Checkout URL', copy=False, readonly=True)

    def _get_specific_rendering_values(self, processing_values):
        if self.provider_code != const.PROVIDER_CODE:
            return super()._get_specific_rendering_values(processing_values)
        self.ensure_one()
        # Serialize repeated rendering requests for the same transaction.
        self.env.cr.execute('SELECT id FROM payment_transaction WHERE id = %s FOR UPDATE', [self.id])
        self.invalidate_recordset(['getnet_request_id', 'getnet_process_url', 'getnet_reference', 'state'])
        if self.getnet_request_id:
            if self.getnet_process_url and self.state == 'pending':
                return {'checkout_url': self.getnet_process_url}
            raise ValidationError(_('This Getnet session cannot be started again. Create a new payment.'))
        if self.state != 'draft':
            raise ValidationError(_('Create a new payment before retrying Getnet.'))
        self.getnet_reference = uuid.uuid4().hex
        payload = self._getnet_prepare_session_payload()
        try:
            response = self._send_api_request('POST', '/api/session/', json=payload)
        except ValidationError as error:
            self._set_error(str(error))
            return {'checkout_url': False}

        status = response.get('status', {})
        request_id = response.get('requestId')
        process_url = response.get('processUrl')
        if status.get('status') != 'OK' or not request_id or not process_url:
            self._set_error(status.get('message') or _('Getnet did not create a checkout session.'))
            return {'checkout_url': False}
        self.write({
            'getnet_request_id': str(request_id),
            'getnet_process_url': process_url,
            'provider_reference': str(request_id),
        })
        self._set_pending()
        return {'checkout_url': process_url}

    def _getnet_prepare_session_payload(self):
        self.ensure_one()
        provider = self.provider_id
        callback_urls = provider._getnet_get_urls()
        buyer = self._getnet_buyer_data()
        request_ip = getattr(getattr(request, 'httprequest', None), 'remote_addr', None) or '127.0.0.1'
        user_agent = getattr(getattr(request, 'httprequest', None), 'user_agent', None)
        user_agent = getattr(user_agent, 'string', None) or 'Odoo Getnet Web Checkout'
        expiration = fields.Datetime.now() + timedelta(minutes=max(6, provider.getnet_session_expiration_minutes))
        expiration = f"{fields.Datetime.to_string(expiration).replace(' ', 'T')}+00:00"
        payload = {
            'auth': provider._getnet_build_auth(),
            'locale': 'es_CL',
            'payment': {
                'reference': self.getnet_reference,
                'description': 'Pago Odoo',
                'amount': {'currency': self.currency_id.name, 'total': self.amount},
                'allowPartial': False,
            },
            'expiration': expiration,
            'returnUrl': f"{callback_urls['return_url']}?{urlencode({'reference': self.reference})}",
            'cancelUrl': f"{callback_urls['cancel_url']}?{urlencode({'reference': self.reference})}",
            'ipAddress': request_ip[:16],
            'userAgent': user_agent[:255],
            'skipResult': True,
        }
        if buyer:
            payload['buyer'] = buyer
        return payload

    def _getnet_buyer_data(self):
        self.ensure_one()
        partner = self.partner_id
        if not partner.name and not partner.email:
            return {}
        name_parts = (partner.name or '').strip().split(None, 1)
        buyer = {
            'name': (name_parts[0] if name_parts else 'Cliente')[:60],
            'surname': (name_parts[1] if len(name_parts) > 1 else '')[:60],
            'email': (partner.email or '')[:254],
            # ``mobile`` is supplied by Odoo's optional phone module.  Some
            # Enterprise databases do not install it, while ``phone`` is
            # always available on the partner.  Getnet accepts this buyer
            # field as optional, so omit it when neither field is present.
            'mobile': (getattr(partner, 'mobile', False) or getattr(partner, 'phone', False) or '')[:30],
        }
        # The RUT field is optional; only send it when a Chilean localization field exists.
        rut = getattr(partner, 'l10n_cl_vat', False) or partner.vat
        if rut:
            buyer.update({'document': rut[:12], 'documentType': 'CLRUT'})
        reserved = set('[]{}|"\'\\*=~¡!')
        # Omit optional values containing characters forbidden by the manual.
        return {key: value for key, value in buyer.items() if value and not reserved.intersection(value)}

    def _getnet_fetch_and_process_status(self):
        self.ensure_one()
        if self.provider_code != const.PROVIDER_CODE or not self.getnet_request_id:
            return False
        try:
            response = self._send_api_request(
                'POST', f'/api/session/{self.getnet_request_id}',
                json={'auth': self.provider_id._getnet_build_auth()},
            )
        except ValidationError:
            _logger.exception('Unable to query Getnet status for transaction %s.', self.reference)
            return False
        if response.get('requestId') and str(response['requestId']) != self.getnet_request_id:
            _logger.warning('Getnet returned an unexpected session ID for transaction %s.', self.reference)
            return False
        expected_reference = self.getnet_reference or self.reference[:32]
        if response.get('request', {}).get('payment', {}).get('reference') not in (None, expected_reference):
            _logger.warning('Getnet returned an unexpected reference for transaction %s.', self.reference)
            return False
        if response.get('status', {}).get('status') == 'APPROVED':
            payments = response.get('payment') or []
            if not payments or payments[-1].get('status', {}).get('status') != 'APPROVED' or not payments[-1].get('amount', {}).get('from'):
                _logger.warning('Getnet approval has no verifiable approved payment for %s.', self.reference)
                return False
        self._process(const.PROVIDER_CODE, response)
        return True

    @api.model
    def _extract_reference(self, provider_code, payment_data):
        if provider_code != const.PROVIDER_CODE:
            return super()._extract_reference(provider_code, payment_data)
        return payment_data.get('reference') or payment_data.get('request', {}).get('payment', {}).get('reference')

    def _extract_amount_data(self, payment_data):
        if self.provider_code != const.PROVIDER_CODE:
            return super()._extract_amount_data(payment_data)
        payments = payment_data.get('payment') or []
        if not payments or payment_data.get('status', {}).get('status') != 'APPROVED':
            return None
        amount = payments[-1].get('amount', {}).get('from', {})
        return {'amount': float(amount.get('total', 0)), 'currency_code': amount.get('currency')}

    def _apply_updates(self, payment_data):
        if self.provider_code != const.PROVIDER_CODE:
            return super()._apply_updates(payment_data)
        status = payment_data.get('status', {})
        status_code = status.get('status')
        message = status.get('message') or ''
        payments = payment_data.get('payment') or []
        payment = payments[-1] if payments else {}
        values = {
            'getnet_internal_reference': str(payment.get('internalReference') or ''),
            'getnet_receipt': payment.get('receipt') or '',
        }
        if payment.get('internalReference'):
            values['provider_reference'] = str(payment['internalReference'])
        self.write(values)
        if status_code == 'APPROVED':
            self._set_done(state_message=message)
        elif status_code in ('OK', 'PENDING'):
            self._set_pending(state_message=message)
        elif status_code in ('REJECTED', 'FAILED'):
            self._set_canceled(state_message=message or _('Getnet rejected the payment.'))
        elif status_code == 'REFUNDED':
            _logger.warning('Getnet reports a refund for %s; reconcile it manually in Odoo.', self.reference)
        else:
            self._set_error(_('Unexpected Getnet payment status: %s', status_code))

    def _getnet_cron_update_pending_transactions(self):
        """Daily contingency reconciliation recommended by Getnet's integration manual."""
        pending = self.sudo().search([
            ('provider_code', '=', const.PROVIDER_CODE),
            ('state', '=', 'pending'),
            ('getnet_request_id', '!=', False),
            ('create_date', '>=', fields.Datetime.now() - timedelta(days=7)),
        ])
        for tx in pending:
            tx._getnet_fetch_and_process_status()

