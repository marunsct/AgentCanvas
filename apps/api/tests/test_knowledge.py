"""S24 Knowledge Studio: knowledge bases, ingestion, chunking, hybrid search with citations, the Search knowledge
block on the server and in exports, and retrieval scores."""

from __future__ import annotations

import asyncio
import io
import json
import socket
import zipfile
from itertools import pairwise

import httpx
import pytest

from agentcanvas import knowledge_search as ks
from agentcanvas.evaluation import Observation, Spec, score
from agentcanvas.services import knowledge as kn

P = "/v1/projects/prj_default"


# ------------------------------------------------------------------ search core ----
def test_chunking_strategies():
    text = "# Leave\n\nYou get 25 days.\n\nCarry over 5.\n\n## Sick leave\n\nCall in before 10am. Bring a note."
    md = ks.chunk_text(text, strategy="markdown", size=200)
    assert [c["heading"] for c in md] == ["Leave", "Sick leave"]
    assert md[0]["text"] == "You get 25 days.\nCarry over 5."
    paras = ks.chunk_text(text, strategy="paragraphs", size=100)
    assert all(len(c["text"]) <= 100 for c in paras) and paras[0]["heading"] is None
    sentences = ks.chunk_text("One. Two! Three? " * 40, strategy="sentences", size=100)
    assert len(sentences) > 3 and all(len(c["text"]) <= 100 for c in sentences)
    fixed = ks.chunk_text("x" * 1000, strategy="fixed", size=400, overlap=100, page=3)
    assert [len(c["text"]) for c in fixed] == [400, 400, 400] and fixed[0]["page"] == 3
    assert ks.chunk_text("word " * 500, strategy="paragraphs", size=300)  # a long paragraph is split at words


@pytest.mark.parametrize("length", [1, 99, 100, 101, 780, 800, 801, 1500, 1501, 5000])
def test_fixed_windows_cover_the_text_and_none_repeats_the_one_before(length):
    """A text a little shorter than a window gave a second chunk that held only the end of the first: found twice, it
    took two of a search's places."""
    text = "".join(chr(0x4E00 + i) for i in range(length))  # each character once
    parts = [c["text"] for c in ks.chunk_text(text, strategy="fixed", size=800, overlap=100)]
    assert all(b not in a for a, b in pairwise(parts))
    assert parts[0] + "".join(p[100:] for p in parts[1:]) == text


def test_markdown_headings_are_parsed_in_linear_time():
    """A heading line with a long run of spaces made the old pattern backtrack cubically (seconds per line)."""
    import time

    started = time.perf_counter()
    assert ks.chunk_text("# a" + " " * 40_000 + "x\nbody", strategy="markdown")[0]["text"] == "body"
    ks.chunk_text("## a" + " #" * 20_000 + " " * 20_000 + "\n# b" + "\t" * 40_000 + "y", strategy="markdown")
    assert time.perf_counter() - started < 1.0
    text = "# Title ##\nbody\n   ## C# tips #\nmore\n#not a heading\n    # indented code"
    md = ks.chunk_text(text, strategy="markdown", size=200)
    assert [(c["heading"], c["text"]) for c in md] == [
        ("Title", "body"),
        ("C# tips", "more\n#not a heading\n    # indented code"),
    ]


def test_html_without_end_tags_keeps_its_body():
    """I-5: <head> without </head> (valid HTML5; minifiers drop it) or a <nav> never closed hid the whole page."""
    title, text = kn.html_text("<html><head><title>Leave</title><meta charset=utf-8><body><h1>Leave</h1><p>25 days")
    assert title == "Leave" and text == "# Leave\n\n25 days"
    assert kn.html_text("<head><title>T</title><p>Body text")[1] == "Body text"  # no <body> tag either
    page = "<body><header><nav><a>Home</a><a>About</a></header><main><p>Carry over 5 days.</p></main><footer>(c)"
    assert kn.html_text(page)[1] == "Carry over 5 days."
    icon = "<title>Leave</title><p>25 days<svg><title>Calendar icon</title></svg>"
    assert kn.html_text(icon) == ("Leave", "25 days")  # a picture's title is not the page's
    assert kn.html_text("<div><nav>menu</nav><p>a<p>b</div><svg><path/><text>x</text></svg>c")[1] == "a\n\nb\n\nc"


def test_markdown_headings_inside_code_fences_are_code():
    """I-11: a `# comment` in a fenced shell or Python block started a new section and cut the code in two."""
    text = (
        "# Install\n\nRun:\n\n```bash\n# update first\napt update\n```\n\nThen:\n\n"
        "~~~~\n# not a heading\n~~~ still code\n~~~~\n\n## Use\n\nCall it.\n\n```\n```python\n# code\n```"
    )
    md = ks.chunk_text(text, strategy="markdown", size=2000)
    assert [c["heading"] for c in md] == ["Install", "Use"]
    assert "# update first\napt update" in md[0]["text"] and "# not a heading\n~~~ still code" in md[0]["text"]
    assert "# code" in md[1]["text"]


def test_word_zip_bombs_are_refused_before_parsing(monkeypatch):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", b"\0" * (2 * 1024 * 1024))
    monkeypatch.setattr(kn, "MAX_DOCX_UNZIPPED", 1024 * 1024)
    with pytest.raises(Exception, match="unpacks to more than 1 MB"):
        kn.extract("bomb.docx", buf.getvalue())


