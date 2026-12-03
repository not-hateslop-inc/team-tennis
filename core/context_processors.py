from .models import Role
from .permissions import can_view_recruitment, role_for


ROLE_LABELS = {
    Role.CEO: 'CEO',
    Role.EDUCATION: '교육·지식관리부',
    Role.FINANCE: '재무·회계부',
    Role.OPERATIONS: '운영·기획부',
}


def workspace(request):
    role = role_for(request.user)
    section = request.path.strip('/').split('/')[0]
    return {'workspace_role': role, 'workspace_role_label': ROLE_LABELS.get(role, '승인 대기'),
            'can_recruitment': can_view_recruitment(request.user), 'active_section': section or 'events'}
