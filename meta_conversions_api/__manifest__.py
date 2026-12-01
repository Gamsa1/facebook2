{
    'name': 'Meta Conversions API (Lead Quality)',
    'version': '19.0.1.2.0',
    'category': 'Sales/CRM',
    'summary': 'Send CRM lead stages back to Meta (Conversions API) so ads optimise for qualified leads.',
    'description': """
Sends an event to the right Meta Pixel (dataset) when a lead is converted to an
opportunity (default "QualifiedLead") and when an opportunity moves to a CRM stage
that has a "Meta Event Name".

Supported lead sources:
  * Facebook Lead Ads (instant forms)  -> matched by Meta Lead ID (Conversion Leads / CRM).
  * Messenger via Chatwoot             -> matched by Page ID + Page-Scoped User ID.

Each Facebook Page / Chatwoot inbox is routed to its own Pixel, configured under
CRM > Configuration > Meta Pixels.
    """,
    'author': 'ASP Group',
    'depends': ['crm', 'crm_facebook_leads'],
    'data': [
        'security/ir.model.access.csv',
        'data/ir_cron_data.xml',
        'data/ir_config_parameter_data.xml',
        'data/meta_capi_route_data.xml',
        'views/meta_capi_route_views.xml',
        'views/meta_capi_event_views.xml',
        'views/crm_stage_views.xml',
        'views/crm_lead_views.xml',
        'views/res_config_settings_views.xml',
        'views/menu.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}