def test_builtin_embedder_matches_word_forms_and_typos():
    a, b, c = ks.builtin_embed(["reimbursement of expenses", "expense reimbursed", "parental leave for fathers"])
    assert len(a) == ks.DIM and abs(sum(x * x for x in a) - 1) < 1e-3
    assert ks.cosine(a, b) > ks.cosine(a, c) + 0.2
    assert ks.builtin_embed(["vacaton"]) and ks.cosine(*ks.builtin_embed(["vacaton days", "vacation days"])) > 0.6
    assert ks.builtin_embed(["same"]) == ks.builtin_embed(["same"])  # deterministic: exports search the same way


@pytest.mark.parametrize(
    ("query", "found"),
    [
        ("Müller", "de"),
        ("отпуск", "ru"),
        ("ΑΔΕΙΑ", "el"),
        ("休暇", "ja"),
        ("naïve", "fr"),
        ("l'été", "fr"),
        ("25", "de"),
    ],
)
def test_words_of_every_script_are_found(query, found):
    """Only a to z counted as letters: "Müller" was searched for as "m" and "ller", and a word in another script not
    at all."""
    texts = {
        "de": "Frau Müller genehmigt 25 Tage Urlaub",
        "ru": "Каждый сотрудник получает отпуск",
        "el": "Κάθε εργαζόμενος παίρνει αδεια",
        "ja": "有給 休暇 は 毎年 です",
        "fr": "Une idée naïve pour l'été",
        "en": "The mill is closed in July",
    }
    chunks = [{"id": k, "doc_id": k, "title": "", "source": k, "text": t} for k, t in texts.items()]
    for c, v in zip(chunks, ks.builtin_embed([c["text"] for c in chunks]), strict=True):
        c["vector"] = v
    for mode in ("keyword", "semantic", "hybrid"):
        hits = ks.search(ks.Index(chunks), query, mode=mode, top_k=1)
        assert [h["doc_id"] for h in hits] == [found], mode


def _index() -> ks.Index:
    docs = {
        "vacation": "Everyone gets 25 vacation days a year; up to 5 carry over.",
        "laptops": "New hires get a laptop on day one. Report a lost laptop to IT.",
        "pension": "The company adds 5% of salary to your pension plan.",
    }
    chunks = [
        {"id": k, "doc_id": k, "title": k.title(), "source": f"{k}.md", "text": t, "page": None, "heading": None}
        for k, t in docs.items()
    ]
    for c, v in zip(chunks, ks.builtin_embed([ks.embed_text(c) for c in chunks]), strict=True):
        c["vector"] = v
    return ks.Index(chunks)


def test_search_modes_scores_and_citations():
    index = _index()
    for mode in ks.MODES:
        found = ks.search(index, "how many vacation days", mode=mode, top_k=2)
        assert found[0]["id"] == "vacation", mode
        assert [r["cite"] for r in found] == list(range(1, len(found) + 1))
    assert ks.search(index, "zzz qqq", mode="keyword") == []  # nothing matches: nothing returned
    assert ks.search(index, "laptop", mode="keyword", min_score=99) == []
    assert ks.sources(ks.search(index, "pension", top_k=1)) == [
        {"cite": 1, "title": "Pension", "source": "pension.md", "page": None}
    ]
    with pytest.raises(ValueError, match="unknown search mode"):
        ks.search(index, "x", mode="fuzzy")


def test_scores_are_on_one_scale_in_every_mode():
    """E-3: hybrid scores were reciprocal-rank sums (at most 0.033), so a minimum score of 0.1 found nothing; BM25
    scores had no upper bound."""
    index = _index()
    for mode in ks.MODES:
        found = ks.search(index, "lost laptop", mode=mode)
        assert found and all(0 < r["score"] <= 1 for r in found), (mode, found)
        assert ks.search(index, "lost laptop", mode=mode, min_score=0.1)[0]["id"] == "laptops", mode
    assert ks.search(index, "lost laptop", mode="keyword")[0]["score"] == 1.0  # the best match
    assert ks.search(index, "lost laptop", mode="hybrid")[0]["score"] == 1.0  # first in both rankings


def test_vectors_of_another_model_are_not_compared():
    """E-2: a 1536-d query zipped with 512-d chunk vectors gave noise; such a search is by keywords instead."""
    index = _index()
    other = [0.03] * 1536
    for mode in ("semantic", "hybrid"):
        assert ks.search(index, "lost laptop", mode=mode, query_vector=other) == ks.search(
            index, "lost laptop", mode="keyword"
        )
    with pytest.raises(ValueError):
        ks.cosine([1.0, 0.0], [1.0, 0.0, 0.0])


async def test_a_stale_knowledge_base_is_searched_by_keywords_until_it_is_reindexed(app):
    """E-2: after a change of embedding model the old vectors were compared with a query embedded by the new model,
    and the export shipped them under the new model's name."""
    calls: list[list[str]] = []

    async def provider(texts):
        calls.append(list(texts))
        return [[float(len(t) % 7), 1.0, 0.5] for t in texts]

    def factory(spec, secrets):
        return kn.builtin_embed if (spec.get("model") or ks.BUILTIN) == ks.BUILTIN else provider

    async with app.state.db.sessionmaker() as s:
        svc = kn.KnowledgeService(s, embedder=factory)
        kb = await svc.create("prj_default", "stale-test")
        for title, text in (("Leave", "Everyone gets 25 vacation days."), ("IT", "Report a lost laptop to IT.")):
            await svc.add(kb.id, title=title, text=text)
        kb = await svc.update(kb.id, embedding=kn.Embedding(model="fake:embed-3"))
        assert kb.stale
        for mode in ks.MODES:
            found = await svc.search(kb, "lost laptop", mode=mode)
            assert [r["title"] for r in found] == ["IT"]
            assert found == await svc.search(kb, "lost laptop", mode="keyword")
        assert calls == []  # the query is not embedded with a model the vectors did not come from
        assert '"vector"' not in await svc.export(kb)
        kb = await svc.reindex(kb.id)
        assert not kb.stale and '"vector"' in await svc.export(kb)
        calls.clear()
        await svc.search(kb, "lost laptop", mode="semantic")
        assert calls == [["lost laptop"]]


