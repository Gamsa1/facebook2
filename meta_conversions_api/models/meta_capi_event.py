import hashlib
import json
import logging
import re
from datetime import timedelta, timezone

import requests

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 5
# Meta rejects events whose event_time is more than 7 days in the past.
MAX_EVENT_AGE = timedelta(days=7)


def _sha256(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


class MetaCapiEvent(models.Model):
    """Outbox + log of Conversions API events.

    Rows are queued when a lead changes stage and sent by a cron (which is also
    triggered right away), so a slow or failing Meta call never blocks the
    salesperson's click, and failures are retried.
    """
    _name = 'meta.capi.event'
    _description = 'Meta Conversions API Event'
    _order = 'id desc'
    _rec_name = 'event_name'

    lead_id = fields.Many2one('crm.lead', required=True, ondelete='cascade', index=True)
    event_name = fields.Char(required=True)
    event_time = fields.Datetime(required=True, default=fields.Datetime.now)
    event_id = fields.Char(
        required=True, index=True,
        help='Sent to Meta for deduplication: the same lead + event is only counted once.')
    source = fields.Selection([
        ('lead_ads', 'Lead Ads (instant form)'),
        ('messenger', 'Messenger'),
    ], required=True)
    route_id = fields.Many2one('meta.capi.route', string='Pixel', ondelete='set null')
    dataset_id = fields.Char(related='route_id.dataset_id')
    value = fields.Float()
    currency = fields.Char()
    state = fields.Selection([
        ('pending', 'Pending'),
        ('sent', 'Sent'),
        ('error', 'Error'),
        ('skipped', 'Skipped'),
    ], default='pending', required=True, index=True)
    attempts = fields.Integer(readonly=True)
    sent_at = fields.Datetime(readonly=True)
    payload = fields.Text(readonly=True, help='Last payload sent (email/phone are hashed).')
    response = fields.Text(readonly=True)

    # ------------------------------------------------------------------ helpers

    def _icp(self, key, default=''):
        return self.env['ir.config_parameter'].sudo().get_param(key, default) or default

    def _hash_email(self, email):
        email = (email or '').strip().lower()
        return _sha256(email) if '@' in email else None

    def _hash_phone(self, phone):
        digits = re.sub(r'\D', '', phone or '')
        if digits.startswith('00'):
            digits = digits[2:]
        if not digits:
            return None
        # Local numbers without a country code (e.g. Georgian mobiles "5XXXXXXXX").
        country = re.sub(r'\D', '', self._icp('meta_capi.default_country_code', '995'))
        local_len = int(self._icp('meta_capi.local_number_length', '9') or 9)
        if country and len(digits) == local_len:
            digits = country + digits
        return _sha256(digits)

    def _build_payload(self):
        self.ensure_one()
        lead = self.lead_id
        user_data = {}
        em = self._hash_email(lead.email_from)
        ph = self._hash_phone(lead.phone)
        if em:
            user_data['em'] = [em]
        if ph:
            user_data['ph'] = [ph]

        event = {
            'event_name': self.event_name,
            # Odoo datetimes are naive UTC; make them aware or .timestamp()
            # would treat them as the server's local time.
            'event_time': int(self.event_time.replace(tzinfo=timezone.utc).timestamp()),
            'event_id': self.event_id,
        }
        custom_data = {}

        if self.source == 'lead_ads':
            # Meta "Conversion Leads" (CRM integration) format.
            user_data['lead_id'] = int(lead.id_facebook_lead)
            event['action_source'] = 'system_generated'
            custom_data.update({'event_source': 'crm', 'lead_event_source': 'Odoo'})
        else:  # messenger
            user_data['page_id'] = lead.meta_page_ref
            user_data['page_scoped_user_id'] = lead.meta_psid
            event['action_source'] = 'business_messaging'
            event['messaging_channel'] = 'messenger'

        if self.value:
            custom_data.update({'value': round(self.value, 2), 'currency': self.currency})

        event['user_data'] = user_data
        if custom_data:
            event['custom_data'] = custom_data
        return event

    # ------------------------------------------------------------------ sending

    def _send_one(self, token, api_url, test_code):
        self.ensure_one()
        if not self.route_id or not self.route_id.dataset_id:
            self.write({'state': 'skipped', 'response': 'No Pixel routed for this lead.'})
            return
        if fields.Datetime.now() - self.event_time > MAX_EVENT_AGE:
            self.write({'state': 'skipped',
                        'response': 'Older than 7 days: Meta no longer accepts it.'})
            return

        event = self._build_payload()
        body = {'data': [event]}
        if test_code:
            body['test_event_code'] = test_code

        vals = {'attempts': self.attempts + 1, 'payload': json.dumps(body, indent=2)}
        try:
            resp = requests.post(
                '%s%s/events' % (api_url, self.route_id.dataset_id),
                params={'access_token': token}, json=body, timeout=20)
            data = resp.json()
        except Exception as e:  # network error, bad JSON...
            _logger.warning('Meta CAPI request failed for event %s: %s', self.id, e)
            vals.update(state='error', response=str(e))
        else:
            if resp.ok and data.get('events_received'):
                vals.update(state='sent', sent_at=fields.Datetime.now(),
                            response=json.dumps(data))
            else:
                vals.update(state='error', response=json.dumps(data, indent=2))
                _logger.warning('Meta CAPI rejected event %s: %s', self.id, data)
        self.write(vals)

    def _send(self):
        icp = self.env['ir.config_parameter'].sudo()
        token = icp.get_param('meta_capi.access_token')
        if not token:
            raise UserError(_('Set the Meta Conversions API access token in CRM settings first.'))
        api_url = icp.get_param('facebook.api.url') or 'https://graph.facebook.com/v21.0/'
        if not api_url.endswith('/'):
            api_url += '/'
        test_code = icp.get_param('meta_capi.test_event_code') or False
        for event in self:
            event._send_one(token, api_url, test_code)

    @api.model
    def _cron_send(self, limit=200):
        if not self._icp('meta_capi.enabled') or not self._icp('meta_capi.access_token'):
            return
        events = self.search([
            '|', ('state', '=', 'pending'),
            '&', ('state', '=', 'error'), ('attempts', '<', MAX_ATTEMPTS),
        ], limit=limit, order='id')
        for event in events:
            event._send()
            # Commit per event so one bad row never rolls back the ones already sent
            # (otherwise they would be re-sent next run).
            self.env.cr.commit()

    # ------------------------------------------------------------------ buttons

    def action_send_now(self):
        self._send()

    def action_reset(self):
        self.write({'state': 'pending', 'attempts': 0})
