from app.retrieval.chunking import chunk_corpus
from app.retrieval.index import get_index
from app.schemas.agent import ChunkingConfig, EmbeddingConfig
from app.services.ingestion import load_documents
from app.utils.text import fact_support, numbers, quote_in_text

TFIDF = EmbeddingConfig(provider="tfidf", model="-")


def test_chunk_size_overlap_and_ids(hr_docs_dir):
    docs = load_documents(hr_docs_dir)
    cfg = ChunkingConfig(chunk_size=200, chunk_overlap=40)
    chunks = chunk_corpus(docs, cfg)
    assert len(chunks) > 3
    assert [c.chunk_id for c in chunks] == [f"C{i}" for i in range(1, len(chunks) + 1)]
    # every chunk respects the size budget (+ overlap + section label)
    assert all(len(c.text) <= 200 + 40 + 60 for c in chunks)
    assert any(c.section for c in chunks)


def test_overlap_is_capped_at_half_chunk():
    assert ChunkingConfig(chunk_size=300, chunk_overlap=900).chunk_overlap == 150


def test_csv_rows_become_individual_chunks(spares_docs_dir):
    docs = load_documents(spares_docs_dir)
    chunks = chunk_corpus(docs, ChunkingConfig(csv_rows_per_chunk=1))
    csv_chunks = [c for c in chunks if c.source == "catalogue.csv"]
    assert len(csv_chunks) == 3
    assert "BSM-AE-2005" in csv_chunks[1].text and "columns:" in csv_chunks[1].text


def test_hybrid_retrieval_finds_right_document(hr_docs_dir, spares_docs_dir):
    idx = get_index(load_documents(hr_docs_dir), ChunkingConfig(chunk_size=300, chunk_overlap=50), TFIDF)
    hits = idx.search("how much is the meal card each month", top_k=2)
    assert hits[0].chunk.source == "benefits.txt"
    idx2 = get_index(load_documents(spares_docs_dir), ChunkingConfig(), TFIDF)
    assert "BSM-AE-2005" in idx2.search("BSM-AE-2005 price", top_k=1, alpha=0.3)[0].chunk.text


def test_rank_of_source(hr_docs_dir):
    idx = get_index(load_documents(hr_docs_dir), ChunkingConfig(chunk_size=300, chunk_overlap=50), TFIDF)
    assert idx.rank_of_source("sick leave medical certificate", ["leave_policy.txt"], 0.6) == 1
    assert idx.rank_of_source("anything", ["missing.pdf"], 0.6) is None


def test_text_matching_primitives():
    src = "Permanent employees are entitled to 24 working days of annual leave per leave year."
    assert quote_in_text("entitled to 24 working days of annual leave", src)
    assert quote_in_text("Permanent employees are entitled to 24 working days of annual leave per leave year", src)
    assert not quote_in_text("employees get 30 days of paid vacation every year", src)
    assert fact_support("24 working days of annual leave", src) > 0.9
    assert fact_support("30 working days of annual leave", src) <= 0.3  # wrong number is never "supported"
    assert numbers("INR 2,200 and 5.0 days") == {"2200", "5"}