async def test_an_export_reads_the_database_in_batches_and_caches_nothing(app, monkeypatch):
    """I-6: an export built the whole in-memory index (every vector a list of Python floats) and cached it, and
    the cache held up to 16 such bases however big they were."""
    from array import array

    async def provider(texts):
        return [[0.25, float(len(t) % 5), 1.0] for t in texts]

    def factory(spec, secrets):
        return kn.builtin_embed if (spec.get("model") or ks.BUILTIN) == ks.BUILTIN else provider

    monkeypatch.setattr(kn, "EXPORT_BATCH", 2)
    async with app.state.db.sessionmaker() as s:
        svc = kn.KnowledgeService(s, embedder=factory)
        kb = await svc.create("prj_default", "export-batches", embedding=kn.Embedding(model="fake:embed-3"))
        for i in range(5):
            await svc.add(kb.id, title=f"Doc {i}", text=f"# Doc {i}\n\nPolicy number {i} says something.")
        kb = await svc.get(kb.id)
        kn.forget(kb.id)
        exported = await svc.export(kb)
        assert kb.id not in kn._INDEX  # one-off: not kept in memory
        header, chunks = ks.load_jsonl(exported)
        assert header["embedding"]["model"] == "fake:embed-3" and len(chunks) == 5
        index = await svc.index(kb)
        assert exported == ks.dump_jsonl(kb.name, kb.embedding, index.chunks)  # the same file as from the index
        assert all(isinstance(c["vector"], array) for c in index.chunks)  # float32, not lists of floats
        assert [c["title"] for c in index.chunks] == [f"Doc {i}" for i in range(5)]

        monkeypatch.setattr(kn, "INDEX_CACHE_BYTES", 100)  # bigger than the cache may hold: built, not kept
        kn.forget(kb.id)
        assert len((await svc.index(kb)).chunks) == 5 and kb.id not in kn._INDEX


async def test_an_in_process_search_ranks_off_the_event_loop_with_lengths_computed_once(app, monkeypatch):
    """I-16: ranking every chunk ran on the event loop, and each query recomputed every chunk vector's length."""
    import threading

    index = ks.Index([{"id": "a", "text": "x", "vector": [3.0, 4.0]}, {"id": "b", "text": "y", "vector": None}])
    assert index.norms == [5.0, 0.0]
    assert index.semantic([3.0, 4.0]) == [pytest.approx(1.0), 0.0]

    threads: list[str] = []
    real = ks.search

    def spy(*args, **kwargs):
        threads.append(threading.current_thread().name)
        return real(*args, **kwargs)

    monkeypatch.setattr(ks, "search", spy)
    async with app.state.db.sessionmaker() as s:
        svc = kn.KnowledgeService(s)
        kb = await svc.create("prj_default", "threads")
        await svc.add(kb.id, title="Leave", text="Everyone gets 25 vacation days.")
        if await svc.pgvector() is not None:
            pytest.skip("searched by Postgres")
        assert (await svc.search(await svc.get(kb.id), "vacation"))[0]["title"] == "Leave"
    assert threads and threads[0] != threading.main_thread().name


async def test_a_file_is_embedded_with_the_title_it_is_cited_by(app):
    """E-12: a PDF or Word file was embedded with its metadata title but searched and cited by its file name, so
    its vectors changed on the next reindex."""
    import docx

    d = docx.Document()
    d.core_properties.title = "Microsoft Word - final v7"
    d.add_paragraph("Book flights through the travel portal at least two weeks ahead.")
    buf = io.BytesIO()
    d.save(buf)
    async with app.state.db.sessionmaker() as s:
        svc = kn.KnowledgeService(s)
        kb = await svc.create("prj_default", "titles")
        await svc.add_file(kb.id, "travel.docx", buf.getvalue())
        before = {c["id"]: c["vector"] for c in (await svc.index(await svc.get(kb.id))).chunks}
        [found] = await svc.search(await svc.get(kb.id), "travel portal", top_k=1)
        assert found["title"] == "travel"
        await svc.reindex(kb.id)
        after = {c["id"]: c["vector"] for c in (await svc.index(await svc.get(kb.id))).chunks}
        assert before == after


def test_retrieval_metrics():
    m = ks.retrieval_metrics(["a", "x", "b", "y"], ["a", "b"], k=3)
    assert m == {"recall": 1.0, "precision": 2 / 3, "hit": 1.0, "mrr": 1.0}
    assert ks.retrieval_metrics(["x", "a"], ["a"], k=2)["mrr"] == 0.5
    assert ks.retrieval_metrics([], ["a"], k=3) == {"recall": 0.0, "precision": 0.0, "hit": 0.0, "mrr": 0.0}


def test_jsonl_round_trip_recomputes_builtin_vectors():
    index = _index()
    text = ks.dump_jsonl("hr", {"model": "builtin"}, index.chunks)
    assert '"vector"' not in text  # recomputed on load: smaller exports
    header, chunks = ks.load_jsonl(text)
    assert header["knowledge_base"] == "hr" and chunks[0]["vector"] == index.chunks[0]["vector"]
    index.chunks[0]["text"] = "one\u2028two\u2029three\x85four"  # line ends to Python, not to JSON
    assert ks.load_jsonl(ks.dump_jsonl("hr", {}, index.chunks))[1][0]["text"] == "one\u2028two\u2029three\x85four"
    provider = ks.dump_jsonl("hr", {"model": "openai:text-embedding-3-small"}, index.chunks)
    assert '"vector"' in provider
    with pytest.raises(ValueError, match="not a knowledge base file"):
        ks.load_jsonl('{"id": 1}\n')


