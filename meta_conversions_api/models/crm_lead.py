import logging

from odoo import api, fields, models

_logger = logging.getLogger(__name__)


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    meta_psid = fields.Char(
        string='Messenger User ID (PSID)', copy=False,
        help='Page-scoped user ID of the person who messaged the Page. '
             'Filled automatically from the Chatwoot conversation.')
    meta_page_ref = fields.Char(string='Facebook Page ID', copy=False)
    meta_inbox_name = fields.Char(string='Chatwoot Inbox', copy=False)
    meta_capi_event_ids = fields.One2many('meta.capi.event', 'lead_id', string='Meta Events')
    meta_capi_event_count = fields.Integer(compute='_compute_meta_capi_event_count')

    def _compute_meta_capi_event_count(self):
        data = self.env['meta.capi.event'].sudo()._read_group(
            [('lead_id', 'in', self.ids)], ['lead_id'], ['__count'])
        counts = {lead.id: count for lead, count in data}
        for lead in self:
            lead.meta_capi_event_count = counts.get(lead.id, 0)

    # ------------------------------------------------------------ identification

    def _meta_fill_messenger_ids(self):
        """Find the Messenger identifiers of a lead converted from a chat.

        Two possible origins, both checked defensively because they are optional:
          * the Studio model `x_messanger` fed by the Chatwoot webhook (current setup)
          * `messenger.message` from the messenger_crm_lead module
        """
        self.ensure_one()
        if self.meta_psid and (self.meta_page_ref or self.meta_inbox_name):
            return
        vals = {}

        Studio = self.env.get('x_messanger')
        if Studio is not None and {'x_studio_lead', 'x_studio_psid'} <= set(Studio._fields):
            conv = Studio.sudo().search([('x_studio_lead', '=', self.id)], limit=1)
            if conv:
                vals['meta_psid'] = conv.x_studio_psid
                # Inbox (Page) name lives on the message lines; find that one2many
                # without hard-coding Studio's generated field name.
                for fname, field in conv._fields.items():
                    if field.type == 'one2many' and \
                            'x_studio_page_name' in self.env[field.comodel_name]._fields:
                        names = conv[fname].filtered('x_studio_page_name').mapped(
                            'x_studio_page_name')
                        if names:
                            vals['meta_inbox_name'] = names[0]
                        break

        Native = self.env.get('messenger.message')
        if not vals.get('meta_psid') and Native is not None:
            msg = Native.sudo().search([('lead_id', '=', self.id)], limit=1)
            if msg and msg.source == 'messenger':
                vals['meta_psid'] = msg.customer_psid
                vals['meta_page_ref'] = msg.messenger_page_id.page_id

        vals = {k: v for k, v in vals.items() if v and not self[k]}
        if vals:
            self.sudo().write(vals)

    def _meta_identify(self):
        """Return (source, route) for this lead, or (False, empty route)."""
        self.ensure_one()
        Route = self.env['meta.capi.route'].sudo()

        if self.id_facebook_lead:
            return 'lead_ads', Route._find(page_ref=self.facebook_page_id.name)

        self._meta_fill_messenger_ids()
        if self.meta_psid:
            route = Route._find(page_ref=self.meta_page_ref, inbox_name=self.meta_inbox_name)
            if route and not self.meta_page_ref and route.page_ref:
                self.sudo().meta_page_ref = route.page_ref
            if self.meta_page_ref:
                return 'messenger', route
        return False, Route

    # ------------------------------------------------------------------ queueing

    def _meta_enqueue(self, event_name, event_time=None):
        icp = self.env['ir.config_parameter'].sudo()
        if not event_name or not icp.get_param('meta_capi.enabled'):
            return
        Event = self.env['meta.capi.event'].sudo()
        queued = False
        for lead in self:
            source, route = lead._meta_identify()
            if not source:
                continue  # not a Meta lead (website, manual...) - nothing to send
            event_id = 'odoo-%s-%s' % (lead.id, event_name)
            # Moving a lead back and forth must not report the same milestone twice.
            if Event.search_count([('event_id', '=', event_id),
                                   ('state', 'in', ('pending', 'sent'))]):
                continue
            value = 0.0
            if lead.stage_id.is_won and lead.stage_id.meta_event_name == event_name:
                value = lead.expected_revenue
            vals = {
                'lead_id': lead.id,
                'event_name': event_name,
                'event_id': event_id,
                'source': source,
                'route_id': route.id,
                'value': value,
                'currency': value and lead.company_currency.name or False,
            }
            if event_time:
                vals['event_time'] = event_time
            Event.create(vals)
            queued = True
        if queued:
            cron = self.env.ref('meta_conversions_api.ir_cron_meta_capi_send',
                                raise_if_not_found=False)
            if cron:
                cron.sudo()._trigger()

    # --------------------------------------------------------------------- hooks

    @api.model_create_multi
    def create(self, vals_list):
        leads = super().create(vals_list)
        if not self.env.context.get('meta_capi_skip'):
            # Every Lead Ads lead gets an initial event, so Meta sees the whole
            # funnel (raw leads vs. qualified). Meta needs >= 60% lead coverage
            # before it allows Conversion Leads optimisation.
            new_event = self.env['ir.config_parameter'].sudo().get_param(
                'meta_capi.new_lead_event_name')
            if new_event:
                leads.filtered('id_facebook_lead')._meta_enqueue(new_event)
            for lead in leads.filtered('stage_id.meta_event_name'):
                lead._meta_enqueue(lead.stage_id.meta_event_name)
        return leads

    def _meta_backfill_new_lead_events(self, days=6):
        """Queue the initial event for Lead Ads leads imported in the last `days`
        days (Meta rejects events older than 7 days), dated at their creation."""
        new_event = self.env['ir.config_parameter'].sudo().get_param(
            'meta_capi.new_lead_event_name')
        if not new_event:
            return
        since = fields.Datetime.subtract(fields.Datetime.now(), days=days)
        leads = self.with_context(active_test=False).search([
            ('id_facebook_lead', '!=', False), ('create_date', '>=', since)])
        for lead in leads:
            lead._meta_enqueue(new_event, event_time=lead.create_date)

    def write(self, vals):
        watch_stage = 'stage_id' in vals
        watch_convert = vals.get('type') == 'opportunity'
        if not (watch_stage or watch_convert) or self.env.context.get('meta_capi_skip'):
            return super().write(vals)
        old_stage = {lead.id: lead.stage_id.id for lead in self}
        converting = self.filtered(lambda l: l.type == 'lead') if watch_convert else self.browse()
        res = super().write(vals)

        # Lead -> Opportunity: for this team that IS the qualification step
        # (leads have no stages; stages only start on the opportunity).
        if converting:
            convert_event = self.env['ir.config_parameter'].sudo().get_param(
                'meta_capi.convert_event_name')
            if convert_event:
                converting.filtered(lambda l: l.type == 'opportunity')._meta_enqueue(convert_event)

        if watch_stage:
            for lead in self:
                if lead.stage_id.id != old_stage.get(lead.id) and lead.stage_id.meta_event_name:
                    lead._meta_enqueue(lead.stage_id.meta_event_name)
        return res

    def action_set_lost(self, **additional_values):
        res = super().action_set_lost(**additional_values)
        lost_event = self.env['ir.config_parameter'].sudo().get_param('meta_capi.lost_event_name')
        if lost_event and not self.env.context.get('meta_capi_skip'):
            self._meta_enqueue(lost_event)
        return res

    def action_view_meta_capi_events(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Meta Events',
            'res_model': 'meta.capi.event',
            'view_mode': 'list,form',
            'domain': [('lead_id', '=', self.id)],
            'context': {'default_lead_id': self.id},
        }
