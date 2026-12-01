from .models import Role
from .permissions import can_view_recruitment, role_for


def workspace(request):
    role = role_for(request.user)
    section = request.path.strip('/').split('/')[0]
    return {'workspace_role': role, 'workspace_role_label': dict(Role.choices).get(role, '승인 대기'),
            'can_recruitment': can_view_recruitment(request.user), 'active_section': section or 'events'}
