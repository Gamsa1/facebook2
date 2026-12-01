from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Give Meta the initial event for Lead Ads leads already imported this week,
    so lead coverage does not start from zero."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    env['crm.lead']._meta_backfill_new_lead_events(days=6)
