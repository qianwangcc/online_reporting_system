from __future__ import annotations

import gzip

import pytest
import yaml
from fastapi.testclient import TestClient

from api.main import create_app
from platform_core.jobs import run_job
from platform_core.models import Order
from platform_core.settings import REPO_ROOT, Settings
from plugins.dna_test import DnaTestPlugin

SINGLE = b"""##fileformat=VCFv4.2
##contig=<ID=chr1>
#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tsampleA
chr1\t100\t.\tA\tG\t.\tPASS\t.\tGT\t0/1
"""

MULTI = b"""##fileformat=VCFv4.2
#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tone\ttwo
chr1\t100\t.\tA\tG\t.\tPASS\t.\tGT\t0/1\t0/1
"""


def make_client(tmp_path, **storage):
    raw = yaml.safe_load((REPO_ROOT / "config" / "platform.yaml").read_text(encoding="utf-8"))
    raw["features"]["checkout"] = "demo"
    raw["storage"]["backend"] = "local"
    raw["storage"].update(storage)
    path = tmp_path / "platform.yaml"
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        config_path=str(path),
        storage_local_path=str(tmp_path / "objects"),
        module_work_root=str(tmp_path / "module_work"),
        scientific_modules_root=str(REPO_ROOT / "scientific_modules"),
        session_secret="test-secret-value",
        stub_wait_seconds=0,
        bootstrap_admin_email="admin@example.com",
        bootstrap_admin_password="admin-pass-123",
    )
    app = create_app(settings)
    return TestClient(app)


@pytest.fixture
def client(tmp_path):
    with make_client(tmp_path, upload_mode="proxy") as test_client:
        yield test_client


