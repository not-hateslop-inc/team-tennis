from .models import AccountingRow, ActionItem, Document, FinanceRecord, Role


def role_for(user):
    if not user.is_authenticated or not user.is_active:
        return None
    profile = getattr(user, 'profile', None)
    return profile.role if profile and profile.role in Role.values else None


def finance_for(user):
    role = role_for(user)
    records = FinanceRecord.objects.all()
    if role in (Role.CEO, Role.FINANCE):
        return records
    if role in (Role.EDUCATION, Role.OPERATIONS):
        return records.filter(department=role)
    return records.none()


def can_review(user, action):
    role = role_for(user)
    return bool(role and action.assignee_id == user.pk and action.assigned_role == role)


def can_view_recruitment(user):
    return role_for(user) in (Role.CEO, Role.OPERATIONS)


def documents_for(user):
    records = Document.objects.all()
    role = role_for(user)
    if role in (Role.CEO, Role.FINANCE):
        return records
    if role:
        return records.exclude(department=Role.FINANCE)
    return records.none()


def actions_for(user):
    records = ActionItem.objects.all()
    role = role_for(user)
    if role in (Role.CEO, Role.FINANCE):
        return records
    if role:
        return records.exclude(source_document__department=Role.FINANCE)
    return records.none()


def accounting_rows_for(user):
    rows = AccountingRow.objects.all()
    role = role_for(user)
    if role in (Role.CEO, Role.FINANCE):
        return rows
    if role in (Role.EDUCATION, Role.OPERATIONS):
        return rows.filter(department=role).exclude(sheet=AccountingRow.Sheet.POLICY).exclude(section='summary')
    return rows.none()
