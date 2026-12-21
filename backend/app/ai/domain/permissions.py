"""AI permissions (AI-001 spec §7.1): the single source of every ai:* permission code.

  production_insights:generate  generate a production insights draft (each section still needs its own board read)
  settings:manage               switch AI on or off for the organization and set its monthly cost cap
  usage:view                    read the organization's AI usage ledger
No ai:* code ends in ":read": system_roles gives every ":read" code to the viewer role automatically. No generated
role holds an ai:* code; the organization administrator holds everything and grants them from the roles screen.
Pure: no imports from other modules.
"""

MODULE = "ai"

RESOURCES: dict[str, tuple[str, ...]] = {
    "production_insights": ("generate",),
    "settings": ("manage",),
    "usage": ("view",),
}


def code(resource: str, action: str) -> str:
    assert action in RESOURCES[resource], f"{resource}:{action} is not an ai permission"
    return f"{MODULE}:{resource}:{action}"


ALL: tuple[str, ...] = tuple(code(resource, action) for resource, actions in RESOURCES.items() for action in actions)
GENERATE = code("production_insights", "generate")
SETTINGS_MANAGE = code("settings", "manage")
USAGE_VIEW = code("usage", "view")

LABELS: dict[str, tuple[str, str]] = {
    GENERATE: ("Generate production insights", "توليد ملخص الإنتاج"),
    SETTINGS_MANAGE: ("Manage AI settings", "إدارة إعدادات الذكاء الاصطناعي"),
    USAGE_VIEW: ("View AI usage", "عرض استخدام الذكاء الاصطناعي"),
}

# The four board reads (spec §2, §4.3): generating needs at least one; each governs one section of the snapshot.
# Written as plain strings so this module stays pure; tests/ai/test_ai_permissions.py checks them against production's.
SECTION_READS: dict[str, str] = {
    "orders": "production:production_orders:read",
    "results": "production:results:read",
    "downtime": "production:downtime_events:read",
    "demands": "production:demands:read",
}
