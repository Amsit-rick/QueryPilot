from __future__ import annotations

from scripts.provision_clickhouse import build_statements


def test_build_statements_adds_monthly_demo_contract_idempotently():
    statements = build_statements(database="acceptance")
    joined = "\n".join(statements)

    assert "CREATE DATABASE IF NOT EXISTS `acceptance`" in joined
    assert "CREATE TABLE IF NOT EXISTS `acceptance`.sales" in joined
    assert "sold_at Date" in joined
    assert "ADD COLUMN IF NOT EXISTS sold_at Date" in joined
    assert "2026-06-15" in joined and "2026-08-15" in joined
    assert "WHERE NOT EXISTS" in joined


def test_provisioning_never_rewrites_existing_sales_or_readds_legacy_seed_rows():
    statements = build_statements(database="acceptance")
    assert not any(" UPDATE " in statement.upper() for statement in statements)
    inserts = [s for s in statements if s.startswith("INSERT INTO `acceptance`.sales")]
    assert len(inserts) == 1
    # Bootstrap all three rows together, only into an empty table. An existing
    # canonical 48-row dataset must stay byte-for-byte unchanged on reruns.
    assert "WHERE NOT EXISTS (SELECT 1 FROM `acceptance`.sales)" in inserts[0]


def test_build_statements_rejects_unsafe_database_identifier():
    try:
        build_statements(database="acceptance; DROP DATABASE default")
    except ValueError as exc:
        assert "database" in str(exc)
    else:
        raise AssertionError("unsafe database identifier was accepted")