def test_a_document_with_unicode_line_separators_survives_the_export():
    """PDF text often holds U+2028; JSON keeps it as it is, and str.splitlines() would cut the line there."""
    kept = ks.dump_jsonl("hr", {"model": "builtin"}, [{**_index().chunks[0], "text": "a\u2028b\u2029c\x85d"}])
    assert "\u2028" in kept
    assert [c["text"] for c in ks.load_jsonl(kept)[1]] == ["a\u2028b\u2029c\x85d"]


# --------------------------------------------------------------------- extraction ----
def _pdf(pages: list[str]) -> bytes:
    """A minimal PDF with one line of text per page."""
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", ""]
    kids = []
    for i, text in enumerate(pages):
        page_no, content_no = 4 + 2 * i, 5 + 2 * i
        kids.append(f"{page_no} 0 R")
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET"
        objs += [
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> "
            f"/Contents {content_no} 0 R >>",
            f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
        ]
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(pages)} >>"
    objs.insert(2, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    out, offsets = b"%PDF-1.4\n", []
    for n, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n{body}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets).encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


def _docx() -> bytes:
    import docx

    d = docx.Document()
    d.add_heading("Travel policy", level=1)
    d.add_paragraph("Book flights through the travel portal at least two weeks ahead.")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def test_extract_files():
    title, text = kn.extract("guide.pdf", _pdf(["Pension plan basics", "Second page about laptops"]))
    assert title == "guide" and text.split("\f") == ["Pension plan basics", "Second page about laptops"]
    title, text = kn.extract("travel.docx", _docx())
    assert "# Travel policy" in text and "travel portal" in text
    html = "<html><head><title>Help</title><script>evil()</script></head>"
    html += "<body><h2>Refunds</h2><p>Within 30 days.</p></body></html>"
    title, text = kn.extract("help.html", html.encode())
    assert title == "Help" and "evil" not in text and "## Refunds" in text and "Within 30 days." in text
    assert kn.extract("notes.md", b"# Notes\n\nhello") == ("Notes", "# Notes\n\nhello")
    assert kn.extract("notes.md", b"\xef\xbb\xbf# Notes\n\nhello") == ("Notes", "# Notes\n\nhello")  # Notepad's BOM
    with pytest.raises(Exception, match="unsupported file type"):
        kn.extract("tool.exe", b"MZ")
    with pytest.raises(Exception, match="binary"):
        kn.extract("data.txt", b"\x00\x01\x02")
    with pytest.raises(Exception, match="could not be read"):
        kn.extract("broken.pdf", b"not a pdf")


# ---------------------------------------------------------------------------- API ----
async def new_kb(api, name: str = "docs", **body) -> dict:
    r = await api.post(f"{P}/knowledge", json={"name": name, **body})
    assert r.status_code == 201, r.text
    return r.json()


async def test_a_project_sets_the_chunking_new_knowledge_bases_start_with(api_client):
    d = f"{P}/knowledge-defaults"
    assert (await api_client.get(d)).json() == {"chunking": {"strategy": "markdown", "size": 800, "overlap": 100}}
    fixed = {"strategy": "fixed", "size": 300, "overlap": 30}
    assert (await api_client.put(d, json={"chunking": fixed})).json() == {"chunking": fixed}
    assert (await api_client.get(d)).json() == {"chunking": fixed}
    assert (await new_kb(api_client, "own"))["chunking"] == fixed  # a new one starts with the project's
    explicit = {"strategy": "sentences", "size": 500, "overlap": 0}
    assert (await new_kb(api_client, "named", chunking=explicit))["chunking"] == explicit  # one that says wins
    sizes = {"own": 300, "named": 500}
    assert {k["name"]: k["chunking"]["size"] for k in (await api_client.get(f"{P}/knowledge")).json()} == sizes
    later = {"strategy": "paragraphs", "size": 1000, "overlap": 0}
    assert (await api_client.put(d, json={"chunking": later})).status_code == 200
    assert {k["name"]: k["chunking"]["size"] for k in (await api_client.get(f"{P}/knowledge")).json()} == sizes
    assert (await api_client.put(d, json={"chunking": {"strategy": "fixed", "size": 5}})).status_code == 422


async def test_concurrent_changes_each_bump_the_version(app, api_client):
    """Two changes made from stale copies both count: `version` is bumped in SQL, so no search cache keeps an index
    one of them made stale."""
    kb = await new_kb(api_client)
    async with app.state.db.sessionmaker() as s1, app.state.db.sessionmaker() as s2:
        a, b = kn.KnowledgeService(s1), kn.KnowledgeService(s2)
        start = (await a.get(kb["id"])).version
        assert (await b.get(kb["id"])).version == start  # both hold the same version
        await a.update(kb["id"], description="one")
        after = await b.update(kb["id"], description="two")
        assert after.version == start + 2
    async with app.state.db.sessionmaker() as s:
        assert (await kn.KnowledgeService(s).get(kb["id"])).version == start + 2


