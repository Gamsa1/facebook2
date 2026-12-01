from . import models

# Sensible starting point; every value stays editable on the stage form.
DEFAULT_STAGE_EVENTS = {
    'crm.stage_lead2': 'QualifiedLead',   # Qualified
    'crm.stage_lead3': 'Proposal',        # Proposition
    'crm.stage_lead4': 'Purchase',        # Won
}


def post_init_hook(env):
    for xmlid, event_name in DEFAULT_STAGE_EVENTS.items():
        stage = env.ref(xmlid, raise_if_not_found=False)
        if stage and not stage.meta_event_name:
            stage.meta_event_name = event_name
