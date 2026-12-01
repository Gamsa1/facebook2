from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    meta_capi_enabled = fields.Boolean(
        string='Send lead stages to Meta', config_parameter='meta_capi.enabled')
    meta_capi_access_token = fields.Char(
        string='Conversions API Access Token', config_parameter='meta_capi.access_token',
        help='System-user token with access to all division Pixels.')
    meta_capi_test_event_code = fields.Char(
        string='Test Event Code', config_parameter='meta_capi.test_event_code',
        help='From Events Manager > Test events. While set, events only appear there and '
             'are NOT used for ads. Clear it to go live.')
    meta_capi_new_lead_event_name = fields.Char(
        string='Event for New Lead Ads Leads',
        config_parameter='meta_capi.new_lead_event_name',
        help='Sent when a Lead Ads lead is imported (default "NewLead"), so Meta sees '
             'every lead and can compute lead coverage. Leave empty to disable.')
    meta_capi_convert_event_name = fields.Char(
        string='Event When Converted to Opportunity',
        config_parameter='meta_capi.convert_event_name',
        help='Sent when a lead is converted to an opportunity (leads have no stages). '
             'Default "QualifiedLead". Leave empty to send nothing on conversion.')
    meta_capi_lost_event_name = fields.Char(
        string='Event for Lost Leads', config_parameter='meta_capi.lost_event_name',
        help='Optional, e.g. "DisqualifiedLead". Sent when a lead is marked lost.')
    meta_capi_default_country_code = fields.Char(
        string='Default Phone Country Code', config_parameter='meta_capi.default_country_code',
        default='995',
        help='Added to local phone numbers (without country code) before hashing.')
