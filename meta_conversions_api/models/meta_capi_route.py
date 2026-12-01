from odoo import fields, models


class MetaCapiRoute(models.Model):
    """One row per division: which Pixel (dataset) its leads are reported to.

    A lead is matched to a row by its Facebook Page ID (Lead Ads, Messenger) or,
    when only the Chatwoot inbox name is known, by that name.
    """
    _name = 'meta.capi.route'
    _description = 'Meta Pixel Routing'
    _order = 'name'

    name = fields.Char(string='Division', required=True)
    dataset_id = fields.Char(
        string='Pixel / Dataset ID', required=True,
        help='Events Manager > Datasets > the ID under the dataset name.')
    page_ref = fields.Char(
        string='Facebook Page ID', index=True,
        help='Numeric Page ID. Same value as the "name" of the Facebook Page record '
             'used for Lead Ads.')
    inbox_name = fields.Char(
        string='Chatwoot Inbox Name',
        help='Exact inbox name as Chatwoot sends it (used for Messenger leads).')
    active = fields.Boolean(default=True)

    _page_ref_unique = models.Constraint(
        'unique(page_ref)', 'This Facebook Page is already routed to a Pixel.')

    def _find(self, page_ref=None, inbox_name=None):
        if page_ref:
            route = self.search([('page_ref', '=', page_ref)], limit=1)
            if route:
                return route
        if inbox_name:
            route = self.search([('inbox_name', '=', inbox_name)], limit=1)
            if route:
                return route
        return self.browse()
