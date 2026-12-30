import json

from app.audit.repository_config import analyze_repository_configuration


def test_repository_config_reports_stack_and_env_names_without_values(tmp_path) -> None:
    (tmp_path / "package.json").write_text(
        json.dumps(
            {
                "dependencies": {
                    "next": "15.0.0",
                    "@supabase/supabase-js": "2.0.0",
                    "next-auth": "5.0.0",
                },
                "scripts": {"build": "next build", "test": "vitest"},
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / ".env.example").write_text(
        "NEXT_PUBLIC_SUPABASE_URL=https://example.invalid\nSUPABASE_SERVICE_ROLE_KEY=placeholder\n",
        encoding="utf-8",
    )
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "client.ts").write_text(
        "const url = process.env.NEXT_PUBLIC_SUPABASE_URL;\n",
        encoding="utf-8",
    )
    (tmp_path / "supabase" / "migrations").mkdir(parents=True)
    (tmp_path / "supabase" / "migrations" / "001.sql").write_text(
        "ALTER TABLE bookings ENABLE ROW LEVEL SECURITY;\nCREATE POLICY booking_owner ON bookings;",
        encoding="utf-8",
    )

    report = analyze_repository_configuration(tmp_path)

    assert report["frameworks_detected"] == ["Next.js"]
    assert report["databases_detected"] == ["Supabase"]
    assert report["authentication_libraries_detected"] == ["NextAuth/Auth.js"]
    assert "SUPABASE_SERVICE_ROLE_KEY" in report["environment_variable_names"]
    assert "placeholder" not in str(report)
    assert report["security_configuration_indicators"]["rls_enable_statement_found"] is True
