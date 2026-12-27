import json
import os
import re
import tomllib
from pathlib import Path
from typing import Any


IGNORED_DIRS = {
    ".git", ".next", ".venv", "venv", "node_modules", "dist", "build",
    "coverage", "__pycache__", ".pytest_cache",
}
MAX_FILES = 10_000
MAX_FILE_BYTES = 1_000_000
ENV_REFERENCE_PATTERNS = (
    re.compile(r"process\.env\.([A-Z][A-Z0-9_]*)"),
    re.compile(r"""process\.env\[['"]([A-Z][A-Z0-9_]*)['"]\]"""),
    re.compile(r"""os\.getenv\(['"]([A-Z][A-Z0-9_]*)['"]"""),
    re.compile(r"""os\.environ\[['"]([A-Z][A-Z0-9_]*)['"]\]"""),
)

FRAMEWORKS = {
    "next": "Next.js",
    "react": "React",
    "vue": "Vue",
    "svelte": "Svelte",
    "express": "Express",
    "fastapi": "FastAPI",
    "django": "Django",
    "flask": "Flask",
}
DATABASES = {
    "@supabase/supabase-js": "Supabase",
    "supabase": "Supabase",
    "prisma": "Prisma",
    "@prisma/client": "Prisma",
    "drizzle-orm": "Drizzle",
    "sqlalchemy": "SQLAlchemy",
    "psycopg": "PostgreSQL",
    "psycopg2": "PostgreSQL",
    "pg": "PostgreSQL",
    "mongoose": "MongoDB",
    "mongodb": "MongoDB",
}
AUTH = {
    "next-auth": "NextAuth/Auth.js",
    "@auth/core": "Auth.js",
    "@clerk/nextjs": "Clerk",
    "clerk": "Clerk",
    "better-auth": "Better Auth",
    "passport": "Passport",
}


def _read_text(path: Path) -> str:
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return ""
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _walk_files(root: Path) -> list[Path]:
    found: list[Path] = []
    for current, directories, filenames in os.walk(root, followlinks=False):
        directories[:] = [
            name for name in directories
            if name not in IGNORED_DIRS and not (Path(current) / name).is_symlink()
        ]
        for filename in filenames:
            path = Path(current) / filename
            if path.is_symlink():
                continue
            if filename == ".env" or filename.startswith(".env.") and filename not in {
                ".env.example", ".env.sample", ".env.template"
            }:
                continue
            if path.suffix.lower() in {
                ".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf", ".zip", ".lock"
            }:
                continue
            found.append(path)
            if len(found) >= MAX_FILES:
                return found
    return found


def analyze_repository_configuration(root_path: str | Path) -> dict[str, Any]:
    """Inspect configuration metadata without executing project code or reading .env secrets."""
    root = Path(root_path).resolve()
    if not root.is_dir():
        raise ValueError("Repository snapshot directory does not exist.")

    files = _walk_files(root)
    relative = {path: path.relative_to(root).as_posix() for path in files}
    dependencies: set[str] = set()
    scripts: list[str] = []
    env_names: set[str] = set()
    api_route_files: set[str] = set()
    migration_files: set[str] = set()
    rls_enabled = False
    rls_policies = False
    webhook_code = False
    csp_config = False
    cors_config = False
    security_headers = False
    config_files: list[str] = []

    for path in files:
        rel = relative[path]
        name = path.name.lower()
        text = _read_text(path)
        if name == "package.json":
            try:
                package = json.loads(text)
                dependencies.update(package.get("dependencies", {}).keys())
                dependencies.update(package.get("devDependencies", {}).keys())
                scripts.extend(package.get("scripts", {}).keys())
                config_files.append(rel)
            except (json.JSONDecodeError, AttributeError):
                pass
        elif name == "pyproject.toml":
            try:
                project = tomllib.loads(text).get("project", {})
                for dependency in project.get("dependencies", []):
                    dependencies.add(re.split(r"[<=>~!; ]", dependency, maxsplit=1)[0])
                config_files.append(rel)
            except (tomllib.TOMLDecodeError, AttributeError):
                pass
        elif name in {"requirements.txt", "requirements-dev.txt"}:
            for line in text.splitlines():
                item = line.strip()
                if item and not item.startswith(("#", "-")):
                    dependencies.add(re.split(r"[<=>~!; ]", item, maxsplit=1)[0])

        if name in {".env.example", ".env.sample", ".env.template"}:
            for line in text.splitlines():
                candidate = line.strip()
                if candidate and not candidate.startswith("#") and "=" in candidate:
                    env_names.add(candidate.split("=", maxsplit=1)[0].strip())

        for pattern in ENV_REFERENCE_PATTERNS:
            env_names.update(pattern.findall(text))

        lowered = rel.lower()
        if any(part in lowered for part in ("/api/", "/routes/", "/routers/", "/controllers/")):
            api_route_files.add(rel)
        if "pages/api/" in lowered or "app/api/" in lowered:
            api_route_files.add(rel)
        if "migration" in lowered or "schema.prisma" in lowered:
            migration_files.add(rel)

        if path.suffix.lower() == ".sql" or "migration" in lowered:
            upper = text.upper()
            rls_enabled = rls_enabled or "ENABLE ROW LEVEL SECURITY" in upper
            rls_policies = rls_policies or "CREATE POLICY" in upper

        source_or_config = path.suffix.lower() in {
            ".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs",
            ".go", ".java", ".rb", ".php", ".toml", ".json", ".yaml", ".yml",
        }
        if source_or_config:
            lower_text = text.lower()
            webhook_code = webhook_code or "webhook" in lower_text
            csp_config = csp_config or "content-security-policy" in lower_text
            cors_config = cors_config or "cors" in lower_text
            security_headers = security_headers or any(
                header in lower_text
                for header in (
                    "x-content-type-options",
                    "strict-transport-security",
                    "x-frame-options",
                )
            )

    detected_frameworks = sorted(
        label for package, label in FRAMEWORKS.items() if package in dependencies
    )
    detected_databases = sorted(
        label for package, label in DATABASES.items() if package in dependencies
    )
    detected_auth = sorted(
        label for package, label in AUTH.items() if package in dependencies
    )

    return {
        "inspection_type": "static_repository_configuration",
        "execution_performed": False,
        "files_inspected": len(files),
        "file_limit_reached": len(files) >= MAX_FILES,
        "frameworks_detected": detected_frameworks,
        "databases_detected": detected_databases,
        "authentication_libraries_detected": detected_auth,
        "package_scripts_detected": sorted(set(scripts)),
        "environment_variable_names": sorted(env_names),
        "api_route_files_detected": sorted(api_route_files),
        "schema_or_migration_files_detected": sorted(migration_files),
        "security_configuration_indicators": {
            "rls_enable_statement_found": rls_enabled,
            "rls_policy_statement_found": rls_policies,
            "webhook_related_code_found": webhook_code,
            "csp_configuration_reference_found": csp_config,
            "cors_configuration_reference_found": cors_config,
            "security_header_reference_found": security_headers,
        },
        "configuration_files_detected": sorted(set(config_files)),
        "limitations": [
            "Static indicators do not prove that a control is enabled in production.",
            "Deployed environment variable values and secret values are never read.",
            "Database policies and backend behaviour require authorized runtime verification.",
            "No repository code or installation script was executed.",
        ],
    }
