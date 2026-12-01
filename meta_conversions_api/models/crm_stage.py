from odoo import fields, models


class CrmStage(models.Model):
    _inherit = 'crm.stage'

    meta_event_name = fields.Char(
        string='Meta Event Name',
        help='When a lead enters this stage, this event is sent to Meta (Conversions API). '
             'Leave empty to send nothing. Examples: QualifiedLead, Proposal, Purchase. '
             'On a "Won" stage the expected revenue is sent as the value.')