async def test_knowledge_base_lifecycle(api_client):
    kb = await new_kb(api_client, description="Team docs")
    assert kb["chunking"] == {"strategy": "markdown", "size": 800, "overlap": 100}
    assert kb["embedding"] == {"model": "builtin"} and kb["documents"] == 0 and not kb["stale"]
    assert (await api_client.post(f"{P}/knowledge", json={"name": "docs"})).status_code == 409
    assert (await api_client.post(f"{P}/knowledge", json={"name": "Bad Name"})).status_code == 422
    r = await api_client.post(f"{P}/knowledge", json={"name": "other", "embedding": {"model": "nope:model"}})
    assert r.status_code == 422 and "cannot be used" in r.json()["detail"]

    k = f"/v1/knowledge/{kb['id']}"
    files = [
        ("files", ("leave.md", b"# Leave\n\nEveryone gets 25 vacation days a year.", "text/markdown")),
        (
            "files",
            ("guide.pdf", _pdf(["Pension plan basics", "Laptops are replaced every three years"]), "application/pdf"),
        ),
        ("files", ("travel.docx", _docx(), "application/octet-stream")),
    ]
    r = await api_client.post(f"{k}/documents", files=files)
    assert r.status_code == 201, r.text
    docs = r.json()
    assert [d["name"] for d in docs] == ["leave.md", "guide.pdf", "travel.docx"] and all(d["chunks"] for d in docs)
    r = await api_client.post(f"{k}/documents/text", json={"title": "Canteen", "text": "Lunch is served from noon."})
    assert r.status_code == 201 and r.json()["source"] == "text"
    again = await api_client.post(f"{k}/documents/text", json={"title": "Copy", "text": "Lunch is served from noon."})
    assert again.status_code == 409  # the same text twice
    bad = await api_client.post(f"{k}/documents", files=[("files", ("x.exe", b"MZ", "application/octet-stream"))])
    assert bad.status_code == 422

    chunks = (await api_client.get(f"{k}/documents/{docs[1]['id']}/chunks")).json()
    assert [c["page"] for c in chunks] == [1, 2]
    r = await api_client.post(f"{k}/search", json={"query": "when are laptops replaced", "top_k": 2})
    assert r.status_code == 200, r.text
    top = r.json()["results"][0]
    assert top["source"] == "guide.pdf" and top["page"] == 2 and top["cite"] == 1 and top["chunk_id"]
    kw = (await api_client.post(f"{k}/search", json={"query": "vacation", "mode": "keyword"})).json()["results"]
    assert kw[0]["title"] == "Leave"

    patched = (await api_client.patch(k, json={"chunking": {"strategy": "fixed", "size": 100, "overlap": 20}})).json()
    assert patched["stale"] and patched["version"] > kb["version"]
    reindexed = (await api_client.post(f"{k}/reindex")).json()
    assert not reindexed["stale"] and reindexed["chunks"] >= patched["chunks"]
    assert reindexed["documents"] == 4

    assert (await api_client.delete(f"{k}/documents/{docs[0]['id']}")).status_code == 204
    assert len((await api_client.get(f"{k}/documents")).json()) == 3
    listed = (await api_client.get(f"{P}/knowledge")).json()
    assert [x["name"] for x in listed] == ["docs"] and listed[0]["documents"] == 3
    assert (await api_client.delete(k)).status_code == 204
    assert (await api_client.get(k)).status_code == 404


async def test_an_upload_with_one_bad_file_adds_none_of_them(api_client):
    """C-8: files that fail late (the same text twice, unreadable) leave nothing behind, so a retry works."""
    kb = await new_kb(api_client)
    k = f"/v1/knowledge/{kb['id']}"
    leave = ("files", ("leave.md", b"# Leave\n\nEveryone gets 25 vacation days a year.", "text/markdown"))
    pension = ("files", ("pension.md", b"# Pension\n\nThe plan matches 5 percent.", "text/markdown"))
    copy = ("files", ("copy.md", b"# Leave\n\nEveryone gets 25 vacation days a year.", "text/markdown"))
    twice = await api_client.post(f"{k}/documents", files=[leave, pension, copy])
    assert twice.status_code == 409, twice.text
    unreadable = await api_client.post(
        f"{k}/documents", files=[leave, ("files", ("x.exe", b"MZ", "application/octet-stream"))]
    )
    assert unreadable.status_code == 422, unreadable.text
    assert (await api_client.get(f"{k}/documents")).json() == []
    assert (await api_client.get(k)).json()["version"] == kb["version"]
    retry = await api_client.post(f"{k}/documents", files=[leave, pension])
    assert retry.status_code == 201 and [d["name"] for d in retry.json()] == ["leave.md", "pension.md"]
    assert (await api_client.get(k)).json()["documents"] == 2


async def test_a_web_address_that_does_not_exist_is_said_in_words(api_client, monkeypatch):
    """It said "[Errno -2] Name or service not known"."""

    async def unknown(*_a: object, **_k: object) -> list:
        raise socket.gaierror(-2, "Name or service not known")

    kb = await new_kb(api_client, "typo")
    monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", unknown)
    r = await api_client.post(f"/v1/knowledge/{kb['id']}/documents/url", json={"url": "https://docs.exmaple.test/a"})
    assert r.status_code == 422
    assert r.json()["detail"].startswith("'docs.exmaple.test' was not found: check the address"), r.text


