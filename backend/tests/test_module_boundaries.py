import ast
import inspect
import importlib
import importlib.util
from pathlib import Path

import pytest
from typing import Protocol

from app.core.interfaces.follow_up_queries import FollowUpQueryInterface
from app.core.interfaces.organization_queries import OrganizationProvisioningInterface
from app.core.interfaces.product_catalog import ProductCatalog
from app.core.interfaces.production_insights import ProductionInsightsSource

APP_ROOT = Path(__file__).parents[1] / "app"


def _is_module(name: str, root: Path) -> bool:
    """A module of the scanned tree (a file or a package under `root`), or one Python can find."""
    path = root.joinpath(*name.split("."))
    if path.with_suffix(".py").is_file() or path.is_dir():
        return True
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _imports(path: Path, root: Path = APP_ROOT.parent) -> set[str]:
    """The modules the Python files under `path` import, resolved: a relative import against its own package (`root`
    is the directory that holds the top package), and a name of `from x import name` as the module x.name when that
    is a module (`from app import ai` -> app.ai; `from app.ai.domain import permissions` -> app.ai.domain.permissions;
    `from app.core.dashboard import Period` -> app.core.dashboard)."""
    found: set[str] = set()
    for file in path.rglob("*.py"):
        tree = ast.parse(file.read_text(encoding="utf-8"), filename=str(file))
        parts = list(file.relative_to(root).with_suffix("").parts)
        package = parts if parts[-1] == "__init__" else parts[:-1]
        package = [p for p in package if p != "__init__"]
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                found.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                base = package[:len(package) - (node.level - 1)] if node.level else []
                module = ".".join(base + ([node.module] if node.module else []))
                for alias in node.names:
                    target = f"{module}.{alias.name}" if module else alias.name
                    found.add(target if alias.name != "*" and _is_module(target, root) else module)
    return found


def _model_tables(module) -> list[str]:
    return [
        value.__tablename__
        for _, value in inspect.getmembers(module, inspect.isclass)
        if value.__module__ == module.__name__ and hasattr(value, "__tablename__")
    ]


def test_b01_foundation_does_not_import_platform():
    assert not {item for item in _imports(APP_ROOT / "foundation") if item.startswith("app.platform")}


def test_b02_platform_does_not_import_foundation():
    assert not {item for item in _imports(APP_ROOT / "platform") if item.startswith("app.foundation")}


def test_b03_platform_tables_use_system_prefix():
    from app.platform.infrastructure import models

    tables = _model_tables(models)
    assert tables and all(table.startswith("system_") for table in tables)


def test_b04_foundation_tables_use_foundation_prefix():
    from app.foundation.infrastructure import models

    tables = _model_tables(models)
    assert tables and all(table.startswith("foundation_") for table in tables)


def test_b05_platform_routes_never_use_tenant_auth():
    imports = _imports(APP_ROOT / "platform" / "api")
    assert "app.dependencies.get_current_user" not in imports
    source = "\n".join(
        file.read_text(encoding="utf-8")
        for file in (APP_ROOT / "platform" / "api").glob("routes_*.py")
    )
    assert "get_current_user" not in source
    assert "get_current_platform_account" in source


def test_b06_tenant_routes_never_use_platform_auth():
    source = "\n".join(
        file.read_text(encoding="utf-8")
        for file in (APP_ROOT / "foundation" / "api").glob("routes_*.py")
    )
    assert "get_current_platform_account" not in source
    assert "get_current_user" in source


def test_b07_modules_import_independently():
    import app.foundation
    import app.platform

    assert app.foundation and app.platform


def test_b08_core_interfaces_are_protocols():
    for interface in (
        OrganizationProvisioningInterface,
        FollowUpQueryInterface,
        ProductCatalog,
        ProductionInsightsSource,
    ):
        assert issubclass(interface, Protocol)
        assert getattr(interface, "_is_protocol", False)


def test_b09_operational_modules_do_not_import_platform():
    for module in ("commercial", "production", "quality", "shipping", "procurement", "masterdata", "workforce"):
        assert not {
            item
            for item in _imports(APP_ROOT / module)
            if item.startswith("app.platform")
        }


def test_b10_application_starts_and_bootstrap_status_responds(client):
    response = client.get("/api/v1/system/bootstrap/status")
    assert response.status_code == 200


def test_tenant_create_update_schemas_do_not_accept_organization_scope():
    modules = (
        "app.foundation.api.schemas",
        "app.commercial.api.schemas",
        "app.production.api.schemas",
        "app.quality.api.schemas",
        "app.shipping.api.schemas",
        "app.procurement.api.schemas",
        "app.masterdata.api.schemas",
        "app.quality.api.ncr_schemas",
        "app.workforce.api.schemas",
    )
    violations = []
    for module_name in modules:
        module = importlib.import_module(module_name)
        for name, schema in inspect.getmembers(module, inspect.isclass):
            if schema.__module__ != module_name:
                continue
            if "Create" not in name and "Update" not in name:
                continue
            fields = getattr(schema, "model_fields", {})
            forbidden = {"organization_id", "is_organization_root"}.intersection(fields)
            if forbidden:
                violations.append(f"{module_name}.{name}: {sorted(forbidden)}")
    assert violations == []


def test_b11_master_data_is_reached_only_through_core():
    """MD-001: master data imports no business module, none imports it; they ask core/interfaces/product_catalog."""
    operational = ("app.commercial", "app.production", "app.quality", "app.shipping", "app.procurement", "app.workforce", "app.foundation")
    assert not {item for item in _imports(APP_ROOT / "masterdata") if item.startswith(operational)}
    for module in ("commercial", "production", "quality", "shipping", "procurement", "workforce"):
        assert not {item for item in _imports(APP_ROOT / module) if item.startswith("app.masterdata")}, module
    # The platform's permission catalog and system roles read every module's permission codes (pure), as for the others.
    assert {item for item in _imports(APP_ROOT / "foundation") if item.startswith("app.masterdata")} <= {"app.masterdata.domain.permissions"}
    from app.masterdata.infrastructure import models

    tables = _model_tables(models)
    assert tables and all(table.startswith("masterdata_") for table in tables)


