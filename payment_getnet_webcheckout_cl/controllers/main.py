import logging

from werkzeug.exceptions import BadRequest, Forbidden, NotFound

from odoo import http
from odoo.http import request

from odoo.addons.payment_getnet_webcheckout_cl import const


_logger = logging.getLogger(__name__)


class GetnetController(http.Controller):
    """Endpoints called by Getnet after a hosted checkout payment."""

    _return_url = '/payment/getnet/return'
    _cancel_url = '/payment/getnet/cancel'
    _webhook_url = '/payment/getnet/webhook'

    @http.route(_return_url, type='http', auth='public', methods=['GET'], save_session=False)
    def getnet_return(self, reference=None, **_kwargs):
        """Fetch the authoritative status after the shopper returns from Getnet."""
        tx_sudo = request.env['payment.transaction'].sudo()._search_by_reference(
            const.PROVIDER_CODE, {'reference': reference}
        )
        if tx_sudo:
            tx_sudo._getnet_fetch_and_process_status()
        return request.redirect('/payment/status')

    @http.route(_cancel_url, type='http', auth='public', methods=['GET'], save_session=False)
    def getnet_cancel(self, reference=None, **_kwargs):
        """Getnet can use this URL when checkout is explicitly abandoned."""
        tx_sudo = request.env['payment.transaction'].sudo()._search_by_reference(
            const.PROVIDER_CODE, {'reference': reference}
        )
        if tx_sudo:
            tx_sudo._getnet_fetch_and_process_status()
        return request.redirect('/payment/status')

    @http.route(_webhook_url, type='http', auth='public', methods=['POST'], csrf=False, save_session=False)
    def getnet_webhook(self):
        """Authenticate Getnet's asynchronous notification and verify it by API query.

        The response intentionally contains no transaction details. Getnet only needs a successful
        HTTP response; Odoo obtains the authoritative payment details using its server-to-server API.
        """
        data = request.get_json_data() or {}
        request_id = data.get('requestId')
        reference = data.get('reference')
        if not request_id or not reference:
            raise BadRequest('Missing Getnet notification identifiers.')

        tx_sudo = request.env['payment.transaction'].sudo().search([
            ('provider_code', '=', const.PROVIDER_CODE),
            ('getnet_request_id', '=', str(request_id)),
        ], limit=1)
        if not tx_sudo or str(reference) != (tx_sudo.getnet_reference or tx_sudo.reference[:32]):
            raise NotFound()
        if not tx_sudo.provider_id._getnet_verify_notification_signature(data):
            _logger.warning('Rejected Getnet notification for request %s: invalid signature.', request_id)
            raise Forbidden()

        # Do not trust the notification state alone. Fetching the session also validates its amount.
        if not tx_sudo._getnet_fetch_and_process_status():
            return request.make_json_response({'error': 'Could not verify payment status'}, status=503)
        return request.make_json_response({})

