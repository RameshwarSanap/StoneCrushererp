from celery import shared_task

from apps.organizations.models import Organization

from .services import scan_and_generate_alerts


@shared_task
def run_all_org_alert_scans() -> int:
    total = 0
    for org in Organization.objects.filter(is_active=True):
        total += scan_and_generate_alerts(org)
    return total
