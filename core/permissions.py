from .models import AccountingRow, ActionItem, Document, FinanceRecord, Role


def role_for(user):
    if not user.is_authenticated or not user.is_active:
        return None
    profile = getattr(user, 'profile', None)
    return profile.role if profile and profile.role in Role.values else None


def finance_for(user):
    records = FinanceRecord.objects.all()
    return records if role_for(user) else records.none()


def can_review(user, action):
    role = role_for(user)
    return bool(role and action.assignee_id == user.pk and action.assigned_role == role)


def can_view_recruitment(user):
    return bool(role_for(user))


def documents_for(user):
    records = Document.objects.all()
    return records if role_for(user) else records.none()


def actions_for(user):
    records = ActionItem.objects.all()
    return records if role_for(user) else records.none()


def accounting_rows_for(user):
    rows = AccountingRow.objects.all()
    return rows if role_for(user) else rows.none()