def register(client, email="ada@example.com", password="password-123"):
    response = client.post("/api/auth/register", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()


def buy(client, service_code, quantity=1):
    response = client.post("/api/orders", json={"lines": [{"service_code": service_code, "quantity": quantity}]})
    assert response.status_code == 200, response.text
    return response.json()


def open_case(client, **payload):
    body = {"subject_name": "Ada Lovelace", "subject_contact": "ada@lab.example", "subject_dob": "1815-12-10"}
    body.update(payload)
    response = client.post("/api/cases", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def upload(client, case_id, content=SINGLE, name="sample.vcf", genome_build="hg38", panel="WGS"):
    response = client.post(
        f"/api/cases/{case_id}/vcf",
        data={"genome_build": genome_build, "panel": panel},
        files={"upload": (name, content, "text/plain")},
    )
    assert response.status_code == 200, response.text
    return response.json()


def start(client, case_id, service_code, **extra):
    body = {"service_code": service_code, "intake": {}}
    if "intake" in extra:
        body["intake"] = extra.pop("intake")
    if "clinical_note" in extra:
        body["intake"]["clinical_note"] = extra.pop("clinical_note")
    body["intake"].update(extra.pop("intake_extra", {}))
    body.update(extra)
    response = client.post(f"/api/cases/{case_id}/jobs", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def test_order_table_has_no_card_columns():
    names = " ".join(Order.__table__.columns.keys()).lower()
    assert "card" not in names
    assert "pan" not in names


def test_public_catalog_needs_no_login(client):
    response = client.get("/api/public/catalog")
    assert response.status_code == 200
    body = response.json()
    assert body["tagline"]
    assert "delivery" in body
    assert body["delivery"]["checkout"] in {"off", "demo", "provider"}
    assert "partner_contact_email" in body["delivery"]
    assert "consumer_app" in body["delivery"]
    codes = {item["code"] for item in body["services"]}
    assert "dna_test" in codes
    assert "variant_interpretation" in codes
    assert "vcf_preprocessing" in codes
    wellness = next(item for item in body["services"] if item["code"] == "dna_test")
    assert wellness["display_name"]
    assert wellness["description"]
    assert wellness["price"] >= 1
    preprocess = next(item for item in body["services"] if item["code"] == "vcf_preprocessing")
    assert preprocess["display_name"] == "VCF Preprocessing"


def test_reuse_vcf_on_new_case(client):
    register(client)
    buy(client, "dna_test", 2)
    first = open_case(client, subject_name="First run")
    uploaded = upload(client, first["id"])
    source_id = uploaded["vcf"]["id"]
    listed = client.get("/api/vcfs")
    assert listed.status_code == 200
    assert any(item["id"] == source_id for item in listed.json()["vcfs"])
    second = open_case(client, subject_name="Second run", subject_contact="second@lab.example")
    reused = client.post(f"/api/cases/{second['id']}/vcf/reuse", json={"source_file_id": source_id})
    assert reused.status_code == 200, reused.text
    assert reused.json()["label"] == "Second run"
    assert reused.json()["vcf"]["original_name"] == uploaded["vcf"]["original_name"]
    assert reused.json()["vcf"]["id"] != source_id
    started = start(client, second["id"], "dna_test")
    assert started["case_label"] == "Second run"
    assert started["state"] == "queued"


def test_register_buy_report_and_reject_card_field(client):
    me = register(client)
    assert "ai.use" in me["permissions"]
    assert "cases.own" in me["permissions"]
    rejected = client.post("/api/orders", json={"lines": [{"service_code": "dna_test", "quantity": 1}], "card_number": "4242"})
    assert rejected.status_code == 422
    order = buy(client, "dna_test", 1)
    assert order["payment_reference"] == "demo"
    assert "card" not in order
    wallet = client.get("/api/wallet")
    assert wallet.status_code == 200
    balances = {row["service_code"]: row["balance"] for row in wallet.json()["balances"]}
    assert balances["dna_test"] == 1

    case = open_case(client)
    uploaded = upload(client, case["id"])
    assert uploaded["vcf"]["sample_name"] == "sampleA"
    assert uploaded["vcf"]["genome_build"] == "hg38"
    assert uploaded["vcf"]["panel"] == "WGS"
    multi = client.post(
        f"/api/cases/{case['id']}/vcf",
        data={"genome_build": "hg38", "panel": "WGS"},
        files={"upload": ("multi.vcf", MULTI, "text/plain")},
    )
    assert multi.status_code == 409

    other = client.post("/api/cases", json={"subject_name": "Other", "subject_contact": "o@lab.example"})
    assert other.status_code == 200
    missing_meta = client.post(
        f"/api/cases/{other.json()['id']}/vcf",
        files={"upload": ("sample.vcf", SINGLE, "text/plain")},
    )
    assert missing_meta.status_code == 422
    bad_panel = client.post(
        f"/api/cases/{other.json()['id']}/vcf",
        data={"genome_build": "hg38", "panel": "ExomePlus"},
        files={"upload": ("sample.vcf", SINGLE, "text/plain")},
    )
    assert bad_panel.status_code == 400
    assert "panel" in bad_panel.json()["detail"].lower()
    bad = client.post(
        f"/api/cases/{other.json()['id']}/vcf",
        data={"genome_build": "hg38", "panel": "WES"},
        files={"upload": ("multi.vcf", MULTI, "text/plain")},
    )
    assert bad.status_code == 400
    assert "single-sample" in bad.json()["detail"]

    gz = client.post(
        f"/api/cases/{other.json()['id']}/vcf",
        data={"genome_build": "hg19", "panel": "CircleDNA"},
        files={"upload": ("sample.vcf.gz", gzip.compress(SINGLE), "application/gzip")},
    )
    assert gz.status_code == 200, gz.text
    assert gz.json()["vcf"]["sample_name"] == "sampleA"
    assert gz.json()["vcf"]["genome_build"] == "hg19"
    assert gz.json()["vcf"]["panel"] == "CircleDNA"

    started = start(client, case["id"], "dna_test")
    assert started["state"] == "queued"
    run_job(client.app.state.ctx, started["id"])
    finished = client.get(f"/api/jobs/{started['id']}")
    assert finished.status_code == 200
    body = finished.json()
    assert body["state"] == "succeeded"
    html_id = next(item["id"] for item in body["reports"] if item["kind"] == "html")
    pdf_id = next(item["id"] for item in body["reports"] if item["kind"] == "pdf")
    html = client.get(f"/api/reports/{html_id}")
    assert html.status_code == 200
    assert b"Not for clinical use." in html.content
    assert b"sampleA" in html.content
    assert b"Demonstration analysis" in html.content
    pdf = client.get(f"/api/reports/{pdf_id}/file")
    assert pdf.content.startswith(b"%PDF")
    assert b"sampleA" in pdf.content
    wallet = client.get("/api/wallet")
    balances = {row["service_code"]: row["balance"] for row in wallet.json()["balances"]}
    assert balances["dna_test"] == 0


def test_vcf_preprocessing_pipeline_produces_html(client):
    register(client)
    buy(client, "vcf_preprocessing", 1)
    case = open_case(client, subject_name="Preprocess demo")
    # hg19 skips liftOver so the test does not need UCSC chain downloads.
    upload(client, case["id"], genome_build="hg19", panel="WGS")
    catalog = client.get("/api/catalog").json()["services"]
    row = next(item for item in catalog if item["code"] == "vcf_preprocessing")
    assert row["accepting_jobs"] is True
    started = start(client, case["id"], "vcf_preprocessing")
    run_job(client.app.state.ctx, started["id"])
    finished = client.get(f"/api/jobs/{started['id']}").json()
    assert finished["state"] == "succeeded", finished.get("error_message")
    html_id = next(item["id"] for item in finished["reports"] if item["kind"] == "html")
    html = client.get(f"/api/reports/{html_id}")
    assert html.status_code == 200
    assert b"sampleA" in html.content or b"Preprocess" in html.content
    assert b"hg19" in html.content


def test_other_user_cannot_read_case(client):
    register(client)
    case = open_case(client)
    client.post("/api/auth/logout")
    register(client, email="bea@example.com")
    missing = client.get(f"/api/cases/{case['id']}")
    assert missing.status_code == 404


def test_failure_releases_credit_and_retry_succeeds(client, monkeypatch):
    register(client)
    buy(client, "dna_test", 1)
    case = open_case(client)
    upload(client, case["id"])

    def boom(self, ctx):
        raise RuntimeError("stub failed")

    monkeypatch.setattr(DnaTestPlugin, "execute_stub", boom)
    started = start(client, case["id"], "dna_test")
    run_job(client.app.state.ctx, started["id"])
    failed = client.get(f"/api/jobs/{started['id']}").json()
    assert failed["state"] == "failed"
    balances = {row["service_code"]: row["balance"] for row in client.get("/api/wallet").json()["balances"]}
    assert balances["dna_test"] == 1
    monkeypatch.undo()
    client.post("/api/auth/logout")
    admin = client.post("/api/auth/login", json={"email": "admin@example.com", "password": "admin-pass-123"})
    assert admin.status_code == 200
    retried = client.post(f"/api/jobs/{started['id']}/retry")
    assert retried.status_code == 200, retried.text
    run_job(client.app.state.ctx, started["id"])
    assert client.get(f"/api/jobs/{started['id']}").json()["state"] == "succeeded"


def test_business_pool_isolation_and_invite(client):
    admin = client.post("/api/auth/login", json={"email": "admin@example.com", "password": "admin-pass-123"})
    assert admin.status_code == 200
    org = client.post("/api/admin/organizations", json={"name": "North Clinic"})
    assert org.status_code == 200, org.text
    org_id = org.json()["id"]
    other = client.post("/api/admin/organizations", json={"name": "South Clinic"}).json()
    created = client.post(
        "/api/admin/users",
        json={
            "email": "lead@north.example",
            "password": "password-123",
            "account_type": "business",
            "organization_id": org_id,
            "role_codes": ["partner_admin"],
        },
    )
    assert created.status_code == 200, created.text
    client.post(
        "/api/admin/users",
        json={
            "email": "lead@south.example",
            "password": "password-123",
            "account_type": "business",
            "organization_id": other["id"],
            "role_codes": ["partner_admin"],
        },
    )
    client.post("/api/auth/logout")
    assert client.post("/api/auth/login", json={"email": "lead@north.example", "password": "password-123"}).status_code == 200
    blocked = client.post(
        "/api/org/members",
        json={"email": "root@north.example", "password": "password-123", "role_code": "superadmin"},
    )
    assert blocked.status_code == 400
    invited = client.post(
        "/api/org/members",
        json={"email": "member@north.example", "password": "password-123", "role_code": "partner_member"},
    )
    assert invited.status_code == 200, invited.text
    buy(client, "variant_interpretation", 2)
    client.post("/api/auth/logout")
    assert client.post("/api/auth/login", json={"email": "member@north.example", "password": "password-123"}).status_code == 200
    wallet = client.get("/api/wallet").json()
    assert wallet["owner_type"] == "organization"
    assert wallet["owner_id"] == org_id
    assert {row["service_code"]: row["balance"] for row in wallet["balances"]}["variant_interpretation"] == 2
    case = open_case(client, subject_name=None, subject_contact=None, external_task_id="TASK-100")
    upload(client, case["id"])
    note = "Family history <script>alert(1)</script>"
    started = start(
        client,
        case["id"],
        "variant_interpretation",
        intake={"clinical_note": note, "gender": "female", "ethnicity": "european"},
    )
    run_job(client.app.state.ctx, started["id"])
    finished = client.get(f"/api/jobs/{started['id']}").json()
    assert finished["state"] == "succeeded"
    html_id = next(item["id"] for item in finished["reports"] if item["kind"] == "html")
    html = client.get(f"/api/reports/{html_id}").content
    assert b"<script>" not in html
    assert b"&lt;script&gt;" in html
    asked = client.post(f"/api/jobs/{started['id']}/ai", json={"message": "What does the report say about pathogenicity?"})
    assert asked.status_code == 200, asked.text
    assert "Demo assistant" in asked.json()["content"]
    assert asked.json()["disclaimer"]
    counseling = client.post(
        f"/api/jobs/{started['id']}/actions",
        json={"action_code": "genetic_counseling", "note": "Please review"},
    )
    assert counseling.status_code == 200, counseling.text
    assert counseling.json()["actions"][0]["status"] == "requested"
    client.post("/api/auth/logout")
    client.post("/api/auth/login", json={"email": "lead@south.example", "password": "password-123"})
    assert client.get(f"/api/cases/{case['id']}").status_code == 404
    client.post("/api/auth/logout")
    client.post("/api/auth/login", json={"email": "admin@example.com", "password": "admin-pass-123"})
    action_id = counseling.json()["actions"][0]["id"]
    acked = client.post(f"/api/actions/{action_id}/acknowledge")
    assert acked.status_code == 200, acked.text
    assert acked.json()["actions"][0]["status"] == "acknowledged"


def test_ops_cannot_adjust_credits_and_reload_hides_service(client, tmp_path):
    register(client)
    buy(client, "dna_test", 1)
    case = open_case(client)
    upload(client, case["id"])
    started = start(client, case["id"], "dna_test")
    run_job(client.app.state.ctx, started["id"])
    report_id = next(item["id"] for item in client.get(f"/api/jobs/{started['id']}").json()["reports"] if item["kind"] == "html")
    client.post("/api/auth/logout")
    client.post("/api/auth/login", json={"email": "admin@example.com", "password": "admin-pass-123"})
    summary = client.get("/api/admin/summary")
    assert summary.status_code == 200
    assert summary.json()["jobs_by_status"]["succeeded"] >= 1
    ops = client.post(
        "/api/admin/users",
        json={"email": "ops@example.com", "password": "password-123", "account_type": "public", "role_codes": ["ops_admin"]},
    )
    assert ops.status_code == 200, ops.text
    user_id = register_id(client)
    client.post("/api/auth/logout")
    client.post("/api/auth/login", json={"email": "ops@example.com", "password": "password-123"})
    denied = client.post(
        "/api/admin/credits",
        json={"owner_type": "user", "owner_id": user_id, "service_code": "dna_test", "amount": 1, "note": "grant"},
    )
    assert denied.status_code == 403
    assert client.get(f"/api/reports/{report_id}").status_code == 200
    client.post("/api/auth/logout")
    client.post("/api/auth/login", json={"email": "admin@example.com", "password": "admin-pass-123"})
    config_path = client.app.state.ctx.settings.config_path
    raw = yaml.safe_load(open(config_path, encoding="utf-8"))
    raw["services"] = [item for item in raw["services"] if item["code"] != "dna_test"]
    raw["services"][0]["executor"] = "pipeline"
    with open(config_path, "w", encoding="utf-8") as handle:
        yaml.safe_dump(raw, handle)
    reloaded = client.post("/api/admin/reload")
    assert reloaded.status_code == 200, reloaded.text
    codes = {item["code"] for item in client.get("/api/catalog").json()["services"]}
    assert "dna_test" not in codes
    interpretation = next(item for item in reloaded.json()["services"] if item["code"] == "variant_interpretation")
    assert interpretation["accepting_jobs"] is False
    assert client.get(f"/api/reports/{report_id}").status_code == 200


def register_id(client):
    client.post("/api/auth/logout")
    body = register(client, email="owner@example.com")
    return body["id"]


def test_insufficient_credit_and_presigned_upload(tmp_path):
    with make_client(tmp_path, upload_mode="presigned") as client:
        register(client)
        case = open_case(client)
        ticket = client.post(f"/api/cases/{case['id']}/uploads")
        assert ticket.status_code == 200, ticket.text
        body = ticket.json()
        assert body["upload_url"].startswith("/api/uploads/")
        put = client.put(body["upload_url"], content=SINGLE)
        assert put.status_code == 200, put.text
        done = client.post(
            f"/api/cases/{case['id']}/uploads/complete",
            json={
                "ticket": body["ticket"],
                "original_name": "sample.vcf",
                "genome_build": "hg38",
                "panel": "WGS",
            },
        )
        assert done.status_code == 200, done.text
        assert done.json()["vcf"]["sample_name"] == "sampleA"
        assert done.json()["vcf"]["genome_build"] == "hg38"
        assert done.json()["vcf"]["panel"] == "WGS"
        missing = client.post(f"/api/cases/{case['id']}/jobs", json={"service_code": "dna_test"})
        assert missing.status_code == 409
        assert "credit" in missing.json()["detail"].lower()


def test_quota_blocks_large_store(tmp_path):
    with make_client(tmp_path, upload_mode="proxy", quota_gb_per_owner=0.0000001) as client:
        register(client)
        case = open_case(client)
        rejected = client.post(
            f"/api/cases/{case['id']}/vcf",
            data={"genome_build": "hg38", "panel": "WGS"},
            files={"upload": ("sample.vcf", SINGLE, "text/plain")},
        )
        assert rejected.status_code == 413
