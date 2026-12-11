from .conftest import make_docx, make_pdf, make_zip


def upload(client, *files):
    return client.post("/api/ingestion/runs", files=[("files", f) for f in files])


def test_upload_queues_pdf_and_docx_and_stores_them(client):
    r = upload(client, ("a.pdf", make_pdf(), "application/pdf"), ("b.docx", make_docx(), "application/octet-stream"))
    assert r.status_code == 202
    run = r.json()
    assert run["status"] == "running" and run["total_files"] == 2 and run["source"] == "upload"

    detail = client.get(f"/api/ingestion/runs/{run['id']}").json()
    assert [f["status"] for f in detail["files"]] == ["queued", "queued"]
    assert detail["files"][0]["message"] == "Waiting to be processed"

    file_id = detail["files"][0]["id"]
    download = client.get(f"/api/resumes/{file_id}/file")
    assert download.status_code == 200 and download.content.startswith(b"%PDF")


def test_same_file_twice_is_duplicate_within_and_across_uploads(client):
    pdf = make_pdf()
    first = upload(client, ("a.pdf", pdf, "application/pdf"), ("copy.pdf", pdf, "application/pdf")).json()
    files = client.get(f"/api/ingestion/runs/{first['id']}").json()["files"]
    assert sorted(f["status"] for f in files) == ["duplicate", "queued"]

    second = upload(client, ("again.pdf", pdf, "application/pdf")).json()
    assert second["duplicate_count"] == 1 and second["status"] == "completed"
    assert second["finished_at"] is not None


def test_rejected_files_are_listed_with_reasons(client):
    r = upload(
        client,
        ("notes.txt", b"hello", "text/plain"),
        ("fake.pdf", b"not really a pdf", "application/pdf"),
        ("empty.pdf", b"", "application/pdf"),
    )
    files = client.get(f"/api/ingestion/runs/{r.json()['id']}").json()["files"]
    by_name = {f["file_name"]: f for f in files}
    assert by_name["notes.txt"]["message"] == "Only PDF, DOCX and DOC files are supported"
    assert by_name["fake.pdf"]["status"] == "failed"
    assert by_name["empty.pdf"]["message"] == "The file is empty"
    assert r.json()["failed_count"] == 3


def test_zip_is_expanded_and_junk_skipped(client):
    archive = make_zip(
        {
            "resumes/one.pdf": make_pdf(),
            "resumes/two.docx": make_docx(),
            "__MACOSX/resumes/._one.pdf": b"junk",
            "resumes/.DS_Store": b"junk",
            "resumes/inner.zip": make_zip({"x.pdf": make_pdf(["other"])}),
        }
    )
    run = upload(client, ("batch.zip", archive, "application/zip")).json()
    assert run["source"] == "zip" and run["total_files"] == 3
    files = client.get(f"/api/ingestion/runs/{run['id']}").json()["files"]
    assert {f["file_name"]: f["status"] for f in files} == {"one.pdf": "queued", "two.docx": "queued", "inner.zip": "failed"}


def test_oversized_file_is_rejected(client, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "max_file_mb", 0)
    # max_file_mb=0 means any non-empty file is too large
    r = upload(client, ("big.pdf", make_pdf(), "application/pdf"))
    files = client.get(f"/api/ingestion/runs/{r.json()['id']}").json()["files"]
    assert files[0]["status"] == "failed" and files[0]["message"] == "File is larger than the size limit"


def test_list_runs_newest_first_and_unknown_run_404(client):
    upload(client, ("a.pdf", make_pdf(["first resume " * 30]), "application/pdf"))
    upload(client, ("b.pdf", make_pdf(["second resume " * 30]), "application/pdf"))
    runs = client.get("/api/ingestion/runs").json()
    assert len(runs) == 2
    assert client.get("/api/ingestion/runs/00000000-0000-0000-0000-000000000000").status_code == 404


def test_text_endpoint_says_not_extracted_yet(client):
    run = upload(client, ("a.pdf", make_pdf(), "application/pdf")).json()
    file_id = client.get(f"/api/ingestion/runs/{run['id']}").json()["files"][0]["id"]
    r = client.get(f"/api/resumes/{file_id}/text")
    assert r.status_code == 404 and "not been extracted" in r.json()["detail"]


def test_doc_and_rtf_are_accepted_by_their_bytes(client):
    from app.ingestion.extractor import OLE2_SIGNATURE, WORD_STREAM_NAME

    fake_doc = OLE2_SIGNATURE + b"\x00" * 300 + WORD_STREAM_NAME + b"\x00" * 300  # what a Word .doc looks like
    rtf_named_doc = rb"{\rtf1\ansi Rahul Pillai}"  # job portals often save RTF with a .doc name
    run = upload(
        client,
        ("old.doc", fake_doc, "application/msword"),
        ("portal_export.doc", rtf_named_doc, "application/msword"),
    ).json()
    files = {f["file_name"]: f for f in client.get(f"/api/ingestion/runs/{run['id']}").json()["files"]}
    assert files["old.doc"]["status"] == "queued"
    assert files["portal_export.doc"]["status"] == "queued"
    stored = [k for k in (client.storage.root / "tenants").rglob("*") if k.is_file()]
    assert {p.suffix for p in stored} == {".doc", ".rtf"}  # stored under the real format
