"""API do chatbot RAG: /ask (JSON), /ask/stream (NDJSON em streaming), /ingest (upload)."""
from __future__ import annotations

import hmac
import io
import json
import logging
import os
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from app.rag import (SUPPORTED, FastEmbedder, GroqLLM, Hit, RagService, VectorIndex,
                     load_folder, split_document)

log = logging.getLogger("rag")
LLM_ERROR = "O serviço de IA falhou agora. Tente de novo em instantes."

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_PDF_PAGES = 50
MAX_TEXT_CHARS = 200_000
MAX_CHUNKS_PER_UPLOAD = 300
MAX_INDEX_CHUNKS = 2_000
MIN_ADMIN_TOKEN_LEN = 24

ROOT = Path(__file__).resolve().parent.parent


def extract_text(name: str, data: bytes) -> str:
    """Extrai o texto com teto de páginas e de caracteres: 5 MB compactados podem virar muito texto."""
    if name.lower().endswith(".pdf"):
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(data))
        if len(reader.pages) > MAX_PDF_PAGES:
            raise HTTPException(413, f"PDF acima de {MAX_PDF_PAGES} páginas.")
        parts, total = [], 0
        for page in reader.pages:
            page_text = page.extract_text() or ""
            parts.append(page_text)
            total += len(page_text)
            if total > MAX_TEXT_CHARS:
                raise HTTPException(413, "Texto extraído grande demais para a demo.")
        return "\n".join(parts)
    text = data.decode("utf-8", errors="replace")
    if len(text) > MAX_TEXT_CHARS:
        raise HTTPException(413, "Texto grande demais para a demo.")
    return text
load_dotenv(ROOT / ".env")


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=500)


class RateLimiter:
    """Janela deslizante em memória: N pedidos por minuto por IP."""

    def __init__(self, per_minute: int):
        self.per_minute = per_minute
        self._calls: dict[str, deque] = defaultdict(deque)

    def check(self, key: str) -> None:
        now, calls = time.monotonic(), self._calls[key]
        while calls and now - calls[0] > 60:
            calls.popleft()
        if len(calls) >= self.per_minute:
            raise HTTPException(429, "Muitas perguntas seguidas. Tente de novo em 1 minuto.")
        calls.append(now)


def default_service() -> RagService:
    index = VectorIndex(FastEmbedder())
    index.add(load_folder(ROOT / "docs"))
    key = os.getenv("GROQ_API_KEY")
    llm = GroqLLM(key, os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")) if key else None
    return RagService(index, llm,
                      top_k=int(os.getenv("TOP_K", "4")),
                      min_score=float(os.getenv("MIN_SCORE", "0.35")))


def sources(hits: list[Hit]) -> list[dict]:
    return [{"n": i, "source": h.chunk.source, "section": h.chunk.section, "score": round(h.score, 3)}
            for i, h in enumerate(hits, start=1)]


def create_app(service: RagService | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.rag = service or default_service()
        yield

    app = FastAPI(title="RAG Pet Shop (demo)", lifespan=lifespan)
    limiter = RateLimiter(int(os.getenv("RATE_LIMIT_PER_MIN", "10")))
    ingest_limiter = RateLimiter(int(os.getenv("INGEST_RATE_LIMIT_PER_MIN", "3")))
    admin_token = os.getenv("ADMIN_TOKEN", "")

    def require_admin(token: str | None) -> None:
        """Upload muda a base de conhecimento: só com token de admin.
        Sem ADMIN_TOKEN configurado, o /ingest fica desligado."""
        if len(admin_token) < MIN_ADMIN_TOKEN_LEN:
            raise HTTPException(403, f"Upload desativado: defina ADMIN_TOKEN no .env "
                                     f"com pelo menos {MIN_ADMIN_TOKEN_LEN} caracteres aleatórios.")
        if not token or not hmac.compare_digest(token.encode(), admin_token.encode()):
            raise HTTPException(401, "Token de admin inválido.")

    def client_ip(request: Request) -> str:
        return request.client.host if request.client else "desconhecido"

    @app.get("/")
    def home():
        return FileResponse(ROOT / "web" / "index.html")

    @app.get("/health")
    def health(request: Request):
        rag: RagService = request.app.state.rag
        return {"status": "ok", "chunks": len(rag.index.chunks), "llm": rag.llm is not None}

    @app.post("/ask")
    def ask(body: Question, request: Request):
        limiter.check(client_ip(request))
        rag: RagService = request.app.state.rag
        hits = rag.retrieve(body.question)
        try:
            answer = "".join(rag.answer_stream(body.question, hits))
        except RuntimeError as e:
            raise HTTPException(503, str(e))
        except Exception:
            log.exception("Falha no LLM")
            raise HTTPException(502, LLM_ERROR)
        return {"answer": answer, "sources": sources(hits)}

    @app.post("/ask/stream")
    def ask_stream(body: Question, request: Request):
        """Uma linha JSON por evento: primeiro as fontes, depois os pedaços da resposta."""
        limiter.check(client_ip(request))
        rag: RagService = request.app.state.rag
        hits = rag.retrieve(body.question)
        if hits and rag.llm is None:
            raise HTTPException(503, "LLM não configurado: defina GROQ_API_KEY no .env")

        def events():
            yield json.dumps({"type": "sources", "sources": sources(hits)}, ensure_ascii=False) + "\n"
            try:
                for token in rag.answer_stream(body.question, hits):
                    yield json.dumps({"type": "token", "text": token}, ensure_ascii=False) + "\n"
            except Exception:
                # O status 200 já foi enviado: o erro vira um evento, e o detalhe fica só no log.
                log.exception("Falha no LLM durante o streaming")
                yield json.dumps({"type": "error", "message": LLM_ERROR}, ensure_ascii=False) + "\n"
            yield json.dumps({"type": "done"}) + "\n"

        return StreamingResponse(events(), media_type="application/x-ndjson")

    @app.post("/ingest")
    async def ingest(request: Request, file: UploadFile = File(...),
                     x_admin_token: str | None = Header(default=None)):
        """Adiciona um documento (.md, .txt ou .pdf) ao índice em memória. Exige o header X-Admin-Token."""
        ingest_limiter.check(client_ip(request))  # antes do token: tentativas erradas também contam
        require_admin(x_admin_token)
        name = Path(file.filename or "").name
        if Path(name).suffix.lower() not in SUPPORTED:
            raise HTTPException(400, f"Formato não suportado. Use: {', '.join(sorted(SUPPORTED))}")
        data = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "Arquivo acima de 5 MB.")
        text = await run_in_threadpool(extract_text, name, data)
        chunks = split_document(name, text)
        if len(chunks) > MAX_CHUNKS_PER_UPLOAD:
            raise HTTPException(413, f"Documento gera mais de {MAX_CHUNKS_PER_UPLOAD} trechos.")
        rag: RagService = request.app.state.rag
        if len(rag.index.chunks) + len(chunks) > MAX_INDEX_CHUNKS:
            raise HTTPException(507, "Índice cheio: limite de trechos da demo atingido.")
        added = await run_in_threadpool(rag.index.add, chunks)
        return {"file": name, "chunks_added": added}

    return app


app = create_app()