def test_b12_notifications_are_reached_only_through_core():
    """PROJECT-NOTIFY-001: modules tell people through core/interfaces/notifications; nobody imports the notifications
    module (the permission catalog reads its pure permission codes, as for the others), and it imports no business module."""
    business = ("app.commercial", "app.production", "app.quality", "app.shipping", "app.procurement", "app.workforce", "app.masterdata",
                "app.foundation", "app.platform")
    assert not {item for item in _imports(APP_ROOT / "notifications") if item.startswith(business)}
    for module in ("commercial", "production", "quality", "shipping", "procurement", "workforce", "masterdata", "platform"):
        assert not {item for item in _imports(APP_ROOT / module) if item.startswith("app.notifications")}, module
    assert {item for item in _imports(APP_ROOT / "foundation") if item.startswith("app.notifications")} <= {"app.notifications.domain.permissions"}
    from app.notifications.infrastructure import models

    tables = _model_tables(models)
    assert tables and all(table.startswith("notifications_") for table in tables)


AI_ALLOWED = ("app.ai", "app.core", "app.dependencies")
AI_FORBIDDEN_IMPORTERS = ("commercial", "production", "quality", "shipping", "procurement", "workforce", "masterdata",
                          "notifications", "platform", "dashboard", "core")
FOUNDATION_MAY_IMPORT_FROM_AI = {"app.ai.domain.permissions"}  # the pure permission codes, as for notifications


def _within(name: str, prefixes) -> bool:
    return any(name == p or name.startswith(p + ".") for p in prefixes)


def _ai_violations(app_root: Path) -> list[str]:
    """ADR-011 decisions 2 and 3, checked on the source tree under `app_root` (the real app or a test copy)."""
    root = app_root.parent
    violations = [f"ai imports {name}" for name in sorted(_imports(app_root / "ai", root))
                  if _within(name, ("app",)) and not _within(name, AI_ALLOWED)]
    for module in AI_FORBIDDEN_IMPORTERS:
        if (app_root / module).exists():
            violations += [f"{module} imports {name}" for name in sorted(_imports(app_root / module, root)) if _within(name, ("app.ai",))]
    if (app_root / "foundation").exists():
        violations += [f"foundation imports {name}" for name in sorted(_imports(app_root / "foundation", root))
                       if _within(name, ("app.ai",)) and name not in FOUNDATION_MAY_IMPORT_FROM_AI]
    return violations


def test_b13_ai_reads_only_through_core():
    """ADR-011, AI-001 spec §9.1: app/ai imports only itself, app.core and app.dependencies; no module imports app.ai
    except main (registration) and foundation, which may read only app.ai.domain.permissions; its tables carry ai_."""
    assert {name for name in _imports(APP_ROOT / "ai") if _within(name, ("app",))}, "app/ai imports nothing of IORP"
    assert _ai_violations(APP_ROOT) == []
    # The usage ledger and the organization settings arrive with AI-001b; from then on their tables must exist here.
    if (APP_ROOT / "ai" / "infrastructure" / "models.py").exists():
        tables = _model_tables(importlib.import_module("app.ai.infrastructure.models"))
        assert tables and all(table.startswith("ai_") for table in tables)


def _tree(tmp_path: Path, files: dict[str, str]) -> Path:
    for relative, source in files.items():
        file = tmp_path / "app" / relative
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(source, encoding="utf-8")
    return tmp_path / "app"


@pytest.mark.parametrize("relative, source, expected", [
    ("ai/application/bad.py", "from app.production.infrastructure.models import ProductionOrder\n",
     "ai imports app.production.infrastructure.models"),
    ("ai/application/bad.py", "from ...production.infrastructure import models\n", "ai imports app.production.infrastructure.models"),
    ("ai/application/bad.py", "from app import production\n", "ai imports app.production"),
    ("ai/application/bad.py", "import app.foundation.infrastructure.models\n", "ai imports app.foundation.infrastructure.models"),
    ("production/application/bad.py", "from app import ai\n", "production imports app.ai"),
    ("core/interfaces/bad.py", "from app.ai.domain.claims import verify\n", "core imports app.ai.domain.claims"),
    ("foundation/domain/bad.py", "from app.ai.domain import claims\n", "foundation imports app.ai.domain.claims"),
    ("foundation/domain/bad.py", "from app.ai.domain import insight_types\n", "foundation imports app.ai.domain.insight_types"),
    ("foundation/domain/bad.py", "from app.ai import domain\n", "foundation imports app.ai.domain"),
])
def test_b13_rejects_a_forbidden_import_in_real_source(tmp_path, relative, source, expected):
    """The rule has teeth: each forbidden import, written in a real file and parsed (absolute, relative, a name of
    `from app import x`), is found; only app.ai.domain.permissions is allowed to foundation."""
    app_root = _tree(tmp_path, {"ai/__init__.py": "", "ai/domain/ok.py": "from app.core.units import UNITS\n", relative: source})
    assert expected in _ai_violations(app_root)


def test_b13_allows_the_permission_codes_to_foundation(tmp_path):
    app_root = _tree(tmp_path, {"ai/domain/ok.py": "from ..application import payload\nfrom app.core import units\n",
                                "ai/domain/permissions.py": "", "foundation/domain/catalog.py": "from app.ai.domain import permissions\n"})
    assert _ai_violations(app_root) == []
