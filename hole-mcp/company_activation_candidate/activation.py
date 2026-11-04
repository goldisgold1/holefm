"""Fail-closed review gate. It cannot create a grant or make filesystem writable."""
from .contracts import NAMES

R4_ACTOR_SHA256 = 'f62086b13bb28f3e127fa5e430dcc4e8ca276e31eadb7175685bf64f4fe9f6e8'
REQUIRED = frozenset({'modern_peer_stream_v1', 'actual_package_guard', 'current_native_pin_guard',
                      'company_task_only_safety_rebuilt_and_repinned', 'native_hub_rw_approved'})


def review_gate(evidence):
    if (not isinstance(evidence, dict)
            or set(evidence) != {'capabilities', 'actor_projection_sha256', 'approved_tools'}
            or evidence['actor_projection_sha256'] != R4_ACTOR_SHA256
            or not isinstance(evidence['approved_tools'], list)
            or len(evidence['approved_tools']) != 4
            or set(evidence['approved_tools']) != NAMES
            or not isinstance(evidence['capabilities'], dict)
            or set(evidence['capabilities']) != REQUIRED
            or any(value is not True for value in evidence['capabilities'].values())):
        raise ValueError('Current reviewed Company composition, explicit hub review and exact tool enrollment required')
    return True


def compose_remote_catalog(base, *, enabled=False, evidence=None, service_factory=None, check_sources=None):
    """Root injects its modern role relay service; old relay is never imported.

    The review evidence documents operator review; it is not authorization.
    Every invocation still needs actual signed original scopes/native rights.
    Disabled returns before touching any dependency.
    """
    if type(enabled) is not bool:
        raise ValueError('Explicit disabled-by-default Company flag required')
    if not enabled:
        return base
    review_gate(evidence)
    if not callable(service_factory) or not callable(check_sources):
        raise ValueError('Reviewed modern role composition and source guard required')
    check_sources()
    service = service_factory()
    if (getattr(service, 'modern_peer_stream_v1', False) is not True
            or getattr(service, 'enabled', False) is not True
            or not callable(getattr(service, 'invoke', None))
            or not callable(getattr(service, '_current', None))):
        raise ValueError('A current root-owned fixed Company role service is required')
    from .service import CompanyCatalog
    return CompanyCatalog(base, service)