async def test_web_pages_are_fetched_safely(app, api_client):
    kb = await new_kb(api_client, "web")
    k = f"/v1/knowledge/{kb['id']}"
    # without a test transport the real resolver runs: internal addresses are refused before any request
    for url in ("http://127.0.0.1:8000/admin", "http://169.254.169.254/latest/meta-data", "file:///etc/passwd"):
        r = await api_client.post(f"{k}/documents/url", json={"url": url})
        assert r.status_code == 422, (url, r.text)

    def serve(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/old":
            return httpx.Response(301, headers={"location": "/faq"})
        if request.url.path == "/faq":
            body = "<html><title>FAQ</title><body><p>Shipping takes three days.</p></body></html>"
            return httpx.Response(200, text=body, headers={"content-type": "text/html; charset=utf-8"})
        if request.url.path == "/image.png":
            return httpx.Response(200, content=b"\x89PNG", headers={"content-type": "image/png"})
        return httpx.Response(404)

    app.state.knowledge_transport = httpx.MockTransport(serve)
    r = await api_client.post(f"{k}/documents/url", json={"url": "https://shop.example/old"})
    assert r.status_code == 201, r.text
    assert r.json()["url"] == "https://shop.example/faq" and r.json()["name"] == "FAQ"
    assert (
        await api_client.post(f"{k}/documents/url", json={"url": "https://shop.example/image.png"})
    ).status_code == 422
    assert (await api_client.post(f"{k}/documents/url", json={"url": "https://shop.example/gone"})).status_code == 422


NOTE = "Öffnungszeiten: 9–17 Uhr, Kaffee 2 €, “fragen”"  # noqa: RUF001


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1252", "utf-16", "utf-16-be", "utf-32"])
def test_text_files_are_read_in_the_encoding_they_were_written_in(encoding):
    data = NOTE.encode(encoding)
    if encoding == "utf-16-be":  # Python writes no byte order mark for it, Windows does
        data = b"\xfe\xff" + data
    assert kn.extract("hours.txt", data) == ("hours", NOTE)
    assert kn.extract("hours.md", data)[1] == NOTE and kn.extract("hours.html", data)[1] == NOTE


def test_a_damaged_character_and_a_binary_file():
    damaged = "Größe, Maß, Süd".encode() + b" \xff"
    assert kn.extract("a.txt", damaged)[1] == "Größe, Maß, Süd \ufffd"  # still UTF-8
    for data in (b"\x7fELF\x00\x01", b"text\x00more"):
        with pytest.raises(kn.InvalidInput, match="binary"):
            kn.extract("a.txt", data)


@pytest.mark.parametrize(("header", "head", "encoding"), [
    ("text/html; charset=shift_jis", "", "shift_jis"),
    ("text/html", '<meta charset="shift_jis">', "shift_jis"),
    ("text/html", '<meta http-equiv="Content-Type" content="text/html; charset=iso-8859-2">', "iso-8859-2"),
    ("text/html; charset=iso-8859-1", "", "cp1252"),
    ("text/html", '<meta charset="utf-16">', "utf-8"),
    ("text/html; charset=nonsense", "", "utf-8"),
    ("text/html; charset=base64", "", "utf-8"),
    ("text/html", "", "cp1252"),
])  # fmt: skip
async def test_a_web_page_is_read_in_the_encoding_it_names(header, head, encoding):
    text = {"shift_jis": "営業時間は九時から", "iso-8859-2": "Zażółć gęślą jaźń"}.get(encoding, NOTE)
    page = f"<html><head>{head}<title>Hours</title></head><body><p>{text}</p></body></html>".encode(encoding)
    site = httpx.MockTransport(lambda _r: httpx.Response(200, content=page, headers={"content-type": header}))
    assert (await kn.fetch_url("https://shop.example/hours", site))[1:] == ("Hours", text)


@pytest.mark.parametrize(("error", "says"), [
    (httpx.ReadTimeout("slow"), "slow.example did not answer within"),
    (httpx.ConnectTimeout("slow"), "slow.example did not answer within"),
    (httpx.ConnectError("refused"), "slow.example could not be read"),
    (httpx.RemoteProtocolError("cut off"), "slow.example could not be read"),
])  # fmt: skip
async def test_a_page_that_does_not_answer_is_said_not_a_server_error(app, api_client, error, says):
    kb = await new_kb(api_client, "slow")

    def serve(request: httpx.Request) -> httpx.Response:
        raise error

    app.state.knowledge_transport = httpx.MockTransport(serve)
    r = await api_client.post(f"/v1/knowledge/{kb['id']}/documents/url", json={"url": "https://slow.example/a"})
    assert r.status_code == 422 and says in r.json()["detail"], r.text


async def test_viewers_search_but_do_not_change(app, api_client):
    from agentcanvas.api.deps import CurrentUser, current_user

    kb = await new_kb(api_client, "ro")
    app.dependency_overrides[current_user] = lambda: CurrentUser(
        id="usr_dev", org_id="org_default", role="viewer", memberships={"org_default": "viewer"}
    )
    try:
        assert (await api_client.post(f"/v1/knowledge/{kb['id']}/search", json={"query": "x"})).status_code == 200
        r = await api_client.post(f"/v1/knowledge/{kb['id']}/documents/text", json={"title": "t", "text": "x"})
        assert r.status_code == 403
    finally:
        app.dependency_overrides.pop(current_user)


# ---------------------------------------------------- the block, exports, retrieval scores ----
def search_flow(wf_id: str, mode: str = "hybrid", kb: str = "handbook") -> dict:
    return {
        "ir_version": "1.1", "id": wf_id, "name": "Search",
        "state": {"channels": [{"name": "question", "io": "in"},
                               {"name": "passages", "io": "out", "type": {"type": "array"}},
                               {"name": "sources", "io": "out", "type": {"type": "array"}}]},
        "nodes": [{"id": "n_s", "type": "knowledge.search", "name": "search",
                   "config": {"knowledge_base": kb, "query": "{{ state.question }}", "mode": mode, "top_k": 3,
                              "output": "passages", "sources_output": "sources"}}],
        "edges": [{"id": "e1", "kind": "flow", "source": {"node": "START"}, "target": {"node": "n_s"}},
                  {"id": "e2", "kind": "flow", "source": {"node": "n_s"}, "target": {"node": "END"}}],
    }  # fmt: skip


async def run(api, wf: str, input: dict) -> dict:
    text = (await api.post(f"/v1/workflows/{wf}/runs/stream", json={"input": input})).text
    events = [json.loads(ln[6:]) for ln in text.splitlines() if ln.startswith("data: ")]
    assert events[-1]["type"] == "RUN_FINISHED", events[-1]
    return events[-1]["output"]


async def make_search_flow(api, mode: str = "hybrid", kb: str = "handbook") -> str:
    wf = (await api.post(f"{P}/workflows", json={"name": "Search"})).json()
    r = await api.put(
        f"/v1/workflows/{wf['id']}", json={"ir": search_flow(wf["id"], mode, kb)}, headers={"If-Match": "1"}
    )
    assert r.status_code == 200, r.text
    assert not [d for d in r.json()["diagnostics"] if d["severity"] == "error"], r.json()["diagnostics"]
    return wf["id"]


async def test_search_block_runs_on_the_server_and_ships_in_exports(api_client, tmp_path, monkeypatch):
    sample = await api_client.post(f"{P}/knowledge", json={"sample": "handbook"})
    assert sample.status_code == 201, sample.text
    assert sample.json()["documents"] == 22
    wf = await make_search_flow(api_client)
    out = await run(api_client, wf, {"question": "How many vacation days?"})
    assert out["passages"][0]["source"] == "vacation-policy.md" and out["passages"][0]["cite"] == 1
    assert out["sources"][0] == {"cite": 1, "title": "Vacation policy", "source": "vacation-policy.md", "page": None}

    missing = await make_search_flow(api_client, kb="nothing-here")
    r = await api_client.post(f"/v1/workflows/{missing}/runs/stream", json={"input": {"question": "x"}})
    assert "knowledge base 'nothing-here' not found" in r.text

    export = await api_client.get(f"/v1/workflows/{wf}/export.zip")
    assert "handbook" not in export.headers["content-disposition"]  # named after the workflow, not a knowledge base
    assert export.headers["content-disposition"].endswith('.zip"')
    data = export.content
    z = zipfile.ZipFile(io.BytesIO(data))
    shipped = [n for n in z.namelist() if n.endswith("/src/knowledge/handbook.jsonl")]
    assert shipped and any(n.endswith("src/agentcanvas/knowledge_search.py") for n in z.namelist())
    (tmp_path / "handbook.jsonl").write_bytes(z.read(shipped[0]))
    code = next(n for n in z.namelist() if n.endswith("/graph.py"))
    lacking = zipfile.ZipFile(io.BytesIO((await api_client.get(f"/v1/workflows/{missing}/export.zip")).content))
    assert not [n for n in lacking.namelist() if "/knowledge/" in n]  # still exports; its search says what is missing
    assert "ac.knowledge_search_node(" in z.read(code).decode()

    # the exported runtime searches the shipped file the same way the server does
    from agentcanvas.adapters.langchain import nodes as ac

    monkeypatch.setenv("AGENTCANVAS_KNOWLEDGE_DIR", str(tmp_path))
    node = ac.knowledge_search_node(knowledge_base="handbook", query="{{ state.question }}", output="p", top_k=3)
    found = (await node({"question": "How many vacation days?"}))["p"]
    assert [p["text"] for p in found] == [p["text"] for p in out["passages"]]


def test_retrieval_evaluator():
    passages = [{"id": "c1", "source": "vacation-policy.md", "title": "Vacation policy", "text": "25 days a year"},
                {"id": "c2", "source": "https://x.example/sick", "title": "Sick leave", "text": "call in"}]  # fmt: skip
    obs = Observation(output={"passages": passages}, reference={"relevant": ["vacation-policy"]})

    async def run(config: dict, ref: dict | None = None):
        o = obs.model_copy(update={"reference": ref}) if ref is not None else obs
        return await score(Spec(name="r", kind="retrieval", config=config), o)

    import asyncio

    s = asyncio.run(run({}))
    assert s.score == 1.0 and s.passed and "mrr@5 1.00" in s.comment
    assert asyncio.run(run({"metric": "precision", "k": 2})).score == 0.5
    assert asyncio.run(run({"match_by": "title"}, {"relevant": ["Sick leave"]})).score == 1.0
    assert asyncio.run(run({"match_by": "source"}, {"relevant": ["https://x.example/sick"]})).score == 1.0
    assert asyncio.run(run({"match_by": "text", "metric": "mrr"}, {"relevant": ["call in"]})).score == 0.5
    assert asyncio.run(run({"match_by": "id"}, {"relevant": "c2"})).score == 1.0
    # I-7: the reference was lower-cased and the passage id was not, so a mixed-case id never matched
    mixed = Observation(output={"passages": [{"id": "Doc-7#C2", "text": "x"}]}, reference={"relevant": ["Doc-7#C2"]})
    got = asyncio.run(score(Spec(name="r", kind="retrieval", config={"match_by": "id"}), mixed))
    assert got.score == 1.0
    none = asyncio.run(run({}, {}))
    assert none.score is None and "reference.relevant" in none.comment
    assert asyncio.run(run({"channel": "other"})).score == 0.0


def _measure(index: ks.Index, cases: list[dict], mode: str, k: int = 3) -> dict[str, float]:
    totals = {"recall": 0.0, "mrr": 0.0}
    for case in cases:
        qv = ks.builtin_embed([case["input"]["question"]])[0]
        found = ks.search(index, case["input"]["question"], mode=mode, top_k=k, query_vector=qv)
        m = ks.retrieval_metrics([r["source"].removesuffix(".md") for r in found], case["reference"]["relevant"], k)
        totals = {n: totals[n] + m[n] for n in totals}
    return {n: round(v / len(cases), 3) for n, v in totals.items()}


async def test_hybrid_search_beats_the_keyword_baseline_on_the_sample_eval_set(app, api_client):
    """The S24 exit: the RAG template's hybrid search finds the right handbook page more often than keyword
    search alone (recall@3 and MRR over 50 questions with typos and paraphrases)."""
    kb = (await api_client.post(f"{P}/knowledge", json={"sample": "handbook"})).json()
    cases = kn.sample_eval()
    assert len(cases) == 50
    async with app.state.db.sessionmaker() as s:
        svc = kn.KnowledgeService(s)
        index = await svc.index(await svc.get(kb["id"]))
    hybrid, keyword = _measure(index, cases, "hybrid"), _measure(index, cases, "keyword")
    assert hybrid["recall"] > keyword["recall"] and hybrid["mrr"] >= keyword["mrr"], (hybrid, keyword)
    assert hybrid["recall"] >= 0.9


async def test_an_experiment_scores_hybrid_against_keyword(app, api_client):
    """The same comparison as a user runs it: the sample eval set as a dataset, a retrieval evaluator, and an
    experiment with the keyword variant as the baseline target."""
    from test_experiments import finished

    assert (await api_client.post(f"{P}/knowledge", json={"sample": "handbook"})).status_code == 201
    wf = await make_search_flow(api_client)
    ds = (await api_client.post(f"/v1/workflows/{wf}/datasets", json={"name": "Handbook questions"})).json()
    examples = [{"input": c["input"], "reference": c["reference"], "metadata": c["metadata"]} for c in kn.sample_eval()]
    assert (await api_client.post(f"/v1/datasets/{ds['id']}/examples", json={"examples": examples})).status_code == 200
    body = {"name": "found it", "kind": "retrieval", "config": {"k": 3, "metric": "recall"}}
    assert (await api_client.post(f"/v1/workflows/{wf}/evaluators", json=body)).status_code == 201
    r = await api_client.post(
        f"/v1/workflows/{wf}/experiments",
        json={"dataset_id": ds["id"], "targets": [
            {"overrides": {"search": {"mode": "keyword"}}, "label": "keyword"}, {"label": "hybrid"}]},
    )  # fmt: skip
    assert r.status_code == 202, r.text
    exp = await finished(app, api_client, r.json()["id"])
    assert exp["status"] == "done", exp
    keyword, hybrid = ({e["evaluator"]: e["mean"] for e in t["evaluators"]}["found it"] for t in exp["summary"])
    assert hybrid > keyword, (hybrid, keyword)
    assert json.dumps(exp["summary"])  # serialisable for the comparison view


async def test_the_export_plan_names_the_knowledge_bases_the_workflow_searches_and_whether_the_project_has_them(
    api_client,
):
    """An export of a workflow that searches a base the project lacks leaves it out; the plan says so beforehand."""
    wf = (
        await api_client.post("/v1/projects/prj_default/workflows", json={"name": "QA", "template": "knowledge_qa"})
    ).json()
    plan = (await api_client.get(f"/v1/workflows/{wf['id']}/export/plan")).json()["prerequisites"]
    assert plan["knowledge"] == [{"name": "handbook", "found": False}]
    made = await api_client.post("/v1/projects/prj_default/knowledge", json={"name": "handbook", "sample": "handbook"})
    assert made.status_code in (200, 201), made.text
    plan = (await api_client.get(f"/v1/workflows/{wf['id']}/export/plan")).json()["prerequisites"]
    assert plan["knowledge"] == [{"name": "handbook", "found": True}]
    other = (await api_client.post("/v1/projects/prj_default/workflows", json={"name": "Plain"})).json()
    assert "knowledge" not in (await api_client.get(f"/v1/workflows/{other['id']}/export/plan")).json()["prerequisites"]


async def test_a_sitemap_with_an_unreadable_link_gives_the_others():
    def site(request: httpx.Request) -> httpx.Response:
        body = "".join(
            f"<loc>{u}</loc>"
            for u in ["http://[::1", "https://example.com:99999/x", "https://example.com/a", "ftp://example.com/b"]
        )
        kind = "urlset" if request.url.path == "/pages.xml" else "sitemapindex"
        if kind == "sitemapindex":
            body = body.replace("https://example.com/a", "https://example.com/pages.xml")
        return httpx.Response(200, text=f"<{kind}>{body}</{kind}>")

    found = await kn.fetch_sitemap("https://example.com/sitemap.xml", httpx.MockTransport(site))
    assert found == ["https://example.com/a"]
    with pytest.raises(Exception, match="not a sitemap"):
        kn.sitemap_urls(b"<html/>")


def test_a_heading_style_with_a_huge_number_is_no_heading():
    """The number of a Word style is anything its author typed: it was the number of # written before the text."""
    import docx

    d = docx.Document()
    for name in ("Heading 50000000", "Heading ²"):
        d.styles.add_style(name, docx.enum.style.WD_STYLE_TYPE.PARAGRAPH)
        d.add_paragraph("Leave", style=name)
    d.add_heading("Pay", level=2)
    out = io.BytesIO()
    d.save(out)
    assert kn.extract("a.docx", out.getvalue())[1] == "Leave\n\nLeave\n\n## Pay"
